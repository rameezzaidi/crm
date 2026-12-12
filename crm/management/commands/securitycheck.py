from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connections


class Command(BaseCommand):
    help = "Checks this installation's security settings and database protections. Exit code 1 if anything FAILS."

    def handle(self, *a, **o):
        res = []

        def chk(level, name, detail=""):
            res.append((level, name, detail))
        chk("PASS" if not settings.DEBUG else "WARN", "DEBUG is off", "Set APP_ENV=production on a live server." if settings.DEBUG else "")
        weak = len(settings.SECRET_KEY) < 40 or "change" in settings.SECRET_KEY.lower() or "insecure" in settings.SECRET_KEY.lower()
        chk("FAIL" if weak and not settings.DEBUG else ("WARN" if weak else "PASS"), "SECRET_KEY is long and random")
        chk("FAIL" if "*" in settings.ALLOWED_HOSTS else "PASS", "ALLOWED_HOSTS has no wildcard")
        chk("PASS" if settings.CSRF_COOKIE_SECURE else "WARN", "Cookies are HTTPS-only", "Fine for localhost; required on a live server (APP_ENV=production)." if not settings.CSRF_COOKIE_SECURE else "")
        chk("PASS" if not settings.WEBHOOK_ALLOW_PRIVATE else "FAIL", "Webhooks cannot reach private networks")
        with connections["default"].cursor() as cur:
            cur.execute("select rolsuper, rolbypassrls from pg_roles where rolname = current_user")
            sup, byp = cur.fetchone()
            chk("FAIL" if sup or byp else "PASS", "The app's database role is not superuser and cannot bypass row-level security")
            cur.execute("""select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
                           join pg_attribute a on a.attrelid = c.oid and a.attname = 'tenant_id' and not a.attisdropped
                           where c.relkind = 'r' and n.nspname = 'public' and not c.relforcerowsecurity and c.relname <> 'tenants'""")
            bad = [r[0] for r in cur.fetchall()]
            chk("FAIL" if bad else "PASS", "Every table holding company data has FORCED row-level security", ", ".join(bad))
        with connections["owner"].cursor() as cur:
            cur.execute("select count(*) from users where status = 'active' and mfa_enabled")
            chk("PASS", "Two-step sign-in users", f"{cur.fetchone()[0]} user(s) have it on (optional by design)")
        import os
        env = os.path.join(settings.BASE_DIR, ".env")
        if os.path.exists(env) and os.name == "posix" and os.stat(env).st_mode & 0o044:
            chk("WARN", ".env file is readable by other users", "chmod 600 .env")
        else:
            chk("PASS", ".env permissions")
        mark = {"PASS": self.style.SUCCESS, "WARN": self.style.WARNING, "FAIL": self.style.ERROR}
        for lvl, name, detail in res:
            self.stdout.write(mark[lvl](f"[{lvl}] ") + name + (f" - {detail}" if detail else ""))
        if any(r[0] == "FAIL" for r in res):
            raise SystemExit(1)
