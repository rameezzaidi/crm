import pytest

from core.errors import ApiError
from core.models import OutboxEmail
from core.tenancy import tenant_tx
from crm import automation as au
from crm import service as crm


def C(field, op, value=""):
    return {"field": field, "op": op, "value": value}


def test_validation_rule_blocks_create_and_update(world):
    a = world.admin
    au.create_rule(a, object="opportunity", kind="validation", name="Won needs amount", conditions=[C("stage", "eq", "Closed Won"), C("amount", "empty")],
                   error_message="A won deal must have an amount.", error_field="amount")
    with pytest.raises(ApiError) as e:
        crm.create_record(a, "opportunity", {"name": "X", "stage": "Closed Won"})
    assert e.value.status == 422 and e.value.extra['fields'] == {"amount": "A won deal must have an amount."}
    ok = crm.create_record(a, "opportunity", {"name": "X", "stage": "Proposal"})
    with pytest.raises(ApiError):
        crm.update_record(a, "opportunity", ok["id"], {"stage": "Closed Won"})
    assert crm.update_record(a, "opportunity", ok["id"], {"stage": "Closed Won", "amount": 5})["data"]["stage"] == "Closed Won"
    # switching the rule off lets the save through
    r = au.list_rules(a, "validation")[0]
    au.set_rule_active(a, r["id"], False)
    assert crm.create_record(a, "opportunity", {"name": "Y", "stage": "Closed Won"})


def test_flow_sets_field_emails_and_creates_record(world):
    a = world.admin
    au.create_rule(a, object="opportunity", kind="flow", name="Big deal", trigger="create_update", conditions=[C("amount", "gt", "10000")],
                   actions=[{"type": "set_field", "field": "next_step", "value": "Director review of {{name}}"},
                            {"type": "send_email", "to": "me", "subject": "Big deal: {{name}}", "body": "Amount {{amount}}"},
                            {"type": "create_record", "object": "case", "data": {"name": "Onboarding for {{name}}", "priority": "High"}}])
    small = crm.create_record(a, "opportunity", {"name": "Small", "stage": "Prospecting", "amount": 50})
    assert "next_step" not in small["data"]
    big = crm.create_record(a, "opportunity", {"name": "Mega", "stage": "Prospecting", "amount": 25000})
    assert crm.get_record(a, "opportunity", big["id"])["data"]["next_step"] == "Director review of Mega"
    with tenant_tx(a.tenant_id):
        assert OutboxEmail.objects.filter(subject="Big deal: Mega", to_address="admin@acme.test").count() == 1
    assert crm.list_records(a, "case", filters={"name": "Onboarding for Mega"})["total"] == 1
    assert au.list_log(a)[0]["status"] == "ok"
    # update trigger only: not fired on create
    au.create_rule(a, object="account", kind="flow", name="Industry set", trigger="update", conditions=[C("industry", "eq", "Coffee")],
                   actions=[{"type": "set_field", "field": "description", "value": "coffee account"}])
    acc = crm.create_record(a, "account", {"name": "Beans", "industry": "Coffee"})
    assert "description" not in crm.get_record(a, "account", acc["id"])["data"]
    assert crm.update_record(a, "account", acc["id"], {"billing_city": "Karachi"})["data"]["description"] == "coffee account"


def test_broken_flow_never_blocks_the_save(world):
    a = world.admin
    au.create_rule(a, object="opportunity", kind="flow", name="Bad", conditions=[], actions=[{"type": "set_field", "field": "amount", "value": "not a number"}])
    r = crm.create_record(a, "opportunity", {"name": "Still saved", "stage": "Prospecting"})
    assert r["name"] == "Still saved"
    assert au.list_log(a)[0]["status"] == "error"


