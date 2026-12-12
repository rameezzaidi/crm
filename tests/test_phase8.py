"""Phases 6-8: activities & email, campaigns, import / duplicates, reports & dashboards, API keys, webhooks, AI."""
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.conf import settings
from django.test import Client

from core.errors import ApiError
from core.models import OutboxEmail
from core.tenancy import tenant_tx
from crm import activities as act
from crm import ai, analytics, dataio, integrations, marketing
from crm import service as crm


def C(field, op, value=""):
    return {"field": field, "op": op, "value": value}


# ------------------------------------------------------------------ phase 6
def test_tasks_calendar_agenda_complete(world):
    a = world.admin
    today = date.today()
    t1 = crm.create_record(a, "task", {"name": "Overdue call", "status": "Not started", "due_date": (today - timedelta(days=2)).isoformat()})
    crm.create_record(a, "task", {"name": "Today", "due_date": today.isoformat()})
    crm.create_record(a, "task", {"name": "Later", "due_date": (today + timedelta(days=5)).isoformat()})
    crm.create_record(a, "event", {"name": "Demo", "type": "Demo", "start": f"{today.isoformat()}T10:00"})
    ag = act.agenda(a)
    assert [t["title"] for t in ag["overdue"]] == ["Overdue call"] and [t["title"] for t in ag["due_today"]] == ["Today"]
    assert len(ag["upcoming"]) == 1 and [e["title"] for e in ag["events"]] == ["Demo"]
    cal = act.calendar(a, (today - timedelta(days=3)).isoformat(), (today + timedelta(days=10)).isoformat())
    assert {i["title"] for i in cal["items"]} == {"Overdue call", "Today", "Later", "Demo"}
    assert act.complete_task(a, t1["id"])["data"]["status"] == "Completed"
    assert act.agenda(a)["overdue"] == []
    with pytest.raises(ApiError):
        act.calendar(a, "2026-01-01", "2026-06-01")
    # other users see only their own in "mine"
    u = world.add_user("bob@acme.test")
    assert act.agenda(u)["due_today"] == []
    assert len(act.calendar(a, today.isoformat(), (today + timedelta(days=1)).isoformat(), "all")["items"]) == 2


def test_related_activities_and_email_send_queue(world, settings):
    a = world.admin
    con = crm.create_record(a, "contact", {"name": "Sara Khan", "email": "sara@client.test"})
    crm.create_record(a, "task", {"name": "Send brochure", "contact": con["id"]})
    rec = act.send_email(a, to="sara@client.test", subject="Hello Sara", body="Welcome", related_object="contact", related_id=con["id"])
    assert rec["data"]["status"] == "Queued" and rec["data"]["contact"] == con["id"]
    with tenant_tx(a.tenant_id):
        assert OutboxEmail.objects.filter(to_address="sara@client.test", status="queued").count() == 1
    rel = act.related(a, "contact", con["id"])
    assert [t["title"] for t in rel["tasks"]] == ["Send brochure"] and rel["emails"][0]["title"] == "Hello Sara"
    # without SMTP nothing is sent, with SMTP it is sent and the timeline entry flips to Sent
    assert act.send_queued(a.tenant_id) == (0, 0)
    settings.EMAIL_HOST = "smtp.test"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    from django.core import mail
    sent, failed = act.send_queued(a.tenant_id)
    assert failed == 0 and sent >= 1
    assert any(m.to == ["sara@client.test"] for m in mail.outbox)
    assert crm.get_record(a, "email_message", rec["id"])["data"]["status"] == "Sent"
    with pytest.raises(ApiError):
        act.send_email(a, to="x@y.test", subject="Hi", body="", related_object="product", related_id=con["id"])


