from django.conf import settings
from django.core.management.base import BaseCommand

from core.models import Tenant
from crm import activities


class Command(BaseCommand):
    help = "Send queued emails (login/reset mails, flow emails, mails written in the CRM) through SMTP (EMAIL_HOST in .env)."

    def handle(self, *a, **o):
        if not settings.EMAIL_HOST:
            self.stdout.write("EMAIL_HOST is empty in .env - mails stay queued. Nothing sent.")
            return
        for t in Tenant.objects.using("owner").all():
            sent, failed = activities.send_queued(t.id)
            self.stdout.write(f"{t.slug}: {sent} sent, {failed} failed")
