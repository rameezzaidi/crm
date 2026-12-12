"""Tenant-level options. EVERY security option is configurable by the company administrator (Setup → Settings).
Defaults are sensible but nothing is forced."""
from .models import Tenant

DEFAULTS = {
    "password_min_length": 12,        # 6–64
    "password_require_mixed": True,   # needs upper + lower + digit
    "lockout_enabled": True,
    "lockout_attempts": 5,            # 3–20
    "lockout_minutes": 15,            # 1–1440
    "idle_timeout_minutes": 60,       # 5–1440 (normal sessions; sliding)
    "allow_remember_me": True,
    "max_remember_days": 30,          # 1 | 7 | 30
}
RANGES = {"password_min_length": (6, 64), "lockout_attempts": (3, 20), "lockout_minutes": (1, 1440), "idle_timeout_minutes": (5, 1440)}


def get_policy(tenant_id) -> dict:
    """Call inside tenant_tx (or with an owner connection context)."""
    stored = Tenant.objects.filter(id=tenant_id).values_list("settings", flat=True).first() or {}
    p = dict(DEFAULTS)
    for k, v in (stored.get("security") or {}).items():
        if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
            p[k] = v
    return p
