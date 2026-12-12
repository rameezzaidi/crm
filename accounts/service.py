"""Authentication services. No HTTP types here, so everything is unit-testable."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from core.audit import audit
from core.crypto import decrypt_secret, encrypt_secret, random_token, sha256
from core.policy import get_policy
from core.models import LoginHistory, OutboxEmail, PasswordResetToken, Profile, Session, Tenant, User
from core.ratelimit import rate_limit
from core.tenancy import resolve_tenant, tenant_tx

from .passwords import dummy_verify, hash_password, password_problems, verify_password
from .sessions import AuthContext, create_session, parse_token, revoke_session, revoke_user_sessions
from .totp import new_secret, qr_data_url, verify_totp

RESET_TTL = timedelta(hours=1)
INVITE_TTL = timedelta(hours=72)


def _log_login(tenant_id, email, outcome, user_id, ip, ua):
    LoginHistory.objects.create(tenant_id=tenant_id, user_id=user_id, email=email[:255], outcome=outcome, ip=ip,
                                user_agent=(ua or "")[:300] or None)


def _register_failure(tenant_id, user: User, ip):
    """Count a failed credential / MFA attempt; lock the account when the company's lockout option is on."""
    pol = get_policy(tenant_id)
    if not pol["lockout_enabled"]:
        return
    nxt = user.failed_attempts + 1
    if nxt >= pol["lockout_attempts"]:
        User.objects.filter(id=user.id).update(failed_attempts=0, locked_until=timezone.now() + timedelta(minutes=pol["lockout_minutes"]))
        audit(tenant_id, "auth.lockout", actor=user.id, object_type="user", record_id=user.id, ip=ip)
    else:
        User.objects.filter(id=user.id).update(failed_attempts=nxt)


def login(*, tenant_slug, email, password, ip=None, user_agent=None, remember_days=0) -> dict:
    """Returns {"ok": True, token, mfa_required, mfa_enrolment_required} or {"ok": False, "reason": invalid|rate_limited}."""
    email = (email or "").strip().lower()
    ok1, r1 = rate_limit(f"login:{ip}:{email}", 10, 60)
    ok2, r2 = rate_limit(f"login-ip:{ip}", 60, 60)
    if not (ok1 and ok2):
        return {"ok": False, "reason": "rate_limited", "retry_after": max(r1, r2)}
    tenant = resolve_tenant(tenant_slug)
    if not tenant:
        dummy_verify(password)
        return {"ok": False, "reason": "invalid"}
    tid = tenant["id"]
    with tenant_tx(tid):
        pol = get_policy(tid)
        u = User.objects.filter(email__iexact=email).first()
        if not u or not u.password_hash:
            dummy_verify(password)
            _log_login(tid, email, "unknown_user", None, ip, user_agent)
            return {"ok": False, "reason": "invalid"}
        if pol["lockout_enabled"] and u.locked_until and u.locked_until > timezone.now():
            dummy_verify(password)
            _log_login(tid, email, "locked", u.id, ip, user_agent)
            return {"ok": False, "reason": "invalid"}
        if not verify_password(u.password_hash, password):
            _log_login(tid, email, "bad_password", u.id, ip, user_agent)
            _register_failure(tid, u, ip)
            return {"ok": False, "reason": "invalid"}
        if u.status != "active":
            _log_login(tid, email, "inactive", u.id, ip, user_agent)
            return {"ok": False, "reason": "invalid"}
        p = Profile.objects.get(id=u.profile_id)
        User.objects.filter(id=u.id).update(failed_attempts=0, locked_until=None, last_login_at=timezone.now())
        if not pol["allow_remember_me"]:
            remember_days = 0
        else:
            remember_days = max([d for d in (0, 1, 7, 30) if d <= min(remember_days, pol["max_remember_days"])] or [0])
        _sid, token = create_session(tid, u.id, mfa_verified=not u.mfa_enabled, ip=ip, user_agent=user_agent,
                                     remember_days=remember_days, idle_minutes=pol["idle_timeout_minutes"])
        _log_login(tid, email, "success", u.id, ip, user_agent)
        audit(tid, "auth.login", actor=u.id, object_type="user", record_id=u.id, ip=ip)
        return {"ok": True, "token": token, "tenant_id": tid, "remember_days": remember_days, "mfa_required": u.mfa_enabled,
                "mfa_enrolment_required": p.require_mfa and not u.mfa_enabled}


