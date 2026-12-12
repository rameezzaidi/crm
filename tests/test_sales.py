import pytest

from core.errors import ApiError
from crm import sales
from crm import service as crm


def test_convert_lead_creates_account_contact_opportunity(world):
    a = world.admin
    lead = crm.create_record(a, "lead", {"name": "Ali Raza", "company": "Raza Metals", "email": "ali@raza.com", "status": "Qualified",
                                         "estimated_value": 5000, "source": "Referral"})
    r = sales.convert_lead(a, lead["id"])
    opp = crm.get_record(a, "opportunity", r["opportunity_id"])
    assert opp["data"]["stage"] == "Prospecting" and opp["data"]["amount"] == 5000 and opp["data"]["probability"] == 10
    assert crm.get_record(a, "account", r["account_id"])["name"] == "Raza Metals"
    assert crm.get_record(a, "contact", r["contact_id"])["data"]["account"] == r["account_id"]
    assert crm.get_record(a, "lead", lead["id"])["data"]["status"] == "Converted"
    with pytest.raises(ApiError) as e:
        sales.convert_lead(a, lead["id"])
    assert e.value.status == 409


def test_pipeline_stage_move_and_summary(world):
    a = world.admin
    o1 = crm.create_record(a, "opportunity", {"name": "Deal A", "stage": "Proposal", "amount": 1000, "probability": 50})
    o2 = crm.create_record(a, "opportunity", {"name": "Deal B", "stage": "Prospecting", "amount": 3000})
    o3 = crm.create_record(a, "opportunity", {"name": "Deal C", "stage": "Negotiation", "amount": 500})
    sales.move_stage(a, o2["id"], "Closed Won")
    sales.move_stage(a, o3["id"], "Closed Lost")
    with pytest.raises(ApiError):
        sales.move_stage(a, o1["id"], "Nonsense")
    p = sales.pipeline(a)
    by = {c["stage"]: c for c in p["stages"]}
    assert by["Proposal"]["count"] == 1 and by["Closed Won"]["amount"] == 3000.0
    s = sales.summary(a)
    assert s["open_pipeline"] == 1000 and s["weighted_forecast"] == 500 and s["won_amount"] == 3000 and s["win_rate"] == 50


def test_quote_total_is_calculated(world):
    a = world.admin
    prod = crm.create_record(a, "product", {"name": "Copper cathode", "unit_price": 200, "active": True})
    q = crm.create_record(a, "quote", {"name": "Q-1", "product": prod["id"], "quantity": 10, "discount_percent": 10, "tax_percent": 5})
    assert q["data"]["unit_price"] == 200 and q["data"]["total"] == 1890.0     # 2000 - 10% = 1800, +5% = 1890
    q2 = crm.update_record(a, "quote", q["id"], {"quantity": 20})
    assert q2["data"]["total"] == 3780.0


def test_standard_user_can_use_sales_objects_and_pipeline_is_isolated(world, make_tenant):
    u = world.add_user("rep@acme.test")
    crm.create_record(u, "opportunity", {"name": "Rep deal", "stage": "Prospecting", "amount": 10})
    assert sum(c["count"] for c in sales.pipeline(u)["stages"]) == 1
    # another tenant sees nothing
    make_tenant(slug="other", email="admin@other.test")
    from accounts import service
    from accounts.sessions import load_session
    o = load_session(service.login(tenant_slug="other", email="admin@other.test", password="Correct-Horse-42x")["token"])
    assert sum(c["count"] for c in sales.pipeline(o)["stages"]) == 0


def test_grid_filters_ranges_sort_and_totals(world):
    a = world.admin
    for n, st, amt in [("Alpha", "Proposal", 100), ("Beta", "Closed Won", 9), ("Gamma", "Proposal", 250.5), ("Delta", "Prospecting", 40)]:
        crm.create_record(a, "opportunity", {"name": n, "stage": st, "amount": amt, "close_date": "2026-0%d-01" % (1 + len(n) % 8)})
    r = crm.list_records(a, "opportunity", filters={"stage": "Proposal"})
    assert r["total"] == 2 and r["totals"]["amount"] == 350.5                      # grand total covers the whole filtered set
    r = crm.list_records(a, "opportunity", filters={"amount_from": "40", "amount_to": "150"}, sort="amount", direction="asc")
    assert [i["name"] for i in r["items"]] == ["Delta", "Alpha"]
    r = crm.list_records(a, "opportunity", sort="amount", direction="desc", page_size=2, page=1)
    assert [i["name"] for i in r["items"]] == ["Gamma", "Alpha"] and r["total"] == 4   # numeric (not text) sort: 250.5 > 100 > 40 > 9
    assert crm.list_records(a, "opportunity", filters={"name": "ALP"})["total"] == 1
    assert crm.list_records(a, "opportunity", filters={"amount_from": "abc"})["total"] == 4   # bad input ignored, no crash


def test_service_case_numbers_sla_comments_and_console(world):
    from datetime import timedelta
    from django.utils import timezone
    from crm import support
    a = world.admin
    c1 = crm.create_record(a, "case", {"name": "Container stuck", "priority": "Critical"})
    c2 = crm.create_record(a, "case", {"name": "Invoice question"})
    assert c1["data"]["case_number"] == "C-000001" and c2["data"]["case_number"] == "C-000002"
    assert c1["data"]["status"] == "New" and c2["data"]["priority"] == "Medium"
    from datetime import datetime
    created = datetime.fromisoformat(c1["created_at"])
    assert abs((datetime.fromisoformat(c1["data"]["sla_due"]) - created) - timedelta(hours=4)) < timedelta(seconds=5)
    # an already-overdue case shows as breached in the console
    crm.update_record(a, "case", c2["id"], {"sla_due": (timezone.now() - timedelta(hours=1)).isoformat()})
    con = support.console(a)
    assert con["open"] == 2 and con["breached"] == 1 and con["queue"][0]["subject"] == "Invoice question"
    # resolving stamps closed_at and takes the case off the queue; reopening clears it
    r = support.set_status(a, c1["id"], "Resolved", resolution="Released by customs")
    assert r["data"]["closed_at"] and r["data"]["resolution"] == "Released by customs"
    assert support.console(a)["open"] == 1
    assert "closed_at" not in support.set_status(a, c1["id"], "In progress")["data"]
    with pytest.raises(ApiError):
        support.set_status(a, c1["id"], "Nope")
    # comments
    support.add_comment(a, c1["id"], "Called the agent\nwaiting for release", public=True)
    cm = crm.list_records(a, "case_comment", filters={"case": c1["id"]})
    assert cm["total"] == 1 and cm["items"][0]["name"] == "Called the agent" and cm["items"][0]["data"]["is_public"] is True
    with pytest.raises(ApiError):
        support.add_comment(a, c1["id"], "   ")


def test_standard_user_works_cases(world):
    from crm import support
    u = world.add_user("agent@acme.test")
    c = crm.create_record(u, "case", {"name": "Late delivery", "priority": "High"})
    support.add_comment(u, c["id"], "On it")
    assert support.console(u)["open"] == 1
