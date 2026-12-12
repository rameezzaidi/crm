"""python manage.py seedteams  — creates the sales structure: roles, profiles, users and monthly targets.

    python manage.py seedteams                         # example people (chairman@tiggroup.example ...) and sample targets
    python manage.py seedteams --file team_members.csv # your real people: name,email,role
    python manage.py seedteams --demo                  # add sample CRM records so the dashboards show numbers
    python manage.py seedteams --remove-demo           # delete exactly the sample records again
Safe to re-run. Passwords are random, shown ONCE (and optionally written to --out), and never default values."""
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.models import Tenant
from crm import demodata, teams


class Command(BaseCommand):
    help = "Create the Chairman / Director / Managers / Sales / BD / Marketing roles, users and monthly targets."

    def add_arguments(self, p):
        p.add_argument("--tenant", default=os.getenv("SEED_TENANT_SLUG", "tig"), help="Company ID (default tig)")
        p.add_argument("--file", help="CSV with the columns name,email,role")
        p.add_argument("--no-targets", action="store_true", help="Do not create sample targets")
        p.add_argument("--months", type=int, default=12, help="How many months of sample targets (default 12)")
        p.add_argument("--out", help="Also write the new passwords to this CSV file (keep it private, delete it after use)")
        p.add_argument("--reset-passwords", action="store_true", help="Give EVERYONE in the list a new random password (also unlocks them). Use when a password was lost or a login is locked")
        p.add_argument("--demo", action="store_true", help="Create sample leads, deals, quotes, shipments and meetings (all named '... [demo]')")
        p.add_argument("--full-demo", action="store_true", help="EVERYTHING: companies, contacts, products, deals, quotes, cases, knowledge base, campaigns, shipments, customs, licences, e-mails + ready-made reports and dashboards")
        p.add_argument("--remove-demo", action="store_true", help="Delete the sample records created by --demo")

    def handle(self, *a, **o):
        t = Tenant.objects.using("owner").filter(slug=o["tenant"].lower()).first()
        if not t:
            raise CommandError(f'No company with Company ID "{o["tenant"]}".')
        if o["remove_demo"]:
            self.stdout.write(f"Removed {demodata.remove_all_demo(t.id)} sample rows (records, reports, dashboards).")
            return
        members = None
        if o["file"]:
            try:
                members = teams.parse_members(Path(o["file"]).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise CommandError(str(e))
        people = teams.setup_teams(t.id, members, targets=not o["no_targets"], months=max(1, min(o["months"], 36)), back=3 if (o["demo"] or o["full_demo"]) else 0, reset=o["reset_passwords"])
        self.stdout.write(self.style.SUCCESS(f"Teams ready for {t.name}."))
        new = [p for p in people if p["new"]]
        w = max(len(p["email"]) for p in people)
        self.stdout.write(f'\nSign in at /login with Company ID "{t.slug}".\n')
        for p in people:
            self.stdout.write(f'  {p["role"]:<20} {p["email"]:<{w}}  ' + (f'password: {p["password"]}' if p["new"] else "(already existed, password unchanged - use --reset-passwords if you lost it)"))
        if new:
            self.stdout.write(self.style.WARNING("\nThese passwords are shown ONCE. Give each person theirs, and ask them to change it under Security."))
        if o["out"] and new:
            path = Path(o["out"])
            path.write_text("name,email,role,password\n" + "\n".join(f'"{p["name"]}",{p["email"]},{p["role"]},{p["password"]}' for p in new) + "\n", encoding="utf-8")
            self.stdout.write(self.style.WARNING(f"Passwords also written to {path}. Delete that file once you have shared them."))
        if o["full_demo"]:
            c = demodata.seed_full(t.id)
            self.stdout.write(self.style.SUCCESS("Full demo data created: " + ", ".join(f"{n} {k}" for k, n in sorted(c.items())) + ".  Remove with --remove-demo."))
        elif o["demo"]:
            c = teams.seed_demo(t.id)
            self.stdout.write(self.style.SUCCESS("Sample records created: " + ", ".join(f"{n} {k}" for k, n in sorted(c.items())) + ".  Remove them with --remove-demo."))
