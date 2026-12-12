"""RLS, same-tenant composite foreign keys and grants for the Phase 2 tables."""
from django.db import migrations

TABLES = ["object_defs", "field_defs", "object_permissions", "field_permissions", "records", "record_shares", "sharing_rules"]

FORWARD = """
alter table field_defs add constraint fd_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table field_defs add constraint fd_lookup_same_tenant foreign key (tenant_id, lookup_object_id) references object_defs (tenant_id, id);
alter table object_permissions add constraint op_profile_same_tenant foreign key (tenant_id, profile_id) references profiles (tenant_id, id);
alter table object_permissions add constraint op_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table field_permissions add constraint fp_profile_same_tenant foreign key (tenant_id, profile_id) references profiles (tenant_id, id);
alter table field_permissions add constraint fp_field_same_tenant foreign key (tenant_id, field_id) references field_defs (tenant_id, id);
alter table records add constraint rec_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table records add constraint rec_owner_same_tenant foreign key (tenant_id, owner_id) references users (tenant_id, id);
alter table record_shares add constraint rs_rec_same_tenant foreign key (tenant_id, record_id) references records (tenant_id, id);
alter table record_shares add constraint rs_user_same_tenant foreign key (tenant_id, user_id) references users (tenant_id, id);
alter table record_shares add constraint rs_role_same_tenant foreign key (tenant_id, role_id) references roles (tenant_id, id);
alter table sharing_rules add constraint sr_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table sharing_rules add constraint sr_role_same_tenant foreign key (tenant_id, share_with_role_id) references roles (tenant_id, id);
create index records_data_gin on records using gin (data jsonb_path_ops);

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
    dependencies = [("crm", "0001_initial"), ("core", "0002_rls")]
    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
