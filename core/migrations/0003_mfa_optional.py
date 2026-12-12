"""Two-step sign-in becomes optional: existing System Administrator profiles stop forcing it (admins can re-enable per profile)."""
from django.db import migrations

SQL = """
alter table profiles no force row level security;
update profiles set require_mfa = false where is_system and require_mfa;
alter table profiles force row level security;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0002_rls")]
    operations = [migrations.RunSQL(SQL, migrations.RunSQL.noop)]
