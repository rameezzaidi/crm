"""Phase 11 - the company's sales structure: roles, profiles, users and monthly targets, created in one go.

Everything here runs on the OWNER database connection (like tenant provisioning) and is safe to re-run:
existing roles, profiles and users are reused, existing passwords are never touched, and existing targets are kept.
There are NO default passwords: every new user gets a random one that is shown once."""
import csv
import io
import random
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone

from accounts.passwords import hash_password, password_problems, strong_password
from core.audit import audit
from core.models import Profile, Role, Session, Tenant, User
from core.tenancy import tenant_tx

from .models import ObjectDef, ObjectPermission, Record, Target
from .performance import METRICS, _add_months, _first

# role -> (parent role, profile)
STRUCTURE = {
    "Chairman": (None, "Executive"),
    "Director": ("Chairman", "Executive"),
    "Sales Manager": ("Director", "Manager"),
    "Marketing Manager": ("Director", "Manager"),
    "BD Manager": ("Director", "Manager"),
    "Sales Executive": ("Sales Manager", "Sales Team"),
    "BD Executive": ("BD Manager", "Business Development Team"),
    "Marketing Executive": ("Marketing Manager", "Marketing Team"),
}
PROFILES = {
    "Executive": dict(description="Chairman and directors: company-wide performance dashboard and targets for everybody below them.",
                      system_permissions={"view_executive": True}, perms=dict(can_read=True, can_create=True, can_edit=True, view_all=True)),
    "Manager": dict(description="Sales, marketing and business-development managers: team dashboard and team targets.",
                    system_permissions={}, perms=dict(can_read=True, can_create=True, can_edit=True, can_delete=True, view_all=True)),
    "Sales Team": dict(description="Sales executives: own target dashboard.", system_permissions={}, perms=dict(can_read=True, can_create=True, can_edit=True)),
    "Business Development Team": dict(description="Business development executives: own target dashboard.", system_permissions={},
                                      perms=dict(can_read=True, can_create=True, can_edit=True)),
    "Marketing Team": dict(description="Marketing executives: own target dashboard.", system_permissions={}, perms=dict(can_read=True, can_create=True, can_edit=True)),
}
# Example people. Replace with real names/emails in a CSV (name,email,role) and run the command with --file.
SAMPLE = [
    ("Chairman", "chairman@tiggroup.example", "Chairman"),
    ("Director", "director@tiggroup.example", "Director"),
    ("Sales Manager", "sales.manager@tiggroup.example", "Sales Manager"),
    ("Marketing Manager", "marketing.manager@tiggroup.example", "Marketing Manager"),
    ("BD Manager", "bd.manager@tiggroup.example", "BD Manager"),
    ("Sales Executive 1", "sales1@tiggroup.example", "Sales Executive"),
    ("Sales Executive 2", "sales2@tiggroup.example", "Sales Executive"),
    ("BD Executive 1", "bd1@tiggroup.example", "BD Executive"),
    ("BD Executive 2", "bd2@tiggroup.example", "BD Executive"),
    ("Marketing Executive 1", "marketing1@tiggroup.example", "Marketing Executive"),
]
# monthly targets for the people at the bottom of each team; managers and directors are measured on the total of their team
LEAF_TARGETS = {
    "Sales Executive": {"revenue_won": 150000, "deals_won": 4, "quotes_sent": 12, "meetings": 20, "shipments_booked": 6, "gross_margin": 25000},
    "BD Executive": {"new_leads": 40, "qualified_leads": 15, "meetings": 25, "pipeline_created": 200000},
    "Marketing Executive": {"new_leads": 120, "campaigns_run": 2},
}
DEMO_TAG = " [demo]"


_CLEAR = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no l I O 0 1 o: easy to read out and type


