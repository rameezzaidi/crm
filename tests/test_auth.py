import pyotp
import pytest

from accounts import service, users
from accounts.passwords import password_problems
from accounts.sessions import load_session
from accounts.totp import verify_totp
from core.crypto import decrypt_secret
from core.errors import ApiError
from core.models import AuditLog, OutboxEmail, User
from core.tenancy import tenant_tx

PW = "Correct-Horse-42x"


def login(slug="acme", email="admin@acme.test", pw=PW):
    return service.login(tenant_slug=slug, email=email, password=pw, ip="1.2.3.4")


def test_password_policy():
    assert password_problems("short1A")
    assert password_problems("alllowercase123456")
    assert password_problems("Admin-Password-1", "admin@x.test")  # contains the email name
    assert password_problems("Abcdefghijk1xyz") == []


def test_login_ok_and_session(make_tenant):
    t, _ = make_tenant()
    r = login()
    assert r["ok"] and r["mfa_required"] is False and r["mfa_enrolment_required"] is False   # two-step is optional
    ctx = load_session(r["token"])
    assert ctx and ctx.email == "admin@acme.test" and not ctx.mfa_enrolment_required


def test_mfa_can_be_enforced_per_profile(make_tenant, enforce_mfa):
    t, _ = make_tenant()
    enforce_mfa(t.id)
    r = login()
    assert r["mfa_enrolment_required"] is True
    assert load_session(r["token"]).mfa_enrolment_required


def test_uniform_failure(make_tenant):
    make_tenant()
    for kw in ({"slug": "nope"}, {"email": "ghost@acme.test"}, {"pw": "Wrong-Password-1"}):
        assert login(**kw) == {"ok": False, "reason": "invalid"}


def test_lockout_after_five_failures(make_tenant):
    make_tenant()
    for _ in range(5):
        login(pw="Wrong-Password-1")
    assert login()["ok"] is False  # correct password now refused: locked
    with tenant_tx(__import__("core.models", fromlist=["Tenant"]).Tenant.objects.using("owner").get(slug="acme").id):
        assert AuditLog.objects.filter(action="auth.lockout").count() == 1


def test_rate_limit(make_tenant):
    make_tenant()
    results = [login(pw="Wrong-Password-1") for _ in range(12)]
    assert any(r.get("reason") == "rate_limited" for r in results)


def test_mfa_enrolment_and_login(make_tenant):
    t, _ = make_tenant()
    ctx = load_session(login()["token"])
    start = service.start_mfa_enrolment(ctx)
    assert start["qr_data_url"].startswith("data:image/svg+xml")
    assert not service.confirm_mfa_enrolment(ctx, "000000")
    assert service.confirm_mfa_enrolment(ctx, pyotp.TOTP(start["secret"]).now())
    # secret is encrypted at rest
    with tenant_tx(t.id):
        u = User.objects.get(email="admin@acme.test")
        assert start["secret"] not in u.mfa_secret_enc
        assert decrypt_secret(u.mfa_secret_enc) == start["secret"]
    r = login()
    assert r["mfa_required"] is True
    ctx2 = load_session(r["token"])
    assert ctx2.mfa_verified is False
    assert not service.verify_mfa_code(ctx2, "000000")
    assert service.verify_mfa_code(ctx2, pyotp.TOTP(start["secret"]).now())
    assert load_session(r["token"]).mfa_verified is True


def test_password_reset_flow(make_tenant):
    t, _ = make_tenant()
    service.request_password_reset(tenant_slug="acme", email="admin@acme.test", ip="1.1.1.1")
    service.request_password_reset(tenant_slug="acme", email="ghost@acme.test", ip="1.1.1.1")  # silently ignored
    with tenant_tx(t.id):
        mails = list(OutboxEmail.objects.all())
    assert len(mails) == 1
    token = mails[0].body_text.split("token=")[1].split()[0]
    assert not service.reset_password(token=token, new_password="weak")["ok"]
    old = login()["token"]
    assert service.reset_password(token=token, new_password="Brand-New-Pass-77")["ok"]
    assert load_session(old) is None  # old sessions revoked
    assert not service.reset_password(token=token, new_password="Another-New-Pass-77")["ok"]  # single use
    assert login(pw="Brand-New-Pass-77")["ok"]


def test_invite_flow_and_freeze(make_tenant):
    t, _ = make_tenant()
    ctx = load_session(login()["token"])
    with tenant_tx(t.id):
        std = [p for p in users.list_profiles(ctx) if p["name"] == "Standard User"][0]
    created = users.create_user(ctx, email="New.Person@acme.test", full_name="New Person", profile_id=std["id"])
    assert created["email"] == "new.person@acme.test" and created["status"] == "invited"
    with pytest.raises(ApiError):
        users.create_user(ctx, email="new.person@acme.test", full_name="Dup", profile_id=std["id"])
    with tenant_tx(t.id):
        token = OutboxEmail.objects.get(to_address="new.person@acme.test").body_text.split("token=")[1].split()[0]
    assert service.reset_password(token=token, new_password="Invite-Pass-12345")["ok"]
    r = login(email="new.person@acme.test", pw="Invite-Pass-12345")
    assert r["ok"] and not r["mfa_enrolment_required"]
    users.update_user(ctx, created["id"], status="frozen")
    assert login(email="new.person@acme.test", pw="Invite-Pass-12345")["ok"] is False
    assert load_session(r["token"]) is None
    with pytest.raises(ApiError):
        users.update_user(ctx, ctx.user_id, status="frozen")  # self-lockout guard
