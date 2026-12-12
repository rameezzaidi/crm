import pytest

from core.errors import ApiError
from crm import service as s


def err(fn, *a, **kw):
    with pytest.raises(ApiError) as e:
        fn(*a, **kw)
    return e.value


def make_deal_object(w, sharing="private"):
    s.create_object(w.admin, api_name="deal", label="Deal", plural_label="Deals", sharing_model=sharing)
    s.create_field(w.admin, "deal", field_api="amount", label="Amount", type="currency")
    s.create_field(w.admin, "deal", field_api="stage", label="Stage", type="picklist", picklist_values=["New", "Won", "Lost"])
    s.create_field(w.admin, "deal", field_api="email", label="Email", type="email", unique=True)
    s.update_object(w.admin, "deal", list_columns=["name", "amount", "stage"])
    # standard users may create/edit records of this object
    prof = s.get_profile_permissions(w.admin, [p for p in __import__("accounts.users", fromlist=["x"]).list_profiles(w.admin) if p["name"] == "Standard User"][0]["id"])
    w.std_profile = prof["profile"]["id"]
    s.set_object_permission(w.admin, w.std_profile, "deal", read=True, create=True, edit=True)


def test_standard_objects_seeded(world):
    names = {o["api_name"] for o in s.list_objects(world.admin)}
    assert {"account", "contact"} <= names
    u = world.add_user("sam@acme.test")
    assert {"account", "contact"} <= {o["api_name"] for o in s.list_objects(u)}
    meta = s.object_meta(u, "account")
    assert any(f["api_name"] == "industry" and f["type"] == "picklist" for f in meta["fields"])


def test_validation(world):
    make_deal_object(world)
    u = world.add_user("sam@acme.test")
    e = err(s.create_record, u, "deal", {"amount": "abc", "stage": "Maybe", "email": "nope"})
    assert set(e.extra["fields"]) == {"name", "amount", "stage", "email"}
    ok = s.create_record(u, "deal", {"name": "Big deal", "amount": "1500.50", "stage": "New", "email": "a@b.co"})
    assert ok["data"]["amount"] == 1500.5 and ok["name"] == "Big deal"
    e = err(s.create_record, u, "deal", {"name": "Dup", "email": "a@b.co"})
    assert "email" in e.extra["fields"]  # unique
    e = err(s.create_record, u, "deal", {"name": "x", "bogus": 1})
    assert e.extra["fields"]["bogus"] == "Unknown field."


def test_private_visibility_hierarchy_and_sharing(world):
    make_deal_object(world)
    boss_role = s.create_role(world.admin, "Sales Manager")
    rep_role = s.create_role(world.admin, "Sales Rep", boss_role)
    peer_role = s.create_role(world.admin, "Other Team")
    boss = world.add_user("boss@acme.test", role_id=boss_role)
    rep = world.add_user("rep@acme.test", role_id=rep_role)
    peer = world.add_user("peer@acme.test", role_id=peer_role)
    rec = s.create_record(rep, "deal", {"name": "Rep deal", "stage": "New"})
    rid = rec["id"]
    assert s.list_records(rep, "deal")["total"] == 1
    assert s.list_records(boss, "deal")["total"] == 1          # manager sees subordinate's record
    assert s.list_records(peer, "deal")["total"] == 0          # unrelated user does not
    assert err(s.get_record, peer, "deal", rid).status == 404
    # manager can edit it (hierarchy), peer cannot even see it
    s.update_record(boss, "deal", rid, {"stage": "Won"})
    # manual share: read only
    sh = s.add_share(rep, "deal", rid, user_id=peer.user_id, access_level="read")
    assert s.get_record(peer, "deal", rid)["permissions"]["edit"] is False
    assert err(s.update_record, peer, "deal", rid, {"stage": "Lost"}).status == 403
    s.remove_share(rep, "deal", rid, sh)
    assert err(s.get_record, peer, "deal", rid).status == 404
    s.add_share(rep, "deal", rid, user_id=peer.user_id, access_level="edit")
    s.update_record(peer, "deal", rid, {"stage": "Lost"})
    # peer cannot share it onwards? they have edit access -> allowed; but a stranger cannot
    stranger = world.add_user("x@acme.test")
    assert err(s.add_share, stranger, "deal", rid, user_id=stranger.user_id).status == 404


def test_sharing_rule_by_criteria(world):
    make_deal_object(world)
    team = s.create_role(world.admin, "Finance")
    fin = world.add_user("fin@acme.test", role_id=team)
    rep = world.add_user("rep@acme.test")
    s.create_record(rep, "deal", {"name": "Won one", "stage": "Won"})
    s.create_record(rep, "deal", {"name": "New one", "stage": "New"})
    assert s.list_records(fin, "deal")["total"] == 0
    s.create_sharing_rule(world.admin, name="Won to Finance", object_api="deal", criteria_field="stage", criteria_op="eq",
                          criteria_value="Won", role_id=team, access_level="read")
    r = s.list_records(fin, "deal")
    assert r["total"] == 1 and r["items"][0]["name"] == "Won one"


