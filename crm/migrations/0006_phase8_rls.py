"""RLS, same-tenant composite foreign keys and grants for the Phase 6-8 tables."""
from django.db import migrations

TABLES = ["reports", "dashboards", "api_keys", "webhooks", "webhook_deliveries"]

FORWARD = """
alter table reports add constraint rep_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table api_keys add constraint key_user_same_tenant foreign key (tenant_id, user_id) references users (tenant_id, id);
alter table webhook_deliveries add constraint whd_hook_same_tenant foreign key (tenant_id, webhook_id) references webhooks (tenant_id, id);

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

grant select, insert, update, delete on %(grants)s to tig_app;
grant usage, select on all sequences in schema public to tig_app;
""" % {"tables": ", ".join(f"'{t}'" for t in TABLES), "grants": ", ".join(TABLES)}


class Migration(migrations.Migration):
    dependencies = [("crm", "0005_phase8_tables")]
    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