def friendly_password() -> str:
    """Random, strong (passes the sign-in policy) and easy to type: Tk7-mQpa-9xRe-Hs4w."""
    while True:
        parts = ["".join(secrets.choice(_CLEAR) for _ in range(4)) for _ in range(4)]
        pw = "-".join(parts)
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def parse_members(text: str) -> list[tuple[str, str, str]]:
    """CSV with a header row: name,email,role. Role must be one of the structure's role names."""
    by_lower = {r.lower(): r for r in STRUCTURE}
    out, seen = [], set()
    for i, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("﻿"))), start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name, email, role = row.get("name", ""), row.get("email", "").lower(), by_lower.get(row.get("role", "").lower())
        if not (name and "@" in email):
            raise ValueError(f"Line {i}: every row needs a name and an email.")
        if not role:
            raise ValueError(f"Line {i}: role must be one of: " + ", ".join(STRUCTURE))
        if email in seen:
            raise ValueError(f"Line {i}: {email} appears twice.")
        seen.add(email)
        out.append((name, email, role))
    if not out:
        raise ValueError("The file has no people in it.")
    return out


def _ensure_structure(tenant_id, using):
    roles, profiles = {}, {}
    for name, spec in PROFILES.items():
        p, _ = Profile.objects.using(using).get_or_create(
            tenant_id=tenant_id, name=name, defaults=dict(description=spec["description"], system_permissions=spec["system_permissions"]))
        if name == "Executive" and not p.system_permissions.get("view_executive"):
            p.system_permissions = {**p.system_permissions, "view_executive": True}
            p.save(using=using)
        profiles[name] = p
        for o in ObjectDef.objects.using(using).all():
            ObjectPermission.objects.using(using).get_or_create(tenant_id=tenant_id, profile=p, object_def=o, defaults=spec["perms"])
    for name, (parent, _) in STRUCTURE.items():  # parents are listed before their children
        roles[name], _ = Role.objects.using(using).get_or_create(tenant_id=tenant_id, name=name, defaults=dict(parent_id=roles[parent].id if parent else None))
    return roles, profiles


def setup_teams(tenant_id, members=None, *, targets=True, months=12, back=0, reset=False, using="owner"):
    """Create roles, profiles, users and (optionally) targets. Returns one dict per person; `password` is set only for NEW users."""
    members = members or SAMPLE
    out = []
    with tenant_tx(tenant_id, using=using):
        roles, profiles = _ensure_structure(tenant_id, using)
        created_users = {}
        for name, email, role in members:
            profile = profiles[STRUCTURE[role][1]]
            u = User.objects.using(using).filter(tenant_id=tenant_id, email__iexact=email).first()
            pw = None
            if u:
                u.role_id, u.profile_id = roles[role].id, profile.id
                if not u.full_name:
                    u.full_name = name
                if reset:  # new password, account unlocked and active, old sessions ended
                    pw = friendly_password()
                    u.password_hash, u.password_changed_at = hash_password(pw), timezone.now()
                    u.failed_attempts, u.locked_until, u.status = 0, None, "active"
                    Session.objects.using(using).filter(user_id=u.id, revoked_at__isnull=True).update(revoked_at=timezone.now())
                u.save(using=using)
            else:
                pw = friendly_password()
                assert not password_problems(pw, email)
                u = User.objects.using(using).create(tenant_id=tenant_id, email=email, full_name=name, profile_id=profile.id, role_id=roles[role].id,
                                                     status="active", password_hash=hash_password(pw), password_changed_at=timezone.now())
            created_users[email] = (u, role)
            out.append({"name": u.full_name, "email": email, "role": role, "profile": profile.name, "password": pw, "new": pw is not None,
                        "status": u.status, "locked": bool(u.locked_until and u.locked_until > timezone.now())})
        n = 0
        if targets:
            first = _first(timezone.localdate())
            for u, role in created_users.values():
                for metric, value in LEAF_TARGETS.get(role, {}).items():
                    for i in range(-back, months):
                        _, made = Target.objects.using(using).get_or_create(tenant_id=tenant_id, user_id=u.id, metric=metric, month=_add_months(first, i),
                                                                            defaults={"value": Decimal(value)})
                        n += made
        audit(tenant_id, "team.seed", detail={"people": len(out), "targets_added": n}, using=using)
    return out


