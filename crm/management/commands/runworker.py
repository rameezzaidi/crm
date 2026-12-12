import time

from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Background worker for Windows/simple installs: sends mail, delivers webhooks and reads IMAP every N seconds. Ctrl+C stops it."

    def add_arguments(self, parser):
        parser.add_argument("--every", type=int, default=30)

    def handle(self, *a, every=30, **o):
        self.stdout.write(f"TIG CRM worker running (every {every}s). Press Ctrl+C to stop.")
        while True:
            for cmd in ("sendoutbox", "deliverwebhooks", "fetchmail"):
                try:
                    call_command(cmd, verbosity=0)
                except Exception as e:  # noqa: BLE001
                    self.stderr.write(f"{cmd}: {e}")
            time.sleep(every)
