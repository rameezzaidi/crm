# Architecture
- Django 5.2, own auth/session layer (Django admin/auth/sessions are not used).
- Two database connections: `default` = role `tig_app` (no superuser, no BYPASSRLS) used by the running app;
  `owner` = migrations and tenant provisioning only.
- Every tenant table has `tenant_id`, RLS ENABLE + FORCE, policy `tenant_id = app_tenant_id()`.
  `tenant_tx(tenant_id)` opens a transaction and sets `app.tenant_id` with `set_config(..., true)` (transaction-local).
  With no tenant set, queries return zero rows.
- Composite foreign keys `(tenant_id, x_id)` make cross-tenant references impossible even for the owner role.
- `tenants` is readable only through `resolve_tenant(slug)` (SECURITY DEFINER) at login time.
- Audit log: append-only (triggers block UPDATE / DELETE / TRUNCATE).
- Layers: views (HTTP) → service modules (business rules) → models. Services take an `AuthContext`.
