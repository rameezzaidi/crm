from typing import Literal
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, EmailStr, Field

from core.errors import ApiError

from . import service, tenant_settings, users
from .http import api, authenticate, clear_session_cookie, client_ip, parse, set_session_cookie
from .sessions import SESSION_COOKIE, load_session


class LoginIn(BaseModel):
    tenant: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    remember_days: Literal[0, 1, 7, 30] = 0


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class ForgotIn(BaseModel):
    tenant: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class ChangeIn(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=1, max_length=200)


class UserCreateIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    profile_id: UUID


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    profile_id: UUID | None = None
    status: Literal["active", "frozen", "deactivated"] | None = None


def ok(data=None, status=200):
    return JsonResponse(data if data is not None else {"ok": True}, status=status)


def _ua(request):
    return request.META.get("HTTP_USER_AGENT")


@require_http_methods(["GET"])
def health(request):
    return ok({"status": "ok"})


@require_http_methods(["POST"])
@api
def login(request):
    b = parse(request, LoginIn)
    r = service.login(tenant_slug=b.tenant.strip().lower(), email=b.email, password=b.password, ip=client_ip(request),
                      user_agent=_ua(request), remember_days=b.remember_days)
    if not r["ok"]:
        if r["reason"] == "rate_limited":
            raise ApiError(429, "rate_limited", "Too many attempts. Please wait a minute.", retry_after=r["retry_after"])
        raise ApiError(401, "invalid_credentials", "Company ID, email or password is incorrect.")
    resp = ok({"mfa_required": r["mfa_required"], "mfa_enrolment_required": r["mfa_enrolment_required"]})
    set_session_cookie(resp, r["token"], r["remember_days"])
    return resp


@require_http_methods(["POST"])
@api
def logout(request):
    ctx = load_session(request.COOKIES.get(SESSION_COOKIE))
    if ctx:
        service.logout(ctx, ip=client_ip(request))
    resp = ok()
    clear_session_cookie(resp)
    return resp


@require_http_methods(["GET"])
@api
def me(request):
    c = authenticate(request, allow_enrolment=True)
    from core.models import Tenant
    from core.tenancy import tenant_tx
    with tenant_tx(c.tenant_id):
        slug = Tenant.objects.get(id=c.tenant_id).slug
    return ok({"tenant": {"slug": slug}, "id": c.user_id, "email": c.email, "full_name": c.full_name, "profile": c.profile_name,
               "permissions": c.permissions, "mfa_enabled": c.mfa_enabled,
               "mfa_enrolment_required": c.mfa_enrolment_required})


@require_http_methods(["POST"])
@api
def mfa_verify(request):
    c = authenticate(request, allow_pending_mfa=True, allow_enrolment=True)
    b = parse(request, CodeIn)
    if not service.verify_mfa_code(c, b.code, ip=client_ip(request), user_agent=_ua(request)):
        raise ApiError(401, "invalid_code", "That code is not valid. Try the next one.")
    return ok()


@require_http_methods(["POST"])
@api
def mfa_enroll(request):
    c = authenticate(request, allow_enrolment=True)
    return ok(service.start_mfa_enrolment(c))


@require_http_methods(["POST"])
@api
def mfa_enroll_confirm(request):
    c = authenticate(request, allow_enrolment=True)
    b = parse(request, CodeIn)
    if not service.confirm_mfa_enrolment(c, b.code, ip=client_ip(request)):
        raise ApiError(422, "invalid_code", "That code is not valid. Check your authenticator app and try again.")
    return ok()


@require_http_methods(["POST"])
@api
def password_forgot(request):
    b = parse(request, ForgotIn)
    service.request_password_reset(tenant_slug=b.tenant.strip().lower(), email=b.email, ip=client_ip(request))
    return ok({"ok": True, "message": "If that account exists, a reset link has been sent."})


