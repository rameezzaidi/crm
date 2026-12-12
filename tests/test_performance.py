"""Phase 11: team structure, targets and the role-based performance dashboards."""
import json
from datetime import date

import pytest
from django.test import Client

from accounts import service
from accounts.sessions import load_session
from core.errors import ApiError
from core.models import Role, User
from core.tenancy import tenant_tx
from crm import performance as perf
from crm import service as crm
from crm import teams
from crm.models import Record, Target

MEMBERS = [(n, e.replace("tiggroup.example", "acme.test"), r) for n, e, r in teams.SAMPLE]


@pytest.fixture
def org(world):
    people = teams.setup_teams(world.tenant.id, MEMBERS)
    ctxs = {}
    for p in people:
        ctxs[p["email"].split("@")[0]] = load_session(service.login(tenant_slug="acme", email=p["email"], password=p["password"])["token"])
    world.ctx = ctxs
    world.people = {p["email"].split("@")[0]: p for p in people}
    return world


def card(d, metric):
    return next((c for c in d["cards"] if c["metric"] == metric), None)


def test_setup_is_complete_and_rerunnable(org):
    assert len(org.people) == 10 and all(p["password"] for p in org.people.values())
    with tenant_tx(org.tenant.id):
        assert set(Role.objects.values_list("name", flat=True)) == set(teams.STRUCTURE)
        assert Target.objects.count() == 12 * (2 * 6 + 2 * 4 + 1 * 2)  # per month: 2 sales x 6 metrics, 2 BD x 4, 1 marketing x 2
    again = teams.setup_teams(org.tenant.id, MEMBERS)
    assert not any(p["new"] or p["password"] for p in again)
    with tenant_tx(org.tenant.id):
        assert Target.objects.count() == 12 * 22  # nothing duplicated


def test_levels_and_targets_roll_up(org):
    m = date.today().month
    s1 = perf.dashboard(org.ctx["sales1"])
    assert s1["level"] == "member" and s1["subject"]["is_me"] and not s1["team"] and not s1["can_set_targets"]
    assert card(s1, "revenue_won")["target"] == 150000
    sm = perf.dashboard(org.ctx["sales.manager"])
    assert sm["level"] == "manager" and sm["subject"]["team_size"] == 2 and sm["can_set_targets"]
    assert card(sm, "revenue_won")["target"] == 300000  # sum of the two sales executives, no explicit manager target
    assert sorted(r["name"] for r in sm["team"]) == ["Sales Executive 1", "Sales Executive 2"]
    ch = perf.dashboard(org.ctx["chairman"])
    assert ch["level"] == "executive" and card(ch, "revenue_won")["target"] == 300000
    assert {r["role"] for r in ch["team"]} == {"Sales Manager", "Marketing Manager", "BD Manager"}  # departments straight away
    di = perf.dashboard(org.ctx["director"])
    assert {r["role"] for r in di["team"]} == {"Sales Manager", "Marketing Manager", "BD Manager"}
    year = perf.dashboard(org.ctx["sales1"], period="year")
    assert card(year, "revenue_won")["target"] == 150000 * (13 - m)  # months with a target, current month to December
    assert perf.dashboard(org.ctx["sales1"], period="quarter")["period"]["type"] == "quarter"


