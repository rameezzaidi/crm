from django.core.management.base import BaseCommand

from core.models import Tenant
from crm import integrations


class Command(BaseCommand):
    help = "Deliver pending webhook calls (with retries)."

    def handle(self, *a, **o):
        for t in Tenant.objects.using("owner").all():
            r = integrations.deliver_pending(t.id)
            if r["sent"] or r["failed"]:
                self.stdout.write(f"{t.slug}: {r['sent']} delivered, {r['failed']} failed")
