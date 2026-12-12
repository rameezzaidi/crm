"""User administration, audit and login-history queries."""
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from core.audit import audit
from core.errors import ApiError
from core.models import AuditLog, LoginHistory, Profile, Session, Tenant, User
from core.tenancy import tenant_tx

from .service import INVITE_TTL, queue_token_email
from .sessions import AuthContext, revoke_user_sessions


def _public(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "status": u.status, "profile_id": str(u.profile_id), "role_id": str(u.role_id) if u.role_id else None,
            "mfa_enabled": u.mfa_enabled, "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "locked_until": u.locked_until.isoformat() if u.locked_until else None, "created_at": u.created_at.isoformat()}


def list_profiles(ctx: AuthContext) -> list[dict]:
    with tenant_tx(ctx.tenant_id):
        return [{"id": str(p.id), "name": p.name, "description": p.description, "require_mfa": p.require_mfa}
                for p in Profile.objects.order_by("name")]


def list_users(ctx: AuthContext) -> list[dict]:
    with tenant_tx(ctx.tenant_id):
        return [_public(u) for u in User.objects.order_by("full_name")]


def create_user(ctx: AuthContext, *, email: str, full_name: str, profile_id, ip=None) -> dict:
    email = email.strip().lower()
    with tenant_tx(ctx.tenant_id):
        if User.objects.filter(email__iexact=email).exists():
            raise ApiError(409, "email_taken", "A user with this email already exists.")
        p = Profile.objects.filter(id=profile_id).first()
        if not p:
            raise ApiError(422, "validation", "Unknown profile.", fields={"profile_id": "Unknown profile."})
        u = User.objects.create(tenant_id=ctx.tenant_id, email=email, full_name=full_name, profile_id=p.id, status="invited")
        slug = Tenant.objects.get(id=ctx.tenant_id).slug
        queue_token_email(ctx.tenant_id, slug, u, ttl=INVITE_TTL, kind="invite")
        audit(ctx.tenant_id, "user.create", actor=ctx.user_id, object_type="user", record_id=u.id,
              detail={"email": email, "profile_id": str(p.id)}, ip=ip)
        return _public(u)


def update_user(ctx: AuthContext, user_id, *, full_name=None, profile_id=None, status=None, ip=None) -> dict:
    if str(user_id) == ctx.user_id and status and status != "active":
        raise ApiError(409, "self_lockout", "You cannot freeze or deactivate your own account.")
    with tenant_tx(ctx.tenant_id):
        u = User.objects.filter(id=user_id).first()
        if not u:
            raise ApiError(404, "not_found", "User not found.")
        changes = {}
        if full_name is not None and full_name != u.full_name:
            changes["full_name"] = {"from": u.full_name, "to": full_name}
            u.full_name = full_name
        if profile_id is not None and str(profile_id) != str(u.profile_id):
            if not Profile.objects.filter(id=profile_id).exists():
                raise ApiError(422, "validation", "Unknown profile.", fields={"profile_id": "Unknown profile."})
            changes["profile_id"] = {"from": str(u.profile_id), "to": str(profile_id)}
            u.profile_id = profile_id
        if status is not None and status != u.status:
            changes["status"] = {"from": u.status, "to": status}
            u.status = status
            if status == "active":
                u.failed_attempts, u.locked_until = 0, None
        if not changes:
            return _public(u)
        u.save()
        if status and status != "active":
            revoke_user_sessions(u.id)
        audit(ctx.tenant_id, "user.update", actor=ctx.user_id, object_type="user", record_id=u.id,
              detail={"changes": changes}, ip=ip)
        return _public(u)


def reset_user_mfa(ctx: AuthContext, user_id, ip=None) -> None:
    with tenant_tx(ctx.tenant_id):
        n = User.objects.filter(id=user_id).update(mfa_enabled=False, mfa_secret_enc=None)
        if not n:
            raise ApiError(404, "not_found", "User not found.")
        revoke_user_sessions(user_id)
        audit(ctx.tenant_id, "user.mfa_reset", actor=ctx.user_id, object_type="user", record_id=user_id, ip=ip)


def list_audit(ctx: AuthContext, *, before=None, action=None, limit=50) -> list[dict]:
    limit = min(max(limit or 50, 1), 200)
    with tenant_tx(ctx.tenant_id):
        qs = AuditLog.objects.order_by("-id")
        if before:
            qs = qs.filter(id__lt=before)
        if action:
            qs = qs.filter(action=action)
        return [{"id": a.id, "action": a.action, "object_type": a.object_type, "record_id": a.record_id, "detail": a.detail,
                 "ip": a.ip, "actor_user_id": str(a.actor_user_id) if a.actor_user_id else None,
                 "created_at": a.created_at.isoformat()} for a in qs[:limit]]


def list_login_history(ctx: AuthContext, limit=100) -> list[dict]:
    with tenant_tx(ctx.tenant_id):
        return [{"id": h.id, "email": h.email, "outcome": h.outcome, "ip": h.ip, "created_at": h.created_at.isoformat()}
                for h in LoginHistory.objects.order_by("-id")[: min(limit, 500)]]


def dashboard_summary(ctx: AuthContext) -> dict:
    """Numbers for the home dashboard. Admin-only figures are omitted for users without permissions."""
    now = timezone.now()
    since = now - timedelta(days=6)
    out = {"user": {"full_name": ctx.full_name, "profile": ctx.profile_name}}
    with tenant_tx(ctx.tenant_id):
        out["my_sessions"] = Session.objects.filter(user_id=ctx.user_id, revoked_at__isnull=True,
                                                    idle_expires_at__gt=now, absolute_expires_at__gt=now).count()
        if ctx.can("manage_users"):
            total = User.objects.count()
            by_status = dict(User.objects.values_list("status").annotate(n=Count("id")))
            mfa_on = User.objects.filter(mfa_enabled=True, status="active").count()
            active = by_status.get("active", 0)
            out["users"] = {"total": total, "active": active, "invited": by_status.get("invited", 0),
                            "frozen": by_status.get("frozen", 0), "deactivated": by_status.get("deactivated", 0),
                            "mfa_percent": round(100 * mfa_on / active) if active else 0}
            out["live_sessions"] = Session.objects.filter(revoked_at__isnull=True, idle_expires_at__gt=now,
                                                          absolute_expires_at__gt=now).count()
        if ctx.can("view_audit"):
            rows = (LoginHistory.objects.filter(created_at__gte=since.replace(hour=0, minute=0, second=0, microsecond=0))
                    .annotate(d=TruncDate("created_at")).values("d", "outcome").annotate(n=Count("id")))
            days = [(since + timedelta(days=i)).date() for i in range(7)]
            ok_by, bad_by = {}, {}
            for r in rows:
                (ok_by if r["outcome"] == "success" else bad_by)[r["d"]] = (ok_by if r["outcome"] == "success" else bad_by).get(r["d"], 0) + r["n"]
            out["signins"] = [{"date": d.isoformat(), "ok": ok_by.get(d, 0), "failed": bad_by.get(d, 0)} for d in days]
            out["failed_7d"] = sum(bad_by.values())
            out["recent"] = [{"action": a.action, "object_type": a.object_type, "created_at": a.created_at.isoformat()}
                             for a in AuditLog.objects.order_by("-id")[:8]]
    return out