def test_results_come_from_records_and_roll_up_the_team(org):
    s1, s2, sm, di = org.ctx["sales1"], org.ctx["sales2"], org.ctx["sales.manager"], org.ctx["director"]
    crm.create_record(s1, "opportunity", {"name": "Big coffee deal", "stage": "Closed Won", "amount": 100000})
    crm.create_record(s2, "opportunity", {"name": "Metals", "stage": "Closed Won", "amount": 40000})
    crm.create_record(s2, "opportunity", {"name": "Lost", "stage": "Closed Lost", "amount": 999999})
    crm.create_record(s1, "quote", {"name": "Q1", "status": "Sent"})
    crm.create_record(s1, "quote", {"name": "Q2", "status": "Draft"})
    d1 = perf.dashboard(s1)
    assert card(d1, "revenue_won")["actual"] == 100000 and card(d1, "revenue_won")["pct"] == 66.7
    assert card(d1, "deals_won")["actual"] == 1 and card(d1, "quotes_sent")["actual"] == 1
    assert card(perf.dashboard(s2), "revenue_won")["actual"] == 40000
    dm = perf.dashboard(sm)
    assert card(dm, "revenue_won")["actual"] == 140000
    rows = {r["name"]: r for r in dm["team"]}
    assert rows["Sales Executive 1"]["metrics"]["revenue_won"]["actual"] == 100000
    assert rows["Sales Executive 1"]["overall"] > rows["Sales Executive 2"]["overall"]
    assert dm["team"][0]["name"] == "Sales Executive 1"  # best performer first
    assert card(perf.dashboard(di), "revenue_won")["actual"] == 140000
    assert card(perf.dashboard(org.admin), "revenue_won")["actual"] == 140000  # an administrator sees the whole company


def test_creator_and_owner_credit(org):
    mk, bd = org.ctx["marketing1"], org.ctx["bd1"]
    lead = crm.create_record(mk, "lead", {"name": "Campaign lead", "company": "Acme Ltd", "status": "New", "source": "Website"})
    with tenant_tx(org.tenant.id):  # marketing hands the lead over to business development
        Record.objects.filter(id=lead["id"]).update(owner_id=bd.user_id)
    crm.update_record(bd, "lead", lead["id"], {"status": "Qualified"})
    assert card(perf.dashboard(mk), "new_leads")["actual"] == 1  # creator keeps the credit for generating it
    assert card(perf.dashboard(bd), "new_leads")["actual"] == 0
    assert card(perf.dashboard(bd), "qualified_leads")["actual"] == 1  # owner gets the qualification
    assert card(perf.dashboard(mk), "qualified_leads") is None


def test_stamps_follow_the_stage(org):
    s1 = org.ctx["sales1"]
    o = crm.create_record(s1, "opportunity", {"name": "Deal", "stage": "Proposal", "amount": 5000})
    with tenant_tx(org.tenant.id):
        assert "won_date" not in Record.objects.get(id=o["id"]).data
    crm.update_record(s1, "opportunity", o["id"], {"stage": "Closed Won"})
    with tenant_tx(org.tenant.id):
        assert Record.objects.get(id=o["id"]).data["won_date"] == date.today().isoformat()
    crm.update_record(s1, "opportunity", o["id"], {"stage": "Negotiation"})
    with tenant_tx(org.tenant.id):
        assert "won_date" not in Record.objects.get(id=o["id"]).data


def test_who_may_open_whose_dashboard(org):
    s1, s2, sm, mm, ch = (org.ctx[k] for k in ("sales1", "sales2", "sales.manager", "marketing.manager", "chairman"))
    with pytest.raises(ApiError) as e:
        perf.dashboard(s1, user_id=s2.user_id)
    assert e.value.status == 403
    assert perf.dashboard(sm, user_id=s2.user_id)["subject"]["name"] == "Sales Executive 2"
    with pytest.raises(ApiError):
        perf.dashboard(mm, user_id=s1.user_id)  # another department's manager
    assert perf.dashboard(ch, user_id=s1.user_id)["subject"]["role"] == "Sales Executive"
    assert perf.dashboard(org.admin, user_id=s1.user_id)["level"] == "member"
    with pytest.raises(ApiError):
        perf.dashboard(s1, period="week")
    with pytest.raises(ApiError):
        perf.dashboard(s1, on="not-a-date")


