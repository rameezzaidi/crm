"""RLS, same-tenant composite foreign key and grants for the targets table."""
from django.db import migrations

FORWARD = """
alter table targets add constraint targets_user_same_tenant foreign key (tenant_id, user_id) references users (tenant_id, id);
alter table targets enable row level security;
alter table targets force row level security;
create policy tenant_isolation on targets using (tenant_id = app_tenant_id()) with check (tenant_id = app_tenant_id());
grant select, insert, update, delete on targets to tig_app;
"""


class Migration(migrations.Migration):
    dependencies = [("crm", "0008_phase11_targets")]
    operations = [migrations.RunSQL(FORWARD, migrations.RunSQL.noop)]
