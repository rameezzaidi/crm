import json

import pyotp
from django.test import Client


def post(c, url, body):
    return c.post(url, data=json.dumps(body), content_type="application/json", HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)


def fresh():
    c = Client(enforce_csrf_checks=True)
    c.get("/login")  # sets the csrftoken cookie
    return c


def test_csrf_enforced():
    c = Client(enforce_csrf_checks=True)
    r = c.post("/api/v1/auth/login", data="{}", content_type="application/json")
    assert r.status_code == 403


def test_security_headers():
    r = Client().get("/login")
    assert "script-src 'self'" in r["Content-Security-Policy"]
    assert r["X-Content-Type-Options"] == "nosniff"


def test_login_http_flow(make_tenant, enforce_mfa):
    t, _ = make_tenant()
    enforce_mfa(t.id)  # optional by default; here we test the enforced path
    c = fresh()
    bad = post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "admin@acme.test", "password": "nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    assert c.get("/api/v1/me").status_code == 401
    ok = post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "admin@acme.test", "password": "Correct-Horse-42x"})
    assert ok.status_code == 200 and ok.json()["mfa_enrolment_required"] is True
    cookie = ok.cookies["tigcrm_session"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    # when an admin enforces it, users without two-step are fenced into the security page
    assert c.get("/api/v1/users").status_code == 403
    assert c.get("/workspace").status_code == 302 and c.get("/workspace")["Location"] == "/workspace/security"
    assert c.get("/workspace/security").status_code == 200
    start = post(c, "/api/v1/auth/mfa/enroll", {}).json()
    assert post(c, "/api/v1/auth/mfa/enroll/confirm", {"code": pyotp.TOTP(start["secret"]).now()}).status_code == 200
    assert c.get("/api/v1/users").status_code == 200
    assert c.get("/workspace").status_code == 200
    assert c.get("/api/v1/audit").json()["entries"]
    post(c, "/api/v1/auth/logout", {})
    assert c.get("/api/v1/me").status_code == 401


def test_validation_error_shape():
    c = fresh()
    r = post(c, "/api/v1/auth/login", {"tenant": "", "email": "x"})
    assert r.status_code == 422 and "fields" in r.json()["error"]


def test_standard_user_cannot_manage_users(make_tenant):
    from accounts import service, users
    from accounts.sessions import load_session
    make_tenant()
    admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x")["token"])
    std = [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]
    users.create_user(admin, email="u@acme.test", full_name="U", profile_id=std["id"])
    from core.models import OutboxEmail
    from core.tenancy import tenant_tx
    with tenant_tx(admin.tenant_id):
        token = OutboxEmail.objects.get(to_address="u@acme.test").body_text.split("token=")[1].split()[0]
    service.reset_password(token=token, new_password="User-Pass-123456")
    c = fresh()
    assert post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "u@acme.test", "password": "User-Pass-123456"}).status_code == 200
    assert c.get("/api/v1/users").status_code == 403
    assert c.get("/api/v1/audit").status_code == 403
    assert c.get("/workspace/setup/users").status_code == 302


def test_dashboard_and_remember_me(make_tenant):
    from django.utils import timezone
    from accounts.sessions import load_session
    from core.models import Session
    from core.tenancy import tenant_tx
    make_tenant()
    c = fresh()
    r = post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "admin@acme.test", "password": "Correct-Horse-42x", "remember_days": 7})
    assert r.status_code == 200
    assert int(r.cookies["tigcrm_session"]["max-age"]) == 7 * 86400
    ctx = load_session(r.cookies["tigcrm_session"].value)
    with tenant_tx(ctx.tenant_id):
        s = Session.objects.get(id=ctx.session_id)
        assert (s.absolute_expires_at - timezone.now()).days >= 6
    # invalid duration is rejected, default is a short session
    assert post(fresh(), "/api/v1/auth/login", {"tenant": "acme", "email": "a@b.co", "password": "x", "remember_days": 365}).status_code == 422
    c2 = fresh()
    r2 = post(c2, "/api/v1/auth/login", {"tenant": "acme", "email": "admin@acme.test", "password": "Correct-Horse-42x"})
    assert int(r2.cookies["tigcrm_session"]["max-age"]) == 12 * 3600
    # two-step is optional: no MFA setup needed to use the dashboard
    assert c2.get("/api/v1/dashboard").status_code == 200