def test_setting_targets_follows_the_hierarchy(org):
    sm, s1, mm, di = org.ctx["sales.manager"], org.ctx["sales1"], org.ctx["marketing.manager"], org.ctx["director"]
    month = date.today().strftime("%Y-%m")
    assert perf.set_target(sm, user_id=s1.user_id, metric="revenue_won", month=month, months=3, value=200000) == {"saved": 3}
    assert card(perf.dashboard(s1), "revenue_won")["target"] == 200000
    with pytest.raises(ApiError) as e:
        perf.set_target(s1, user_id=s1.user_id, metric="revenue_won", month=month, value=1)  # nobody sets their own
    assert e.value.status == 403
    with pytest.raises(ApiError):
        perf.set_target(mm, user_id=s1.user_id, metric="revenue_won", month=month, value=1)  # other department
    with pytest.raises(ApiError):
        perf.set_target(sm, user_id=sm.user_id, metric="revenue_won", month=month, value=1)
    assert perf.set_target(di, user_id=sm.user_id, metric="revenue_won", month=month, months=2, value=500000)["saved"] == 2
    assert card(perf.dashboard(sm), "revenue_won")["target"] == 500000  # explicit team target now wins over the sum
    assert perf.set_target(sm, user_id=s1.user_id, metric="revenue_won", month=month, months=3, value=None) == {"cleared": 3}
    for bad in (dict(metric="nope", value=1), dict(metric="deals_won", value=-1), dict(metric="deals_won", value="abc")):
        with pytest.raises(ApiError):
            perf.set_target(sm, user_id=s1.user_id, month=month, **bad)
    grid = perf.target_grid(sm, month)
    assert {u["name"] for u in grid["users"]} == {"Sales Executive 1", "Sales Executive 2"}
    assert len(perf.target_grid(org.admin, month)["users"]) == 11  # the administrator sees everyone
    assert perf.target_grid(s1, month)["users"] == []


def test_trend_and_other_tenants_are_isolated(org, make_tenant):
    s1 = org.ctx["sales1"]
    crm.create_record(s1, "opportunity", {"name": "Won", "stage": "Closed Won", "amount": 10})
    t = perf.trend(s1, metric="revenue_won")
    assert len(t["points"]) == 6 and t["points"][-1]["actual"] == 10 and t["points"][-1]["target"] == 150000
    assert len(perf.trend(s1, metric="revenue_won", period="year")["points"]) == 12
    with pytest.raises(ApiError):
        perf.trend(s1, metric="bogus")
    other, _ = make_tenant(slug="other", email="boss@other.test")
    with tenant_tx(other.id):
        assert Target.objects.count() == 0 and User.objects.count() == 1


def test_demo_data_fills_the_dashboards_and_can_be_removed(org):
    counts = teams.seed_demo(org.tenant.id)
    assert counts["lead"] > 100 and counts["opportunity"] > 10
    d = perf.dashboard(org.ctx["sales1"])
    assert card(d, "revenue_won")["actual"] > 0 and card(d, "meetings")["actual"] > 0
    ch = perf.dashboard(org.ctx["chairman"])
    assert ch["panels"]["pipeline"]["stages"] and ch["panels"]["leads"]["by_source"] and "logistics" in ch["panels"]
    assert perf.dashboard(org.ctx["chairman"], period="year")["period"]["type"] == "year"
    removed = teams.remove_demo(org.tenant.id)
    assert removed == sum(counts.values())
    assert card(perf.dashboard(org.ctx["sales1"]), "revenue_won")["actual"] == 0


def test_csv_of_people(org):
    ok = teams.parse_members("name,email,role\nAli Khan,ali@x.com,sales executive\n")
    assert ok == [("Ali Khan", "ali@x.com", "Sales Executive")]
    for bad in ("name,email,role\nAli,not-an-email,Sales Executive\n", "name,email,role\nAli,a@x.com,Janitor\n", "name,email,role\n",
                "name,email,role\nA,a@x.com,Director\nB,a@x.com,Director\n"):
        with pytest.raises(ValueError):
            teams.parse_members(bad)


