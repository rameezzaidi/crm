"""Company settings: appearance + optional security policy (Setup → Settings)."""
import re

from core.audit import audit
from core.errors import ApiError
from core.models import Tenant
from core.policy import DEFAULTS, RANGES, get_policy
from core.tenancy import tenant_tx

from .sessions import AuthContext

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def get_settings(ctx: AuthContext) -> dict:
    with tenant_tx(ctx.tenant_id):
        t = Tenant.objects.get(id=ctx.tenant_id)
        return {"appearance": {"name": t.name, "brand_primary": t.brand_primary},
                "security": get_policy(ctx.tenant_id), "defaults": DEFAULTS}


def update_settings(ctx: AuthContext, *, name=None, brand_primary=None, security=None, ip=None) -> dict:
    if not ctx.can("manage_setup"):
        raise ApiError(403, "forbidden", "Only administrators can change settings.")
    errors, changed = {}, []
    with tenant_tx(ctx.tenant_id):
        t = Tenant.objects.get(id=ctx.tenant_id)
        if name is not None:
            t.name = name.strip()[:255] or t.name
            changed.append("name")
        if brand_primary is not None:
            if not _HEX.match(brand_primary):
                errors["brand_primary"] = "Use a colour like #1d4ed8."
            else:
                t.brand_primary = brand_primary.lower()
                changed.append("brand_primary")
        if security:
            pol = get_policy(ctx.tenant_id)
            for k, v in security.items():
                if k not in DEFAULTS:
                    errors[k] = "Unknown option."
                    continue
                if type(v) is not type(DEFAULTS[k]):
                    errors[k] = "Invalid value."
                    continue
                if k in RANGES and not (RANGES[k][0] <= v <= RANGES[k][1]):
                    errors[k] = f"Choose a value between {RANGES[k][0]} and {RANGES[k][1]}."
                    continue
                if k == "max_remember_days" and v not in (1, 7, 30):
                    errors[k] = "Choose 1, 7 or 30 days."
                    continue
                pol[k] = v
                changed.append(k)
            stored = dict(t.settings or {})
            stored["security"] = pol
            t.settings = stored
        if errors:
            raise ApiError(422, "validation", "Please check the highlighted options.", fields=errors)
        t.save()
        audit(ctx.tenant_id, "settings.update", actor=ctx.user_id, object_type="tenant", record_id=ctx.tenant_id, detail={"changed": changed}, ip=ip)
    return get_settings(ctx)
