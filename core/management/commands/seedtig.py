import os

from django.core.management.base import BaseCommand, CommandError

from accounts.passwords import strong_password
from core.models import Tenant
from core.provisioning import create_tenant


class Command(BaseCommand):
    help = "Create the first tenant (TIG Group) from SEED_* variables. Safe to re-run. There are NO default credentials."

    def handle(self, *a, **o):
        slug = os.getenv("SEED_TENANT_SLUG", "tig")
        email = os.getenv("SEED_ADMIN_EMAIL")
        if not email:
            raise CommandError("Set SEED_ADMIN_EMAIL (see .env.example).")
        if Tenant.objects.using("owner").filter(slug=slug).exists():
            self.stdout.write(f'Tenant "{slug}" already exists. Nothing to do.')
            return
        pw = os.getenv("SEED_ADMIN_PASSWORD") or strong_password()
        try:
            t, admin = create_tenant(slug=slug, name=os.getenv("SEED_TENANT_NAME", "TIG Group"), admin_email=email,
                                     admin_name="TIG Administrator", admin_password=pw, brand_primary="#b8860b",
                                     time_zone="Asia/Karachi")
        except ValueError as e:
            raise CommandError(str(e))
        self.stdout.write(f'Created tenant {t.name}. Sign in at /login with Company ID "{slug}" and {admin.email}.')
        if not os.getenv("SEED_ADMIN_PASSWORD"):
            self.stdout.write(f"Generated password (shown once): {pw}")
