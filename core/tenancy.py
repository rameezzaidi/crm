"""Tenant context. PostgreSQL row-level security reads the tenant from the transaction-local setting
`app.tenant_id`, so every query inside `tenant_tx()` can only see / change that tenant's rows.
`tenant_tx()` is the ONLY way application code should touch tenant data."""
import re
from contextlib import contextmanager

from django.db import connections, transaction

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_SLUG = re.compile(r"^[a-zA-Z0-9-]{2,41}$")


@contextmanager
def tenant_tx(tenant_id, using: str = "default"):
    tid = str(tenant_id)
    if not _UUID.match(tid):
        raise ValueError("Invalid tenant id")
    with transaction.atomic(using=using):
        with connections[using].cursor() as cur:
            cur.execute("select set_config('app.tenant_id', %s, true)", [tid])
        yield


def resolve_tenant(slug: str, using: str = "default"):
    """Look a tenant up by slug (login screen). Works before any tenant context exists.
    Returns dict(id, slug, name, brand_primary, brand_logo_url) or None."""
    if not _SLUG.match(slug or ""):
        return None
    with connections[using].cursor() as cur:
        cur.execute("select id, slug, name, brand_primary, brand_logo_url from resolve_tenant(%s)", [slug])
        row = cur.fetchone()
    if not row:
        return None
    return {"id": str(row[0]), "slug": row[1], "name": row[2], "brand_primary": row[3], "brand_logo_url": row[4]}