# ---------------------------------------------------------------------------------------------- demo data
def _at(tz, month: date, rnd: random.Random, today: date):
    last = (_add_months(month, 1) - timedelta(days=1)).day
    day = rnd.randint(1, min(last, today.day) if (month.year, month.month) == (today.year, today.month) else last)
    return datetime.combine(date(month.year, month.month, day), time(rnd.randint(8, 17), rnd.randint(0, 59)), tzinfo=tz)


def seed_demo(tenant_id, *, months_back=3, using="owner", seed=7):
    """Marks every record with ' [demo]' so remove_demo can delete exactly these. Returns counts per object."""
    rnd = random.Random(seed)
    counts = {}
    with tenant_tx(tenant_id, using=using):
        tz = ZoneInfo(Tenant.objects.using(using).get(id=tenant_id).time_zone or "UTC")
        today = timezone.now().astimezone(tz).date()
        objs = {o.api_name: o for o in ObjectDef.objects.using(using).all()}
        users = {u.email: u for u in User.objects.using(using).select_related("role")}
        by_role = {}
        for u in users.values():
            if u.role:
                by_role.setdefault(u.role.name, []).append(u)
        sales, bd, mkt = by_role.get("Sales Executive", []), by_role.get("BD Executive", []), by_role.get("Marketing Executive", [])
        if not (sales or bd or mkt):
            raise ValueError("Create the teams first (run seedteams without --demo).")

        def add(api, owner, creator, when, name, data):
            r = Record.objects.using(using).create(tenant_id=tenant_id, object_def_id=objs[api].id, owner_id=owner.id, created_by_id=creator.id,
                                                   updated_by_id=creator.id, name=name + DEMO_TAG, data={"name": name + DEMO_TAG, **data})
            Record.objects.using(using).filter(id=r.id).update(created_at=when, updated_at=when)
            counts[api] = counts.get(api, 0) + 1
            return r

        for back in range(months_back, -1, -1):
            month = _add_months(_first(today), -back)
            full = back > 0  # past months: complete; current month: partly done
            scale = 1.0 if full else 0.6
            for u in sales:
                k = rnd.uniform(0.55, 1.25)
                for i in range(max(1, round(5 * k * scale))):
                    when = _at(tz, month, rnd, today)
                    won = rnd.random() < 0.62
                    amt = rnd.randint(18, 70) * 1000
                    d = {"stage": "Closed Won" if won else rnd.choice(["Prospecting", "Qualification", "Proposal", "Negotiation", "Closed Lost"]), "amount": amt,
                         "close_date": (when.date() + timedelta(days=rnd.randint(5, 30))).isoformat(), "source": rnd.choice(["Website", "Referral", "Trade show", "Partner"])}
                    d["probability"] = 100 if won else {"Prospecting": 10, "Qualification": 25, "Proposal": 50, "Negotiation": 75, "Closed Lost": 0}[d["stage"]]
                    if won:
                        d["won_date"] = min(when.date() + timedelta(days=rnd.randint(1, 12)), today).isoformat()
                        d["close_date"] = d["won_date"]
                    add("opportunity", u, u, when, f"{rnd.choice(['Coffee', 'Metals', 'Freight', 'Commodity', 'Diamond'])} deal {rnd.randint(100, 999)}", d)
                for i in range(round(12 * k * scale)):
                    add("quote", u, u, _at(tz, month, rnd, today), f"Quote {rnd.randint(1000, 9999)}", {"status": rnd.choice(["Sent", "Sent", "Accepted", "Draft", "Rejected"]),
                                                                                                         "total": rnd.randint(5, 40) * 1000})
                for i in range(round(6 * k * scale)):
                    cost = rnd.randint(8, 30) * 1000
                    add("shipment", u, u, _at(tz, month, rnd, today), f"Shipment {rnd.randint(1000, 9999)}",
                        {"status": rnd.choice(["Booked", "In transit", "Delivered", "Delivered"]), "mode": rnd.choice(["Sea FCL", "Air", "Road"]),
                         "freight_cost": cost, "sell_price": round(cost * rnd.uniform(1.08, 1.25)), "margin": round(cost * rnd.uniform(0.08, 0.2)),
                         "shipment_number": f"D-{rnd.randint(100000, 999999)}", "tracking_code": "DEMO" + str(rnd.randint(1000, 9999))})
                for i in range(round(20 * k * scale)):
                    when = _at(tz, month, rnd, today)
                    add("event", u, u, when, f"Client {rnd.choice(['call', 'meeting', 'visit'])}", {"type": rnd.choice(["Meeting", "Call", "Visit"]), "start": when.isoformat()})
            for u in bd:
                k = rnd.uniform(0.6, 1.2)
                for i in range(round(40 * k * scale)):
                    when = _at(tz, month, rnd, today)
                    status = rnd.choice(["New", "Contacted", "Qualified", "Qualified", "Converted", "Unqualified"])
                    d = {"status": status, "source": rnd.choice(["Cold call", "Referral", "Website", "Partner", "Email"]), "company": f"Prospect {rnd.randint(100, 999)} Ltd", "estimated_value": rnd.randint(10, 60) * 1000}
                    if status in ("Qualified", "Converted"):
                        d["qualified_date"] = min(when.date() + timedelta(days=rnd.randint(0, 6)), today).isoformat()
                    add("lead", u, u, when, f"Lead {rnd.randint(1000, 9999)}", d)
                for i in range(round(6 * k * scale)):
                    add("opportunity", u, u, _at(tz, month, rnd, today), f"BD opportunity {rnd.randint(100, 999)}",
                        {"stage": rnd.choice(["Prospecting", "Qualification", "Proposal"]), "amount": rnd.randint(25, 80) * 1000, "probability": 25,
                         "close_date": (today + timedelta(days=rnd.randint(10, 60))).isoformat()})
                for i in range(round(25 * k * scale)):
                    when = _at(tz, month, rnd, today)
                    add("event", u, u, when, "Introduction call", {"type": rnd.choice(["Meeting", "Call", "Demo"]), "start": when.isoformat()})
            for u in mkt:
                k = rnd.uniform(0.7, 1.3)
                for i in range(round(120 * k * scale)):
                    when = _at(tz, month, rnd, today)
                    add("lead", rnd.choice(bd) if bd else u, u, when, f"Campaign lead {rnd.randint(1000, 9999)}",
                        {"status": rnd.choice(["New", "New", "Contacted", "Qualified", "Unqualified"]), "source": rnd.choice(["Website", "Social media", "Email", "Trade show"]),
                         "company": f"Company {rnd.randint(100, 999)}"})
                for i in range(2 if full else 1):
                    s = _at(tz, month, rnd, today).date()
                    add("campaign", u, u, datetime.combine(s, time(9), tzinfo=tz), f"{rnd.choice(['Spring', 'Trade fair', 'Webinar', 'LinkedIn'])} campaign {rnd.randint(1, 99)}",
                        {"type": rnd.choice(["Email", "Webinar", "Trade show", "Social media"]), "status": "Active" if not full else "Completed", "start_date": s.isoformat(),
                         "budget": rnd.randint(2, 9) * 1000, "actual_cost": rnd.randint(1, 8) * 1000, "expected_revenue": rnd.randint(20, 90) * 1000})
        for u in sales + bd:
            for i in range(4):
                add("task", u, u, timezone.now(), f"Follow up {rnd.randint(10, 99)}", {"status": rnd.choice(["Not started", "In progress"]), "priority": "Normal",
                                                                                      "due_date": (today + timedelta(days=rnd.randint(-4, 5))).isoformat()})
        audit(tenant_id, "team.demo_seed", detail=counts, using=using)
    return counts


def remove_demo(tenant_id, *, using="owner") -> int:
    with tenant_tx(tenant_id, using=using):
        n = Record.objects.using(using).filter(name__endswith=DEMO_TAG).delete()[0]
        audit(tenant_id, "team.demo_remove", detail={"records": n}, using=using)
    return n