def logout(ctx: AuthContext, ip=None):
    with tenant_tx(ctx.tenant_id):
        revoke_session(ctx.session_id)
        audit(ctx.tenant_id, "auth.logout", actor=ctx.user_id, ip=ip)


def verify_mfa_code(ctx: AuthContext, code: str, ip=None, user_agent=None) -> bool:
    """Second step of login: check the 6-digit code for a session that is still 'pending MFA'."""
    if not rate_limit(f"mfa:{ctx.user_id}", 10, 60)[0]:
        return False
    with tenant_tx(ctx.tenant_id):
        u = User.objects.get(id=ctx.user_id)
        if not u.mfa_enabled or not u.mfa_secret_enc:
            return False
        if get_policy(ctx.tenant_id)["lockout_enabled"] and u.locked_until and u.locked_until > timezone.now():
            return False
        if not verify_totp(decrypt_secret(u.mfa_secret_enc), (code or "").strip()):
            _log_login(ctx.tenant_id, u.email, "mfa_failed", u.id, ip, user_agent)
            _register_failure(ctx.tenant_id, u, ip)
            return False
        Session.objects.filter(id=ctx.session_id).update(mfa_verified=True)
        User.objects.filter(id=u.id).update(failed_attempts=0)
        audit(ctx.tenant_id, "auth.mfa_verified", actor=u.id, ip=ip)
        return True


def start_mfa_enrolment(ctx: AuthContext) -> dict:
    with tenant_tx(ctx.tenant_id):
        u = User.objects.get(id=ctx.user_id)
        if u.mfa_enabled:
            return {"already_enabled": True}
        secret = new_secret()
        User.objects.filter(id=u.id).update(mfa_secret_enc=encrypt_secret(secret))
        issuer = Tenant.objects.get(id=ctx.tenant_id).name
        uri, qr = qr_data_url(issuer, u.email, secret)
        return {"already_enabled": False, "secret": secret, "uri": uri, "qr_data_url": qr}


def confirm_mfa_enrolment(ctx: AuthContext, code: str, ip=None) -> bool:
    with tenant_tx(ctx.tenant_id):
        u = User.objects.get(id=ctx.user_id)
        if u.mfa_enabled or not u.mfa_secret_enc:
            return False
        if not verify_totp(decrypt_secret(u.mfa_secret_enc), (code or "").strip()):
            return False
        User.objects.filter(id=u.id).update(mfa_enabled=True)
        Session.objects.filter(id=ctx.session_id).update(mfa_verified=True)
        audit(ctx.tenant_id, "auth.mfa_enabled", actor=u.id, object_type="user", record_id=u.id, ip=ip)
        return True


def queue_token_email(tenant_id, slug, user: User, *, ttl: timedelta, kind: str):
    """Inside tenant_tx. Stores a hashed single-use token and queues the email (sender arrives in Phase 6)."""
    secret = random_token(32)
    PasswordResetToken.objects.create(tenant_id=tenant_id, user_id=user.id, token_hash=sha256(secret),
                                      expires_at=timezone.now() + ttl)
    link = f"{settings.APP_URL}/reset-password?tenant={slug}&token={tenant_id}.{secret}"
    if kind == "invite":
        subject, body = "You have been invited", f"You have been invited to the CRM. Set your password here (valid 72 hours):\n{link}\n"
    else:
        subject, body = "Reset your password", f"Use this link to reset your password (valid 1 hour). If you did not ask for it, ignore this email.\n{link}\n"
    OutboxEmail.objects.create(tenant_id=tenant_id, to_address=user.email, subject=subject, body_text=body)