@require_http_methods(["POST"])
@api
def password_reset(request):
    b = parse(request, ResetIn)
    r = service.reset_password(token=b.token, new_password=b.password, ip=client_ip(request))
    if not r["ok"]:
        raise ApiError(422, "password_rejected", r["problems"][0], problems=r["problems"])
    return ok()


@require_http_methods(["POST"])
@api
def password_change(request):
    c = authenticate(request, allow_enrolment=True)
    b = parse(request, ChangeIn)
    r = service.change_password(c, b.current, b.new, ip=client_ip(request))
    if not r["ok"]:
        raise ApiError(422, "password_rejected", r["problems"][0], problems=r["problems"])
    return ok()


@require_http_methods(["GET"])
@api
def sessions_list(request):
    c = authenticate(request, allow_enrolment=True)
    return ok({"sessions": service.list_own_sessions(c)})


@require_http_methods(["DELETE"])
@api
def session_revoke(request, session_id):
    c = authenticate(request, allow_enrolment=True)
    if not service.revoke_own_session(c, session_id, ip=client_ip(request)):
        raise ApiError(404, "not_found", "Session not found.")
    return ok()


@require_http_methods(["GET", "POST"])
@api
def users_collection(request):
    c = authenticate(request, permission="manage_users")
    if request.method == "GET":
        return ok({"users": users.list_users(c)})
    b = parse(request, UserCreateIn)
    return ok(users.create_user(c, email=str(b.email), full_name=b.full_name.strip(), profile_id=b.profile_id,
                                ip=client_ip(request)), status=201)


@require_http_methods(["PATCH"])
@api
def user_item(request, user_id: UUID):
    c = authenticate(request, permission="manage_users")
    b = parse(request, UserUpdateIn)
    return ok(users.update_user(c, user_id, full_name=b.full_name, profile_id=b.profile_id, status=b.status,
                                ip=client_ip(request)))


@require_http_methods(["POST"])
@api
def user_reset_mfa(request, user_id: UUID):
    c = authenticate(request, permission="manage_users")
    users.reset_user_mfa(c, user_id, ip=client_ip(request))
    return ok()


@require_http_methods(["GET"])
@api
def profiles(request):
    c = authenticate(request, permission="manage_users")
    return ok({"profiles": users.list_profiles(c)})


@require_http_methods(["GET"])
@api
def audit_list(request):
    c = authenticate(request, permission="view_audit")
    before = request.GET.get("before")
    return ok({"entries": users.list_audit(c, before=int(before) if before and before.isdigit() else None,
                                           action=request.GET.get("action") or None,
                                           limit=int(request.GET.get("limit", 50)) if request.GET.get("limit", "50").isdigit() else 50)})


@require_http_methods(["GET"])
@api
def login_history(request):
    c = authenticate(request, permission="view_audit")
    return ok({"entries": users.list_login_history(c)})


@require_http_methods(["GET"])
@api
def dashboard(request):
    c = authenticate(request)
    return ok(users.dashboard_summary(c))


class SecurityIn(BaseModel):
    password_min_length: int | None = None
    password_require_mixed: bool | None = None
    lockout_enabled: bool | None = None
    lockout_attempts: int | None = None
    lockout_minutes: int | None = None
    idle_timeout_minutes: int | None = None
    allow_remember_me: bool | None = None
    max_remember_days: int | None = None


class SettingsIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    brand_primary: str | None = Field(default=None, max_length=7)
    security: SecurityIn | None = None


@require_http_methods(["GET", "PATCH"])
@api
def settings_view(request):
    c = authenticate(request, permission="manage_setup")
    if request.method == "GET":
        return ok(tenant_settings.get_settings(c))
    b = parse(request, SettingsIn)
    sec = b.security.model_dump(exclude_none=True) if b.security else None
    return ok(tenant_settings.update_settings(c, name=b.name, brand_primary=b.brand_primary, security=sec, ip=client_ip(request)))
