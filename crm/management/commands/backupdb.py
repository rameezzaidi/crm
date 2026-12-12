import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Full database backup with pg_dump (custom format), verified with pg_restore --list. Keeps the newest N files."

    def add_arguments(self, p):
        p.add_argument("--keep", type=int, default=14, help="how many backups to keep (default 14)")
        p.add_argument("--dir", default=None, help="folder for backups (default: BACKUP_DIR or ./backups)")

    def handle(self, *a, keep=14, dir=None, **o):
        db = settings.DATABASES["owner"]
        pg_dump = os.getenv("PG_DUMP") or shutil.which("pg_dump")
        pg_restore = os.getenv("PG_RESTORE") or shutil.which("pg_restore")
        if not pg_dump or not pg_restore:
            raise CommandError("pg_dump / pg_restore not found. Add PostgreSQL's bin folder to PATH, or set PG_DUMP and PG_RESTORE in .env.")
        out = Path(dir or settings.BACKUP_DIR)
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"tigcrm-{datetime.now():%Y%m%d-%H%M%S}.dump"
        env = {**os.environ, "PGPASSWORD": db.get("PASSWORD") or ""}  # password via environment, never on the command line
        cmd = [pg_dump, "-Fc", "-h", db.get("HOST") or "localhost", "-p", str(db.get("PORT") or 5432), "-U", db["USER"], "-f", str(target), db["NAME"]]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if r.returncode:
            target.unlink(missing_ok=True)
            raise CommandError("Backup failed: " + r.stderr.strip()[:500])
        v = subprocess.run([pg_restore, "--list", str(target)], capture_output=True, text=True)
        if v.returncode or not v.stdout.strip():
            raise CommandError("Backup file could not be verified: " + v.stderr.strip()[:300])
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        old = sorted(out.glob("tigcrm-*.dump"), reverse=True)[keep:]
        for f in old:
            f.unlink()
        self.stdout.write(self.style.SUCCESS(f"Backup saved: {target} ({target.stat().st_size // 1024} KB, verified). Removed {len(old)} old backup(s)."))