def test_rule_definitions_are_validated_and_admin_only(world):
    a = world.admin
    for bad in (dict(kind="validation", name="n", conditions=[], error_message="x"),                       # no condition
                dict(kind="validation", name="n", conditions=[C("nope", "eq", "1")], error_message="x"),     # unknown field
                dict(kind="validation", name="n", conditions=[C("stage", "eq", "a")], error_message=" "),    # no message
                dict(kind="flow", name="n", actions=[]),
                dict(kind="flow", name="n", actions=[{"type": "send_email", "to": "bad"}]),
                dict(kind="flow", name="n", actions=[{"type": "hack"}])):
        with pytest.raises(ApiError):
            au.create_rule(a, object="opportunity", **bad)
    u = world.add_user("rep@acme.test")
    with pytest.raises(ApiError) as e:
        au.list_rules(u)
    assert e.value.status == 403


def test_approval_flow_lock_approve_reject(world):
    a = world.admin
    boss = world.add_user("boss@acme.test")
    rep = world.add_user("rep@acme.test")
    with tenant_tx(a.tenant_id):
        from core.models import User
        boss_id = str(User.objects.get(email="boss@acme.test").id)
    p = au.create_process(a, object="quote", name="Discount approval", approver_id=boss_id, conditions=[C("discount_percent", "gt", "10")],
                          on_approve=[{"field": "status", "value": "Sent"}], on_reject=[{"field": "status", "value": "Draft"}])
    q = crm.create_record(rep, "quote", {"name": "Q-big", "quantity": 1, "unit_price": 100, "discount_percent": 20, "status": "Draft"})
    small = crm.create_record(rep, "quote", {"name": "Q-small", "quantity": 1, "unit_price": 100, "discount_percent": 5})
    with pytest.raises(ApiError):
        au.submit(rep, "quote", small["id"])                             # does not meet the entry criteria
    info = au.record_approvals(rep, "quote", q["id"])
    assert [x["id"] for x in info["available"]] == [p["id"]]
    au.submit(rep, "quote", q["id"], comment="Strategic customer")
    assert au.record_approvals(rep, "quote", q["id"])["locked"] is True
    with pytest.raises(ApiError) as e:
        crm.update_record(rep, "quote", q["id"], {"quantity": 2})        # locked while pending
    assert e.value.status == 409
    with pytest.raises(ApiError):
        au.submit(rep, "quote", q["id"])                                 # already pending
    req = au.list_requests(boss)[0]
    assert req["can_decide"] and req["record_name"] == "Q-big"
    with pytest.raises(ApiError) as e:
        au.decide(rep, req["id"], True)                                  # only the approver may decide
    assert e.value.status == 403
    au.decide(boss, req["id"], True, "ok")
    assert crm.get_record(rep, "quote", q["id"])["data"]["status"] == "Sent"   # on_approve action applied
    assert au.record_approvals(rep, "quote", q["id"])["locked"] is False
    with pytest.raises(ApiError):
        au.decide(boss, req["id"], False)                                # already decided
    # reject path
    au.submit(rep, "quote", q["id"])
    au.decide(boss, au.list_requests(boss)[0]["id"], False, "too deep")
    assert crm.get_record(rep, "quote", q["id"])["data"]["status"] == "Draft"
    with tenant_tx(a.tenant_id):
        assert OutboxEmail.objects.filter(to_address="rep@acme.test", subject__startswith="Rejected").exists()
    assert len(au.list_requests(a, "all")) == 2
    with pytest.raises(ApiError):
        au.list_requests(rep, "all")


def test_automation_is_tenant_isolated(world, make_tenant):
    au.create_rule(world.admin, object="opportunity", kind="validation", name="V", conditions=[C("stage", "eq", "Closed Won")], error_message="no")
    make_tenant(slug="other", email="admin@other.test")
    from accounts import service
    from accounts.sessions import load_session
    o = load_session(service.login(tenant_slug="other", email="admin@other.test", password="Correct-Horse-42x")["token"])
    assert au.list_rules(o) == []
    assert crm.create_record(o, "opportunity", {"name": "ok", "stage": "Closed Won"})        # other tenant is not affected
