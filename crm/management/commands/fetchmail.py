import imaplib

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.models import Tenant
from core.tenancy import tenant_tx
from crm import activities


class Command(BaseCommand):
    help = "Read unseen mail from the IMAP inbox (IMAP_* in .env) and attach it to contacts / leads / cases."

    def handle(self, *a, **o):
        if not (settings.IMAP_HOST and settings.IMAP_USER and settings.IMAP_PASSWORD and settings.IMAP_TENANT_SLUG):
            self.stdout.write("IMAP_HOST / IMAP_USER / IMAP_PASSWORD / IMAP_TENANT_SLUG are not all set in .env - nothing to do.")
            return
        t = Tenant.objects.using("owner").filter(slug=settings.IMAP_TENANT_SLUG).first()
        if not t:
            raise CommandError("IMAP_TENANT_SLUG does not match a company.")
        n = 0
        box = imaplib.IMAP4_SSL(settings.IMAP_HOST)
        try:
            box.login(settings.IMAP_USER, settings.IMAP_PASSWORD)
            box.select("INBOX")
            _, ids = box.search(None, "UNSEEN")
            for i in ids[0].split()[:200]:
                _, parts = box.fetch(i, "(RFC822)")
                raw = parts[0][1]
                try:
                    with tenant_tx(t.id):
                        activities.ingest(t.id, **activities.parse_raw(raw))
                    n += 1
                except Exception as e:  # noqa: BLE001 - one bad message must not stop the rest
                    self.stderr.write(f"skipped a message: {e}")
        finally:
            try:
                box.logout()
            except Exception:  # noqa: BLE001
                pass
        self.stdout.write(f"{n} message(s) stored.")
