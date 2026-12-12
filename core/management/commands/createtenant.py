from django.core.management.base import BaseCommand, CommandError

from accounts.passwords import strong_password
from core.provisioning import create_tenant


class Command(BaseCommand):
    help = "Create a tenant and its first administrator. If --password is omitted a strong one is generated and printed once."

    def add_arguments(self, p):
        p.add_argument("--slug", required=True)
        p.add_argument("--name", required=True)
        p.add_argument("--email", required=True)
        p.add_argument("--password")

    def handle(self, *a, **o):
        pw = o["password"] or strong_password()
        try:
            t, admin = create_tenant(slug=o["slug"], name=o["name"], admin_email=o["email"], admin_password=pw)
        except ValueError as e:
            raise CommandError(str(e))
        self.stdout.write(f'Tenant "{t.name}" created (slug: {t.slug}). Admin: {admin.email}')
        if not o["password"]:
            self.stdout.write(f"Password (shown once): {pw}")
        self.stdout.write("Two-step sign-in is optional (turn it on under Security; admins can require it per profile).")