def test_inbound_email_matches_contact_and_case(world):
    a = world.admin
    c = Client()
    con = crm.create_record(a, "contact", {"name": "Omar", "email": "Omar@Client.test"})
    case = crm.create_record(a, "case", {"name": "Broken thing", "priority": "High"})
    number = crm.get_record(a, "case", case["id"])["data"]["case_number"]
    url = "/api/v1/email/inbound/acme"
    assert c.post(url, json.dumps({"from": "x@y.test"}), content_type="application/json").status_code == 401
    token = act.new_inbound_token(a)
    h = {"HTTP_X_INBOUND_TOKEN": token}
    r = c.post(url, json.dumps({"from": "Omar <omar@client.test>", "to": "crm@tig.test", "subject": f"Re: [{number}] help", "body": "It is still broken"}),
               content_type="application/json", **h)
    assert r.status_code == 201
    rec = crm.get_record(a, "email_message", r.json()["id"])
    assert rec["data"]["contact"] == con["id"] and rec["data"]["case"] == case["id"] and rec["data"]["direction"] == "Inbound"
    raw = "From: Unknown <who@nowhere.test>\r\nTo: crm@tig.test\r\nSubject: Quote please\r\nDate: Mon, 7 Dec 2026 10:00:00 +0000\r\n\r\nHi, need a quote.\r\n"
    r2 = c.post(url, json.dumps({"raw": raw}), content_type="application/json", **h)
    assert r2.status_code == 201
    assert "need a quote" in crm.get_record(a, "email_message", r2.json()["id"])["data"]["body"]
    assert c.post("/api/v1/email/inbound/acme", "{}", content_type="application/json", HTTP_X_INBOUND_TOKEN="wrong").status_code == 401
    assert c.post(url, "{}", content_type="application/json", **h).status_code == 422  # no sender


# ------------------------------------------------------------------ phase 7
def test_campaign_members_and_summary(world):
    a = world.admin
    camp = crm.create_record(a, "campaign", {"name": "Dubai expo", "actual_cost": 1000, "expected_revenue": 5000, "status": "Active"})
    leads = [crm.create_record(a, "lead", {"name": f"Lead {i}", "email": f"l{i}@x.test"})["id"] for i in range(3)]
    con = crm.create_record(a, "contact", {"name": "Contact 1"})["id"]
    assert marketing.add_members(a, camp["id"], lead_ids=leads, contact_ids=[con]) == {"added": 4, "skipped": 0}
    assert marketing.add_members(a, camp["id"], lead_ids=leads[:1])["skipped"] == 1
    m = crm.list_records(a, "campaign_member", filters={"campaign": camp["id"]})["items"]
    crm.update_record(a, "campaign_member", m[0]["id"], {"status": "Responded"})
    crm.update_record(a, "campaign_member", m[1]["id"], {"status": "Converted"})
    s = marketing.summary(a, camp["id"])
    assert s["members"] == 4 and s["responded"] == 2 and s["converted"] == 1 and s["roi_percent"] == 400.0 and s["cost_per_member"] == 250.0


CSV = "Full name,Email,Phone,Company\nAli Raza,ali@x.test,+92 300 1234567,Acme\nSana,not-an-email,,Beta\nAli Raza,ali@x.test,,Acme\n,,,\n"


def test_import_dry_run_then_run_with_dedupe(world):
    a = world.admin
    m = {"Full name": "name", "Email": "email", "Phone": "phone", "Company": "company"}
    pre = dataio.csv_headers(CSV)
    assert pre["headers"] == ["Full name", "Email", "Phone", "Company"] and pre["rows"] == 3
    dry = dataio.import_csv(a, "lead", CSV, m, dry_run=True, dedupe="skip", dedupe_field="email")
    assert (dry["created"], dry["errors"], dry["skipped"]) == (1, 1, 1) and dry["problems"][0]["row"] == 3
    assert crm.list_records(a, "lead")["total"] == 0  # nothing saved by a dry run
    res = dataio.import_csv(a, "lead", CSV, m, dry_run=False, dedupe="skip", dedupe_field="email")
    assert res["created"] == 1 and crm.list_records(a, "lead")["total"] == 1
    # update existing
    upd = dataio.import_csv(a, "lead", "Email,Company\nali@x.test,NewCo\n", {"Email": "email", "Company": "company"}, dry_run=False, dedupe="update", dedupe_field="email")
    assert upd["updated"] == 1 and crm.list_records(a, "lead")["items"][0]["data"]["company"] == "NewCo"
    # lookup by name + validation runs
    crm.create_record(a, "account", {"name": "Acme Ltd"})
    r = dataio.import_csv(a, "contact", "Name,Account\nZed,Acme Ltd\nYam,Nope Inc\n", {"Name": "name", "Account": "account"}, dry_run=False)
    assert r["created"] == 1 and r["errors"] == 1 and "no record named" in r["problems"][0]["message"]
    with pytest.raises(ApiError):
        dataio.import_csv(a, "lead", "a,b\n", {"a": "name"}, dry_run=True)
    with pytest.raises(ApiError):
        dataio.import_csv(a, "lead", "a\n1\n", {"a": "nope"}, dry_run=True)
    # a standard user without create permission on the object cannot import
    u = world.add_user("carl@acme.test")
    from core.models import Profile
    from crm.models import ObjectPermission
    with tenant_tx(a.tenant_id):
        ObjectPermission.objects.filter(profile_id=u.profile_id).update(can_create=False)
    with pytest.raises(ApiError) as e:
        dataio.import_csv(u, "lead", CSV, m, dry_run=True)
    assert e.value.status == 403


