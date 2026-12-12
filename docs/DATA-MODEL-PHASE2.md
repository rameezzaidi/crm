# Phase 2 data model
Objects and fields are data, not tables. Record values live in `records.data` (JSONB, GIN-indexed).

| Table | Purpose |
|---|---|
| object_defs | Object (api_name, labels, org-wide sharing, name field, list columns, page layout) |
| field_defs | Field (type, required, unique, picklist values, lookup target) |
| object_permissions | Profile → object: read/create/edit/delete/view all/modify all |
| field_permissions | Profile → field: visible / editable (default: both) |
| records | One row per record: object, owner, name, data JSONB, soft delete |
| record_shares | Manual share of one record to a user or a role (read / edit) |
| sharing_rules | "When field = value, share with role X" |

All tables: `tenant_id`, forced RLS, composite same-tenant foreign keys.

## Access algorithm (`crm/access.py`)
1. System Administrators (manage_setup) can do everything.
2. Otherwise the profile needs the object permission (read / edit …).
3. Org-wide default public_read / public_rw opens read / edit to everyone with the permission.
4. Private: owner, owner's managers (role hierarchy), manual shares, sharing rules.
5. Field-level security hides or locks individual fields per profile.
