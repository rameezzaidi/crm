"""python manage.py tigmigrate  — creates/updates the restricted `tig_app` role, then applies migrations as the owner."""
import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections


def ensure_app_role(password: str):
    app_user = settings.DATABASES["default"]["USER"]
    if app_user != "tig_app":
        raise CommandError(f"DATABASE_URL must use the role 'tig_app' (found '{app_user}').")
    with connections["owner"].cursor() as cur:
        cur.execute("select exists(select 1 from pg_roles where rolname = 'tig_app')")
        verb = "alter" if cur.fetchone()[0] else "create"
        cur.execute("select format('%%s role tig_app login nosuperuser nobypassrls password %%L', %s::text, %s::text)",
                    [verb, password])
        # format() is invoked server-side so the password is quoted by PostgreSQL itself
        cur.execute(cur.fetchone()[0])


class Command(BaseCommand):
    help = "Create the restricted app role and apply migrations as the database owner."

    def handle(self, *args, **opts):
        password = settings.DATABASES["default"]["PASSWORD"] or os.getenv("APP_DB_PASSWORD", "")
        if not password:
            raise CommandError("Set the password in DATABASE_URL (or APP_DB_PASSWORD).")
        ensure_app_role(password)
        call_command("migrate", database="owner", verbosity=1)
        self.stdout.write(self.style.SUCCESS("Database is up to date."))
        # runserver's "unapplied migrations?" check reads this table with the app connection.
        with connections["owner"].cursor() as cur:
            cur.execute("grant select on django_migrations to tig_app")
        call_command("seedobjects", verbosity=0)  # standard objects for tenants that already exist