def test_crm_api_http(make_tenant):
    from accounts import service, users
    from accounts.sessions import load_session
    from core.models import OutboxEmail
    from core.tenancy import tenant_tx
    make_tenant()
    admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x")["token"])
    std = [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]
    users.create_user(admin, email="u@acme.test", full_name="U", profile_id=std["id"])
    with tenant_tx(admin.tenant_id):
        token = OutboxEmail.objects.get(to_address="u@acme.test").body_text.split("token=")[1].split()[0]
    service.reset_password(token=token, new_password="User-Pass-123456")
    c = fresh()
    post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "u@acme.test", "password": "User-Pass-123456"})
    objs = c.get("/api/v1/objects").json()["objects"]
    assert {"account", "contact"} <= {o["api_name"] for o in objs}
    r = post(c, "/api/v1/objects/account/records", {"data": {"name": "Via HTTP", "industry": "Metals"}})
    assert r.status_code == 201 and r.json()["name"] == "Via HTTP"
    bad = post(c, "/api/v1/objects/account/records", {"data": {"industry": "Nope"}})
    assert bad.status_code == 422 and set(bad.json()["error"]["fields"]) == {"name", "industry"}
    assert c.get("/api/v1/objects/account/records?q=http").json()["total"] == 1
    # setup endpoints are admin-only
    assert post(c, "/api/v1/objects", {"api_name": "hack", "label": "H", "plural_label": "Hs"}).status_code == 403
    assert c.get("/api/v1/sharing-rules").status_code == 403
    assert c.get("/workspace/setup/objects").status_code == 302
    assert c.get("/workspace/o/account").status_code == 200
    assert c.get("/workspace/o/nope").status_code == 404
    # CSRF still enforced on the new endpoints
    raw = Client(enforce_csrf_checks=True)
    assert raw.post("/api/v1/objects/account/records", data="{}", content_type="application/json").status_code == 403


def test_admin_can_toggle_mfa_requirement(make_tenant):
    from accounts import service, users
    from accounts.sessions import load_session
    from crm import service as crm
    make_tenant()
    admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x")["token"])
    std = [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]
    assert all(p["require_mfa"] is False for p in users.list_profiles(admin))  # off by default
    crm.set_profile_require_mfa(admin, std["id"], True)
    assert [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]["require_mfa"] is True
    crm.set_profile_require_mfa(admin, std["id"], False)
    assert [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]["require_mfa"] is False


def test_settings_policy_options(make_tenant):
    """Every security option is configurable: lockout can be switched off, password rules relaxed, remember-me disabled."""
    from accounts import service, tenant_settings
    from accounts.sessions import load_session
    from core.models import Session
    from core.tenancy import tenant_tx
    make_tenant()
    admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x")["token"])
    s = tenant_settings.get_settings(admin)
    assert s["security"]["lockout_enabled"] is True and s["security"]["password_min_length"] == 12
    # validation
    from core.errors import ApiError
    import pytest as _pt
    with _pt.raises(ApiError):
        tenant_settings.update_settings(admin, security={"lockout_attempts": 1})
    with _pt.raises(ApiError):
        tenant_settings.update_settings(admin, brand_primary="red")
    tenant_settings.update_settings(admin, brand_primary="#059669", security={"lockout_enabled": False, "password_min_length": 8,
                                                                             "password_require_mixed": False, "allow_remember_me": False,
                                                                             "idle_timeout_minutes": 120})
    # lockout disabled: many wrong passwords never lock the account
    for _ in range(8):
        service.login(tenant_slug="acme", email="admin@acme.test", password="Wrong-Password-1", ip=None)
    r = service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x", ip="9.9.9.9", remember_days=30)
    assert r["ok"] and r["remember_days"] == 0                     # remember-me disabled by the company
    ctx = load_session(r["token"])
    with tenant_tx(ctx.tenant_id):
        sess = Session.objects.get(id=ctx.session_id)
        assert 115 <= (sess.idle_expires_at - sess.created_at).total_seconds() / 60 <= 125   # idle timeout option applied
    # simple passwords now allowed (8 chars, no mixing)
    assert service.change_password(ctx, "Correct-Horse-42x", "simplepw", ip=None)["ok"] is True
    # and tighten again
    tenant_settings.update_settings(admin, security={"password_min_length": 14, "password_require_mixed": True})
    assert service.change_password(ctx, "simplepw", "Short-1", ip=None)["ok"] is False


def test_settings_endpoint_admin_only_and_theme_cookie(make_tenant):
    from accounts import service, users
    from accounts.sessions import load_session
    from core.models import OutboxEmail
    from core.tenancy import tenant_tx
    make_tenant()
    admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password="Correct-Horse-42x")["token"])
    std = [p for p in users.list_profiles(admin) if p["name"] == "Standard User"][0]
    users.create_user(admin, email="u@acme.test", full_name="U", profile_id=std["id"])
    with tenant_tx(admin.tenant_id):
        token = OutboxEmail.objects.get(to_address="u@acme.test").body_text.split("token=")[1].split()[0]
    service.reset_password(token=token, new_password="User-Pass-123456")
    c = fresh()
    post(c, "/api/v1/auth/login", {"tenant": "acme", "email": "u@acme.test", "password": "User-Pass-123456"})
    assert c.get("/api/v1/settings").status_code == 403
    assert c.get("/workspace/setup/settings").status_code == 302
    a = fresh()
    post(a, "/api/v1/auth/login", {"tenant": "acme", "email": "admin@acme.test", "password": "Correct-Horse-42x"})
    assert a.get("/api/v1/settings").json()["security"]["lockout_attempts"] == 5
    assert a.get("/workspace/setup/settings").status_code == 200
    # theme: cookie decides, default is light
    assert 'data-theme="light"' in a.get("/login").content.decode()
    a.cookies["theme"] = "dark"
    assert 'data-theme="dark"' in a.get("/login").content.decode()