def test_public_models_and_object_permissions(world):
    make_deal_object(world, sharing="public_read")
    rep = world.add_user("rep@acme.test")
    other = world.add_user("other@acme.test")
    rid = s.create_record(rep, "deal", {"name": "Open deal"})["id"]
    assert s.list_records(other, "deal")["total"] == 1              # public read
    assert err(s.update_record, other, "deal", rid, {"stage": "Won"}).status == 403  # but not edit
    s.update_object(world.admin, "deal", sharing_model="public_rw")
    s.update_record(other, "deal", rid, {"stage": "Won"})
    # no delete permission by default -> 403, then grant it
    assert err(s.delete_record, other, "deal", rid).status == 403
    s.set_object_permission(world.admin, world.std_profile, "deal", delete=True)
    s.delete_record(other, "deal", rid)
    assert s.list_records(rep, "deal")["total"] == 0
    # profile with no permission on the object at all
    s.set_object_permission(world.admin, world.std_profile, "deal", read=False)
    assert err(s.list_records, rep, "deal").status == 403
    assert "deal" not in {o["api_name"] for o in s.list_objects(rep)}


def test_field_level_security(world):
    make_deal_object(world, sharing="public_rw")
    rep = world.add_user("rep@acme.test")
    amount_id = [f for f in s.object_meta(world.admin, "deal")["fields"] if f["api_name"] == "amount"][0]["id"]
    rid = s.create_record(world.admin, "deal", {"name": "Secret", "amount": 99})["id"]
    assert s.get_record(rep, "deal", rid)["data"]["amount"] == 99
    s.set_field_permission(world.admin, world.std_profile, amount_id, can_read=True, can_edit=False)
    assert err(s.update_record, rep, "deal", rid, {"amount": 5}).extra["fields"]["amount"] == "You cannot edit this field."
    s.set_field_permission(world.admin, world.std_profile, amount_id, can_read=False, can_edit=False)
    assert "amount" not in s.get_record(rep, "deal", rid)["data"]
    assert all(f["api_name"] != "amount" for f in s.object_meta(rep, "deal")["fields"])


def test_setup_is_admin_only_and_roles_safe(world):
    rep = world.add_user("rep@acme.test")
    assert err(s.create_object, rep, api_name="x1", label="X", plural_label="Xs").status == 403
    assert err(s.create_role, rep, "Hacker").status == 403
    a = s.create_role(world.admin, "A")
    b = s.create_role(world.admin, "B", a)
    assert err(s.update_role, world.admin, a, parent_id=b).status == 422      # loop
    assert err(s.delete_role, world.admin, a).status == 409                    # has child
    assert err(s.create_object, world.admin, api_name="Bad Name", label="X", plural_label="X").status == 422


def test_lookup_and_records_search_sort(world):
    acme = s.create_record(world.admin, "account", {"name": "Acme Metals", "industry": "Metals"})
    s.create_record(world.admin, "account", {"name": "Zed Coffee", "industry": "Coffee"})
    c = s.create_record(world.admin, "contact", {"name": "Ali Khan", "account": acme["id"]})
    assert c["lookups"]["account"]["name"] == "Acme Metals"
    assert err(s.create_record, world.admin, "contact", {"name": "Bad", "account": "00000000-0000-0000-0000-000000000000"}).status == 422
    r = s.list_records(world.admin, "account", q="coffee")
    assert [i["name"] for i in r["items"]] == ["Zed Coffee"]
    r = s.list_records(world.admin, "account", sort="industry", direction="asc")
    assert [i["data"]["industry"] for i in r["items"]] == ["Coffee", "Metals"]
    assert [x["name"] for x in s.lookup_search(world.admin, "account", "acm")] == ["Acme Metals"]


def test_tenant_isolation_of_records(world, make_tenant):
    from accounts import service
    from accounts.sessions import load_session
    s.create_record(world.admin, "account", {"name": "Only in acme"})
    make_tenant("beta", "boss@beta.test")
    other = load_session(service.login(tenant_slug="beta", email="boss@beta.test", password="Correct-Horse-42x")["token"])
    assert s.list_records(other, "account")["total"] == 0
    from core.tenancy import tenant_tx
    from crm.models import Record
    with tenant_tx(other.tenant_id):
        assert Record.objects.count() == 0
    # and the raw tables are protected for the app role
    with tenant_tx(world.admin.tenant_id):
        assert Record.objects.count() == 1


def test_audit_trail_for_records(world):
    r = s.create_record(world.admin, "account", {"name": "Audited"})
    s.update_record(world.admin, "account", r["id"], {"name": "Audited 2"})
    s.delete_record(world.admin, "account", r["id"])
    from accounts import users
    actions = [a["action"] for a in users.list_audit(world.admin, limit=20)]
    for a in ("record.create", "record.update", "record.delete"):
        assert a in actions
