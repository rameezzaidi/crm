from django.core.management.base import BaseCommand

from core.models import Tenant
from crm.seed import seed_standard_objects


class Command(BaseCommand):
    help = "Create the standard objects (Account, Contact) for every existing tenant. Safe to re-run."

    def handle(self, *a, **o):
        for t in Tenant.objects.using("owner").all():
            seed_standard_objects(t.id, using="owner")
            self.stdout.write(f"Standard objects ready for tenant {t.slug}")
