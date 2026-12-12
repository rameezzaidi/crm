"""HTTP helpers: JSON error mapping, authentication guard, cookies, client IP."""
import functools

from django.core.exceptions import RequestDataTooBig
import json

from django.conf import settings
from django.http import JsonResponse
from pydantic import BaseModel, ValidationError

from core.errors import ApiError

from .sessions import SESSION_COOKIE, AuthContext, load_session


def client_ip(request) -> str | None:
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    if fwd and settings.TRUST_PROXY:
        return fwd.split(",")[0].strip()[:64]
    return request.META.get("REMOTE_ADDR")


def err(status, code, message, **extra):
    body = {"error": {"code": code, "message": message, **extra}}
    return JsonResponse(body, status=status)


def api(view):
    """Map ApiError / validation errors to the standard {"error": {...}} JSON shape."""
    @functools.wraps(view)
    def wrapper(request, *a, **kw):
        try:
            return view(request, *a, **kw)
        except ApiError as e:
            return err(e.status, e.code, e.message, **e.extra)
        except RequestDataTooBig:
            return err(413, "too_large", "That request is too large.")
        except ValidationError as e:
            fields = {}
            for item in e.errors():
                key = ".".join(str(x) for x in item["loc"]) or "body"
                fields[key] = item["msg"]
            return err(422, "validation", "Please check the highlighted fields.", fields=fields)
    return wrapper


def parse(request, model: type[BaseModel]):
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        raise ApiError(400, "bad_json", "Request body must be JSON.")
    if not isinstance(data, dict):
        raise ApiError(400, "bad_json", "Request body must be a JSON object.")
    return model.model_validate(data)


def authenticate(request, *, permission=None, allow_pending_mfa=False, allow_enrolment=False) -> AuthContext:
    ctx = load_session(request.COOKIES.get(SESSION_COOKIE))
    if not ctx:
        raise ApiError(401, "unauthenticated", "Please sign in.")
    if ctx.mfa_enabled and not ctx.mfa_verified and not allow_pending_mfa:
        raise ApiError(401, "mfa_required", "Enter your two-step code.")
    if ctx.mfa_enrolment_required and not allow_enrolment:
        raise ApiError(403, "mfa_enrolment_required", "Set up two-step sign-in first.")
    if permission and not ctx.can(permission):
        raise ApiError(403, "forbidden", "You do not have permission to do this.")
    return ctx


def set_session_cookie(resp, token, remember_days=0):
    # remember_days == 0 -> max 12 h; otherwise the cookie lives as long as the server-side session
    resp.set_cookie(SESSION_COOKIE, token, max_age=(remember_days * 86400) if remember_days else 12 * 3600, httponly=True, secure=settings.IS_PROD, samesite="Lax", path="/")


def clear_session_cookie(resp):
    resp.delete_cookie(SESSION_COOKIE, path="/")