def test_duplicates_and_merge_repoints_lookups(world):
    a = world.admin
    a1 = crm.create_record(a, "account", {"name": "Khan Coffee Ltd.", "phone": "+92 300 1111111"})
    a2 = crm.create_record(a, "account", {"name": "khan coffee", "industry": "Coffee", "billing_city": "Karachi"})
    crm.create_record(a, "account", {"name": "Other Co"})
    c1 = crm.create_record(a, "contact", {"name": "Bilal", "account": a2["id"], "email": "bilal@k.test"})
    crm.create_record(a, "contact", {"name": "Bilal Two", "email": "BILAL@k.test"})
    d = dataio.find_duplicates(a, "account")
    assert len(d["groups"]) == 1 and len(d["groups"][0]["records"]) == 2
    assert len(dataio.find_duplicates(a, "contact")["groups"]) == 1
    res = dataio.merge(a, "account", a1["id"], [a2["id"]])
    assert res["merged"] == 1 and set(res["filled_fields"]) == {"industry", "billing_city"} and res["repointed"] == 1
    assert crm.get_record(a, "contact", c1["id"])["data"]["account"] == a1["id"]
    m = crm.get_record(a, "account", a1["id"])["data"]
    assert m["industry"] == "Coffee" and m["phone"] == "+92 300 1111111"
    with pytest.raises(ApiError):
        crm.get_record(a, "account", a2["id"])
    assert dataio.find_duplicates(a, "account")["groups"] == []
    with pytest.raises(ApiError):
        dataio.merge(a, "account", a1["id"], [a1["id"]])


# ------------------------------------------------------------------ phase 8
def test_reports_group_aggregate_and_visibility(world):
    a = world.admin
    for n, st, amt in [("A", "Prospecting", 100), ("B", "Prospecting", 300), ("C", "Closed Won", 1000), ("D", "Closed Won", 50)]:
        crm.create_record(a, "opportunity", {"name": n, "stage": st, "amount": amt})
    rep = analytics.create_report(a, object="opportunity", name="By stage", group_by="stage", agg_op="sum", agg_field="amount", chart="bar",
                                  columns=["name", "stage", "amount"], filters=[C("amount", "gt", "60")])
    out = analytics.run_report(a, rep["id"])
    assert out["count"] == 3 and out["value"] == 1400.0
    assert {(g["key"], g["value"]) for g in out["groups"]} == {("Prospecting", 400.0), ("Closed Won", 1000.0)} and out["groups"][0]["key"] == "Closed Won"
    assert len(out["rows"]) == 3 and out["columns"][0]["api_name"] == "name"
    cnt = analytics.create_report(a, object="opportunity", name="All", chart="metric")
    assert analytics.run_report(a, cnt["id"])["value"] == 4
    for bad in (dict(group_by="nope"), dict(agg_op="sum", agg_field="stage"), dict(chart="bar"), dict(agg_op="median")):
        with pytest.raises(ApiError):
            analytics.create_report(a, object="opportunity", name="x", **bad)
    # a private object: bob sees only his own records through the same report
    from crm.models import ObjectDef
    with tenant_tx(a.tenant_id):
        ObjectDef.objects.filter(api_name="opportunity").update(sharing_model="private")
    bob = world.add_user("bob@acme.test")
    crm.create_record(bob, "opportunity", {"name": "Bobs", "stage": "Prospecting", "amount": 7})
    assert analytics.run_report(bob, cnt["id"])["value"] == 1 and analytics.run_report(a, cnt["id"])["value"] == 5
    # dashboards
    d = analytics.save_dashboard(a, name="Sales", widgets=[{"report_id": rep["id"], "title": "Pipeline"}, {"report_id": cnt["id"]}])
    assert [w["title"] for w in analytics.list_dashboards(a)[0]["widgets"]] == ["Pipeline", "All"]
    with pytest.raises(ApiError):
        analytics.save_dashboard(a, name="Bad", widgets=[{"report_id": "00000000-0000-0000-0000-000000000000"}])
    with pytest.raises(ApiError) as e:
        analytics.delete_dashboard(bob, d["id"])
    assert e.value.status == 403
    analytics.delete_report(a, cnt["id"])
    assert len(analytics.list_dashboards(a)[0]["widgets"]) == 1


