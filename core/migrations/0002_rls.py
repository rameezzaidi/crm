"""Row-level security, composite tenant foreign keys, append-only audit log and privileges for the app role `tig_app`
(created by `python manage.py tigmigrate` before migrations run)."""
from django.db import migrations

TENANT_TABLES = ["profiles", "roles", "users", "sessions", "password_reset_tokens", "login_history", "audit_log", "outbox_emails"]

FORWARD = """
create function app_tenant_id() returns uuid language sql stable
  as $$ select nullif(current_setting('app.tenant_id', true), '')::uuid $$;

-- A tenant can only see its own row. The owner is NOT forced on `tenants`, so resolve_tenant() (security definer,
-- owned by the migration role) can look a tenant up by slug at login, before any tenant context exists.
alter table tenants enable row level security;
create policy tenant_self on tenants using (id = app_tenant_id()) with check (id = app_tenant_id());

create function resolve_tenant(p_slug text)
  returns table (id uuid, slug varchar, name varchar, brand_primary varchar, brand_logo_url varchar)
  language sql stable security definer set search_path = public
  as $$ select t.id, t.slug, t.name, t.brand_primary, t.brand_logo_url
        from tenants t where t.slug = lower(p_slug) and t.status = 'active' $$;
revoke all on function resolve_tenant(text) from public;
grant execute on function resolve_tenant(text) to tig_app;

-- A row can never point at another tenant's row (plain FKs ignore row-level security, so use composite ones).
alter table users add constraint users_profile_same_tenant foreign key (tenant_id, profile_id) references profiles (tenant_id, id);
alter table users add constraint users_role_same_tenant foreign key (tenant_id, role_id) references roles (tenant_id, id);
alter table roles add constraint roles_parent_same_tenant foreign key (tenant_id, parent_id) references roles (tenant_id, id);
alter table sessions add constraint sessions_user_same_tenant foreign key (tenant_id, user_id) references users (tenant_id, id);
alter table password_reset_tokens add constraint prt_user_same_tenant foreign key (tenant_id, user_id) references users (tenant_id, id);

-- Append-only audit log (blocks the table owner too).
create function audit_log_immutable() returns trigger language plpgsql as $$
begin raise exception 'audit_log is append-only'; end $$;
create trigger audit_log_no_change before update or delete on audit_log for each row execute function audit_log_immutable();
create trigger audit_log_no_truncate before truncate on audit_log for each statement execute function audit_log_immutable();

do $$
declare t text;
begin
  foreach t in array array[%(tables)s]
  loop
    execute format('alter table %%I enable row level security', t);
    execute format('alter table %%I force row level security', t);
    execute format('create policy tenant_isolation on %%I using (tenant_id = app_tenant_id()) with check (tenant_id = app_tenant_id())', t);
  end loop;
end $$;

grant usage on schema public to tig_app;
grant select, update on tenants to tig_app;
grant select, insert, update, delete on profiles, roles to tig_app;
grant select, insert, update on users to tig_app;                      -- users are deactivated, never deleted
grant select, insert, update, delete on sessions, password_reset_tokens to tig_app;
grant select, insert on login_history, audit_log to tig_app;
grant select, insert, update on outbox_emails to tig_app;
grant usage, select on all sequences in schema public to tig_app;
""" % {"tables": ", ".join(f"'{t}'" for t in TENANT_TABLES)}

REVERSE = """
drop function if exists resolve_tenant(text);
alter table tenants disable row level security;
drop policy if exists tenant_self on tenants;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
