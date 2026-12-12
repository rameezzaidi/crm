"""RLS, same-tenant composite foreign keys and grants for the Phase 5 (automation) tables."""
from django.db import migrations

TABLES = ["automation_rules", "approval_processes", "approval_requests", "automation_log"]

FORWARD = """
alter table automation_rules add constraint ar_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table approval_processes add constraint ap_obj_same_tenant foreign key (tenant_id, object_def_id) references object_defs (tenant_id, id);
alter table approval_processes add constraint ap_user_same_tenant foreign key (tenant_id, approver_id) references users (tenant_id, id);
alter table approval_requests add constraint areq_proc_same_tenant foreign key (tenant_id, process_id) references approval_processes (tenant_id, id);
alter table approval_requests add constraint areq_rec_same_tenant foreign key (tenant_id, record_id) references records (tenant_id, id);
alter table approval_requests add constraint areq_by_same_tenant foreign key (tenant_id, requested_by_id) references users (tenant_id, id);
alter table approval_requests add constraint areq_appr_same_tenant foreign key (tenant_id, approver_id) references users (tenant_id, id);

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
    dependencies = [("crm", "0003_automation")]
    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