def test_api_keys_and_public_api(world):
    a = world.admin
    bob = world.add_user("bob@acme.test")
    k = integrations.create_key(a, name="ERP", user_id=bob.user_id, scope="read")
    assert k["key"].startswith("tigk_") and "key" not in integrations.list_keys(a)[0]
    c = Client()
    auth = {"HTTP_AUTHORIZATION": "Bearer " + k["key"]}
    crm.create_record(bob, "account", {"name": "Via bob"})
    r = c.get("/api/public/v1/account/records", **auth)
    assert r.status_code == 200 and r.json()["total"] == 1
    assert c.get("/api/public/v1/account/records").status_code == 401
    assert c.get("/api/public/v1/account/records", HTTP_AUTHORIZATION="Bearer tigk_x").status_code == 401
    assert c.post("/api/public/v1/account/records", json.dumps({"data": {"name": "X"}}), content_type="application/json", **auth).status_code == 403  # read-only key
    w = integrations.create_key(a, name="ERP rw", user_id=bob.user_id, scope="write")
    wa = {"HTTP_AUTHORIZATION": "Bearer " + w["key"]}
    r = c.post("/api/public/v1/account/records", json.dumps({"data": {"name": "Created by API"}}), content_type="application/json", **wa)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert c.patch(f"/api/public/v1/account/records/{rid}", json.dumps({"data": {"industry": "Coffee"}}), content_type="application/json", **wa).json()["data"]["industry"] == "Coffee"
    assert crm.get_record(bob, "account", rid)["owner_name"] == "Bob"  # acts as bob, so bob owns it
    # his permissions still apply: a profile without delete on accounts cannot delete
    assert c.delete(f"/api/public/v1/account/records/{rid}", **wa).status_code == 403
    assert c.get("/api/public/v1/nothing/records", **auth).status_code in (403, 404)
    integrations.set_key_active(a, k["id"], False)
    assert c.get("/api/public/v1/account/records", **auth).status_code == 401
    integrations.delete_key(a, w["id"])
    assert c.get("/api/public/v1/account/records", **wa).status_code == 401
    with pytest.raises(ApiError) as e:
        integrations.create_key(bob, name="x", user_id=bob.user_id)
    assert e.value.status == 403


class _Sink(BaseHTTPRequestHandler):
    got = []
    code = 200

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Sink.got.append((self.headers.get("X-TIG-Signature"), self.headers.get("X-TIG-Event"), body))
        self.send_response(_Sink.code)
        self.end_headers()

    def log_message(self, *a):
        pass