def test_http_pages_and_api(org):
    def client_for(key):
        c = Client()
        r = c.post("/api/v1/auth/login", json.dumps({"tenant": "acme", "email": org.people[key]["email"], "password": org.people[key]["password"]}), content_type="application/json")
        assert r.status_code == 200
        return c
    s = client_for("sales1")
    assert s.get("/workspace").status_code == 302 and s.get("/workspace")["Location"] == "/workspace/performance"
    assert s.get("/workspace/performance").status_code == 200
    body = s.get("/workspace/performance").content.decode()
    assert "Performance" in body and 'data-title="Targets"' not in body  # no Targets link for people without a team
    d = s.get("/api/v1/performance?period=month").json()
    assert d["level"] == "member" and d["cards"]
    assert s.get(f"/api/v1/performance?user={org.ctx['sales2'].user_id}").status_code == 403
    assert s.get("/api/v1/performance?period=week").status_code == 422
    assert s.get("/api/v1/performance/trend?metric=revenue_won").status_code == 200
    m = client_for("sales.manager")
    assert 'data-title="Targets"' in m.get("/workspace/performance").content.decode()
    assert m.get("/api/v1/targets").json()["users"]
    r = m.put("/api/v1/targets", json.dumps({"user_id": org.ctx["sales1"].user_id, "metric": "deals_won", "month": date.today().strftime("%Y-%m"), "months": 2, "value": 9}),
              content_type="application/json")
    assert r.status_code == 200 and r.json() == {"saved": 2}
    assert s.put("/api/v1/targets", json.dumps({"user_id": org.ctx["sales1"].user_id, "metric": "deals_won", "month": "2026-01", "value": 1}), content_type="application/json").status_code == 403
    assert Client().get("/api/v1/performance").status_code == 401
    assert client_for("chairman").get("/workspace/performance").status_code == 200


def test_every_team_member_can_sign_in_and_passwords_can_be_reset(org):
    for key, p in org.people.items():  # every generated password really works, and is easy to type
        assert not set(p["password"]) & set("lIO01o")
        c = Client()
        r = c.post("/api/v1/auth/login", json.dumps({"tenant": "acme", "email": p["email"], "password": p["password"]}), content_type="application/json")
        assert r.status_code == 200, key
    # lock one account with wrong passwords, then reset: new password works, the old one does not, lock is gone
    victim = org.people["sales1"]
    with tenant_tx(org.tenant.id):
        User.objects.filter(email=victim["email"]).update(failed_attempts=9, locked_until=perf.timezone.now() + perf.timedelta(minutes=15))
    again = teams.setup_teams(org.tenant.id, MEMBERS, reset=True)
    new = {p["email"]: p["password"] for p in again}
    assert all(new.values()) and new[victim["email"]] != victim["password"]
    ok = Client().post("/api/v1/auth/login", json.dumps({"tenant": "acme", "email": victim["email"], "password": new[victim["email"]]}), content_type="application/json")
    assert ok.status_code == 200
    old = Client().post("/api/v1/auth/login", json.dumps({"tenant": "acme", "email": victim["email"], "password": victim["password"]}), content_type="application/json")
    assert old.status_code == 401


def test_full_demo_data_reports_dashboards_and_removal(org):
    from crm import analytics, demodata
    from crm.models import Dashboard, Record, Report
    c = demodata.seed_full(org.tenant.id)
    for k in ("account", "contact", "product", "opportunity", "quote", "case", "case_comment", "knowledge_article", "campaign", "campaign_member", "shipment", "shipment_event",
              "customs_entry", "freight_quote", "licence", "email_message", "task", "event", "lead"):
        assert c.get(k, 0) >= 5, k
    assert c["report"] >= 15 and c["dashboard"] == 5
    with tenant_tx(org.tenant.id):
        assert Dashboard.objects.count() == 5
        sample = Record.objects.filter(name__endswith=demodata.TAG, data__account__isnull=False).count()
        assert sample > 100
    # every report really runs for the admin and the big ones return numbers
    from core.models import User
    admin = org.admin
    with tenant_tx(org.tenant.id):
        ids = list(Report.objects.values_list("id", flat=True))
    for rid in ids:
        out = analytics.run_report(admin, str(rid))
        assert "count" in out
    # running again replaces rather than doubles
    again = demodata.seed_full(org.tenant.id)
    assert again["account"] == c["account"]
    assert demodata.remove_all_demo(org.tenant.id) > 500
    with tenant_tx(org.tenant.id):
        assert Report.objects.count() == 0 and Dashboard.objects.count() == 0 and Record.objects.filter(name__endswith=demodata.TAG).count() == 0
