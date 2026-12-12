"""Phase 10: indexes for the queries the app really runs (JSON field filters/search and per-object listings)."""
from django.db import migrations

SQL = """
create index if not exists records_data_gin on records using gin (data jsonb_path_ops);
create index if not exists records_live_obj_time on records (tenant_id, object_def_id, created_at desc) where deleted_at is null;
create index if not exists records_name_lower on records (tenant_id, object_def_id, lower(name)) where deleted_at is null;
create index if not exists webhook_deliv_pending on webhook_deliveries (tenant_id, next_attempt_at) where status = 'pending';
"""
REVERSE = """
drop index if exists records_data_gin; drop index if exists records_live_obj_time; drop index if exists records_name_lower; drop index if exists webhook_deliv_pending;
"""


class Migration(migrations.Migration):
    dependencies = [("crm", "0006_phase8_rls")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