def request_password_reset(*, tenant_slug, email, ip=None) -> None:
    """Always 'succeeds' for the caller, so it cannot be used to discover accounts."""
    email = (email or "").strip().lower()
    if not rate_limit(f"reset:{ip}:{email}", 5, 15 * 60)[0]:
        return
    tenant = resolve_tenant(tenant_slug)
    if not tenant:
        return
    with tenant_tx(tenant["id"]):
        u = User.objects.filter(email__iexact=email).first()
        if not u or u.status not in ("active", "invited"):
            return
        queue_token_email(tenant["id"], tenant["slug"], u, ttl=RESET_TTL, kind="reset")
        audit(tenant["id"], "auth.password_reset_requested", actor=u.id, ip=ip)


def reset_password(*, token, new_password, ip=None) -> dict:
    bad = {"ok": False, "problems": ["This link is invalid or has expired."]}
    t = parse_token(token)
    if not t:
        return bad
    tenant_id, secret = t
    with tenant_tx(tenant_id):
        row = PasswordResetToken.objects.filter(token_hash=sha256(secret), used_at__isnull=True,
                                                expires_at__gt=timezone.now()).first()
        if not row:
            return bad
        u = User.objects.filter(id=row.user_id).first()
        if not u or u.status not in ("active", "invited"):
            return bad
        problems = password_problems(new_password, u.email, get_policy(tenant_id))
        if problems:
            return {"ok": False, "problems": problems}
        was_invited = u.status == "invited"
        User.objects.filter(id=u.id).update(password_hash=hash_password(new_password), password_changed_at=timezone.now(),
                                            status="active", failed_attempts=0, locked_until=None)
        PasswordResetToken.objects.filter(user_id=u.id).update(used_at=timezone.now())
        revoke_user_sessions(u.id)
        audit(tenant_id, "user.activated" if was_invited else "auth.password_reset", actor=u.id,
              object_type="user", record_id=u.id, ip=ip)
        return {"ok": True}


def change_password(ctx: AuthContext, current: str, new: str, ip=None) -> dict:
    with tenant_tx(ctx.tenant_id):
        u = User.objects.get(id=ctx.user_id)
        if not u.password_hash or not verify_password(u.password_hash, current):
            return {"ok": False, "problems": ["Current password is incorrect."]}
        problems = password_problems(new, u.email, get_policy(ctx.tenant_id))
        if problems:
            return {"ok": False, "problems": problems}
        User.objects.filter(id=u.id).update(password_hash=hash_password(new), password_changed_at=timezone.now())
        revoke_user_sessions(u.id, except_session_id=ctx.session_id)
        audit(ctx.tenant_id, "auth.password_changed", actor=u.id, object_type="user", record_id=u.id, ip=ip)
        return {"ok": True}


def list_own_sessions(ctx: AuthContext) -> list[dict]:
    now = timezone.now()
    with tenant_tx(ctx.tenant_id):
        qs = Session.objects.filter(user_id=ctx.user_id, revoked_at__isnull=True, idle_expires_at__gt=now,
                                    absolute_expires_at__gt=now).order_by("-last_seen_at")
        return [{"id": str(s.id), "ip": s.ip, "user_agent": s.user_agent, "last_seen_at": s.last_seen_at.isoformat(),
                 "current": str(s.id) == ctx.session_id} for s in qs]


def revoke_own_session(ctx: AuthContext, session_id, ip=None) -> bool:
    with tenant_tx(ctx.tenant_id):
        n = Session.objects.filter(id=session_id, user_id=ctx.user_id, revoked_at__isnull=True).update(revoked_at=timezone.now())
        if n:
            audit(ctx.tenant_id, "auth.session_revoked", actor=ctx.user_id, record_id=session_id, ip=ip)
        return n > 0
