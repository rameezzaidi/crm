import re
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from core.crypto import random_token, sha256
from core.policy import get_policy
from core.models import Profile, Session, User
from core.tenancy import tenant_tx

SESSION_COOKIE = "tigcrm_session"
IDLE = timedelta(hours=1)  # sliding inactivity timeout
ABSOLUTE = timedelta(hours=12)  # hard limit
TOUCH_AFTER = timedelta(seconds=60)
_TOKEN = re.compile(r"^([0-9a-f-]{36})\.([A-Za-z0-9_-]{43})$", re.I)


@dataclass
class AuthContext:
    tenant_id: str
    session_id: str
    mfa_verified: bool
    user_id: str
    email: str
    full_name: str
    mfa_enabled: bool
    profile_name: str
    permissions: dict
    require_mfa: bool
    profile_id: str = ""
    role_id: str | None = None

    @property
    def mfa_enrolment_required(self) -> bool:
        """The profile demands MFA but this user has not set it up yet: only enrolment screens are allowed."""
        return self.require_mfa and not self.mfa_enabled

    def can(self, perm: str) -> bool:
        return self.permissions.get(perm) is True


def parse_token(token):
    m = _TOKEN.match(token or "")
    return (m.group(1).lower(), m.group(2)) if m else None


REMEMBER_CHOICES = (0, 1, 7, 30)  # days; 0 = normal short session


def create_session(tenant_id, user_id, *, mfa_verified: bool, ip=None, user_agent=None, remember_days: int = 0, idle_minutes: int = 60) -> tuple[str, str]:
    """Call inside tenant_tx. Returns (session_id, cookie token).
    remember_days > 0 ("keep me signed in") makes the session last that many days; it can still be revoked any time."""
    secret = random_token(32)
    now = timezone.now()
    if remember_days not in REMEMBER_CHOICES:
        remember_days = 0
    if remember_days:
        idle = absolute = now + timedelta(days=remember_days)
    else:
        idle, absolute = now + timedelta(minutes=idle_minutes), now + ABSOLUTE
    s = Session.objects.create(
        tenant_id=tenant_id, user_id=user_id, token_hash=sha256(secret), mfa_verified=mfa_verified, ip=ip,
        user_agent=(user_agent or "")[:300] or None, idle_expires_at=idle, absolute_expires_at=absolute,
    )
    return str(s.id), f"{tenant_id}.{secret}"


def load_session(token) -> AuthContext | None:
    """Resolve a cookie value to an AuthContext, or None if missing/expired/revoked/user not active."""
    t = parse_token(token)
    if not t:
        return None
    tenant_id, secret = t
    with tenant_tx(tenant_id):
        s = Session.objects.filter(token_hash=sha256(secret)).first()
        if not s:
            return None
        now = timezone.now()
        if s.revoked_at or s.idle_expires_at < now or s.absolute_expires_at < now:
            return None
        u = User.objects.filter(id=s.user_id).first()
        if not u or u.status != "active":
            return None
        p = Profile.objects.get(id=u.profile_id)
        if now - s.last_seen_at > TOUCH_AFTER:
            remembered = s.absolute_expires_at - s.created_at > ABSOLUTE  # "keep me signed in" session: no 1 h idle cut-off
            window = (s.absolute_expires_at - s.created_at) if remembered else timedelta(minutes=get_policy(tenant_id)["idle_timeout_minutes"])
            Session.objects.filter(id=s.id).update(last_seen_at=now, idle_expires_at=min(now + window, s.absolute_expires_at))
        return AuthContext(
            tenant_id=tenant_id, session_id=str(s.id), mfa_verified=s.mfa_verified, user_id=str(u.id), email=u.email,
            full_name=u.full_name, mfa_enabled=u.mfa_enabled, profile_name=p.name,
            permissions=p.system_permissions or {}, require_mfa=p.require_mfa,
            profile_id=str(u.profile_id), role_id=str(u.role_id) if u.role_id else None,
        )


def revoke_session(session_id):
    Session.objects.filter(id=session_id, revoked_at__isnull=True).update(revoked_at=timezone.now())


def revoke_user_sessions(user_id, except_session_id=None):
    qs = Session.objects.filter(user_id=user_id, revoked_at__isnull=True)
    if except_session_id:
        qs = qs.exclude(id=except_session_id)
    qs.update(revoked_at=timezone.now())
