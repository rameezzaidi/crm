"""Diagnose why a sign-in fails.  Shows tenants (Company IDs) and users with their lock/status,
and can test one email + password without opening the browser.

    python manage.py checklogin                       # list Company IDs and their users
    python manage.py checklogin --tenant tig --email sales1@tiggroup.example --password "xxxx-xxxx"
    python manage.py checklogin --tenant tig --unlock # clear every lock / failed-attempt counter
"""
from django.core.management.base import BaseCommand

from accounts.passwords import verify_password
from core.models import Tenant, User


class Command(BaseCommand):
    help = "Show Company IDs / users and test a sign-in"

    def add_arguments(self, p):
        p.add_argument("--tenant")
        p.add_argument("--email")
        p.add_argument("--password")
        p.add_argument("--unlock", action="store_true")

    def handle(self, *a, **o):
        from django.utils import timezone
        tenants = list(Tenant.objects.using("owner").order_by("slug"))
        self.stdout.write("Company IDs in this database: " + (", ".join(t.slug for t in tenants) or "NONE - run createtenant/seedtig first"))
        for t in tenants:
            if o["tenant"] and t.slug != o["tenant"].strip().lower():
                continue
            self.stdout.write(f"\n== Company ID: {t.slug}  ({t.name}, {t.status})")
            if t.status != "active":
                self.stdout.write("   ! tenant is not active")
            users = User.objects.using("owner").filter(tenant_id=t.id).order_by("email")
            if o["unlock"]:
                n = users.update(failed_attempts=0, locked_until=None)
                self.stdout.write(f"   unlocked {n} users")
            for u in users:
                locked = bool(u.locked_until and u.locked_until > timezone.now())
                flags = []
                if not u.password_hash: flags.append("NO PASSWORD")
                if u.status != "active": flags.append("status=" + u.status)
                if locked: flags.append("LOCKED until " + u.locked_until.strftime("%H:%M UTC"))
                if u.mfa_enabled: flags.append("2FA on")
                self.stdout.write(f"   {u.email:40} {'; '.join(flags) or 'ok'}")
            if o["email"] and o["password"]:
                u = users.filter(email__iexact=o["email"].strip()).first()
                if not u:
                    self.stdout.write(self.style.ERROR(f"\n   TEST: no user {o['email']} in {t.slug}"))
                elif not u.password_hash or not verify_password(u.password_hash, o["password"]):
                    self.stdout.write(self.style.ERROR("\n   TEST: user exists but PASSWORD DOES NOT MATCH (run seedteams --reset-passwords)"))
                else:
                    self.stdout.write(self.style.SUCCESS("\n   TEST: email + password are correct"))