def test_webhooks_sign_retry_and_ssrf(world, settings):
    a = world.admin
    for bad in ("http://example.com/x", "https://127.0.0.1/x", "https://localhost/x", "ftp://x.test/", "https://"):
        with pytest.raises(ApiError):
            integrations.create_hook(a, name="bad", url=bad, events=["record.created"])
    srv = HTTPServer(("127.0.0.1", 0), _Sink)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.WEBHOOK_ALLOW_PRIVATE = True
    try:
        h = integrations.create_hook(a, name="Sink", url=f"http://127.0.0.1:{srv.server_port}/hook", events=["record.created", "record.deleted"], object="account")
        assert h["secret"].startswith("whsec_")
        crm.create_record(a, "contact", {"name": "Not watched"})  # other object: no delivery
        acc = crm.create_record(a, "account", {"name": "Watched"})
        crm.update_record(a, "account", acc["id"], {"industry": "Coffee"})  # event not subscribed
        assert len(integrations.list_deliveries(a)) == 1
        _Sink.got.clear()
        assert integrations.deliver_pending(a.tenant_id) == {"sent": 1, "failed": 0}
        sig, ev, body = _Sink.got[0]
        import hashlib
        import hmac
        assert ev == "record.created" and sig == "sha256=" + hmac.new(h["secret"].encode(), body, hashlib.sha256).hexdigest()
        assert json.loads(body)["record"]["name"] == "Watched"
        # failing endpoint: retried with back-off, then failed
        _Sink.code = 500
        crm.delete_record(a, "account", acc["id"])
        assert integrations.deliver_pending(a.tenant_id) == {"sent": 0, "failed": 0}
        d = integrations.list_deliveries(a)[0]
        assert d["status"] == "pending" and d["attempts"] == 1 and d["response_code"] == 500
        assert integrations.deliver_pending(a.tenant_id) == {"sent": 0, "failed": 0} and integrations.list_deliveries(a)[0]["attempts"] == 1  # not due yet
        from crm.models import WebhookDelivery
        for _ in range(4):
            with tenant_tx(a.tenant_id):
                WebhookDelivery.objects.filter(status="pending").update(next_attempt_at="2000-01-01T00:00:00Z")
            integrations.deliver_pending(a.tenant_id)
        assert integrations.list_deliveries(a)[0]["status"] == "failed"
        _Sink.code = 200
        assert integrations.send_test(a, h["id"]) == {"sent": 1, "failed": 0}
    finally:
        settings.WEBHOOK_ALLOW_PRIVATE = False
        srv.shutdown()


def test_ai_assist_local_and_permissions(world):
    a = world.admin
    lead = crm.create_record(a, "lead", {"name": "Hina Ali", "company": "Beta", "status": "New"})
    crm.create_record(a, "task", {"name": "Call Hina", "lead": lead["id"]})
    s = ai.assist(a, "lead", lead["id"], "summarize")
    assert s["source"] == "local" and "Hina Ali" in s["text"] and "1 open task" in s["text"]
    d = ai.assist(a, "lead", lead["id"], "draft_email")
    assert d["subject"].startswith("Following up") and "Hello Hina" in d["text"]
    assert "Call Hina" in ai.assist(a, "lead", lead["id"], "next_step")["text"]
    with pytest.raises(ApiError):
        ai.assist(a, "lead", lead["id"], "hack")
    from crm.models import ObjectDef
    with tenant_tx(a.tenant_id):
        ObjectDef.objects.filter(api_name="lead").update(sharing_model="private")
    bob = world.add_user("bob@acme.test")
    with pytest.raises(ApiError):
        ai.assist(bob, "lead", lead["id"], "summarize")  # cannot read -> cannot be summarised


def test_new_tables_are_tenant_isolated(world, make_tenant):
    a = world.admin
    rep = analytics.create_report(a, object="account", name="Mine")
    make_tenant(slug="other", email="admin@other.test")
    from accounts import service
    from accounts.sessions import load_session
    o = load_session(service.login(tenant_slug="other", email="admin@other.test", password="Correct-Horse-42x")["token"])
    assert analytics.list_reports(o) == []
    with pytest.raises(ApiError):
        analytics.run_report(o, rep["id"])
    assert integrations.list_keys(o) == [] and integrations.list_hooks(o) == []
