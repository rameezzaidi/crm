"""Phase 11 - targets and role-based performance dashboards.

* A target is a monthly number per user and metric. Quarter / year targets are the sum of their months.
* A user whose role has sub-roles (a manager, director, chairman) is measured on the whole team below them
  (their own work included); everybody else is measured on their own work. If a manager has no target of
  their own for a metric, the targets of their direct reports are added up instead, so a team target is
  never silently zero.
* Achievement is always counted from live CRM records: "creator" metrics belong to whoever created the record
  (so marketing keeps credit for leads that are later handed to business development), "owner" metrics to the
  current owner (the person who closes the deal).
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.db.models import CharField, Count, DecimalField, Q, Sum, TextField, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce, NullIf, TruncDate
from django.utils import timezone

from core.audit import audit
from core.errors import ApiError
from core.models import Role, Tenant, User

from . import access, service
from .models import ObjectDef, Record, Target

OPEN_STAGES = ["Prospecting", "Qualification", "Proposal", "Negotiation"]
QUALIFIED = ["Qualified", "Converted"]
PERIODS = ("month", "quarter", "year")

# key -> definition. `by`: whose number it is. `date`: how the date of an event is found.
METRICS = {
    "revenue_won": dict(label="Revenue won", unit="money", by="owner"),
    "deals_won": dict(label="Deals won", unit="count", by="owner"),
    "pipeline_created": dict(label="New pipeline", unit="money", by="creator"),
    "quotes_sent": dict(label="Quotes sent", unit="count", by="creator"),
    "meetings": dict(label="Meetings and calls", unit="count", by="owner"),
    "new_leads": dict(label="New leads", unit="count", by="creator"),
    "qualified_leads": dict(label="Qualified leads", unit="count", by="owner"),
    "campaigns_run": dict(label="Campaigns started", unit="count", by="owner"),
    "shipments_booked": dict(label="Shipments booked", unit="count", by="creator"),
    "gross_margin": dict(label="Gross margin", unit="money", by="creator"),
}


# ------------------------------------------------------------------ periods
def _first(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def period_bounds(kind: str, ref: date):
    """[start, end) of the month / quarter / year that contains `ref`."""
    if kind == "month":
        s = _first(ref)
        return s, _add_months(s, 1)
    if kind == "quarter":
        s = date(ref.year, 3 * ((ref.month - 1) // 3) + 1, 1)
        return s, _add_months(s, 3)
    if kind == "year":
        return date(ref.year, 1, 1), date(ref.year + 1, 1, 1)
    raise ApiError(422, "validation", "Unknown period.", fields={"period": "Use month, quarter or year."})


def months_between(start: date, end: date) -> list[date]:
    out, m = [], start
    while m < end:
        out.append(m)
        m = _add_months(m, 1)
    return out


def period_label(kind, start):
    if kind == "month":
        return start.strftime("%B %Y")
    if kind == "quarter":
        return f"Q{(start.month - 1) // 3 + 1} {start.year}"
    return str(start.year)


def _tz(tenant_id):
    name = Tenant.objects.filter(id=tenant_id).values_list("time_zone", flat=True).first() or "UTC"
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def _dt(d: date, tz):
    return datetime.combine(d, time.min, tzinfo=tz)


# ------------------------------------------------------------------ achievement
def _recs(api_name):
    o = ObjectDef.objects.filter(api_name=api_name).first()
    return Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True) if o else Record.objects.none()


def _txt(key):
    return KeyTextTransform(key, "data")


def _num(key):
    return Cast(NullIf(_txt(key), Value("")), DecimalField(max_digits=18, decimal_places=2))


def _group(qs, by, sum_field=None):
    col = "owner_id" if by == "owner" else "created_by_id"
    qs = qs.filter(**{col + "__isnull": False})
    agg = Count("id") if sum_field is None else Sum(_num(sum_field))
    return {str(r[col]): float(r["v"] or 0) for r in qs.values(col).annotate(v=agg)}


def compute(metric: str, start: date, end: date, tz) -> dict[str, float]:
    """{user_id: value} for events dated in [start, end)."""
    s, e = start.isoformat(), end.isoformat()
    sdt, edt = _dt(start, tz), _dt(end, tz)
    by = METRICS[metric]["by"]
    created = Q(created_at__gte=sdt, created_at__lt=edt)
    if metric in ("revenue_won", "deals_won"):
        qs = _recs("opportunity").filter(data__stage="Closed Won").annotate(d=Coalesce(_txt("won_date"), _txt("close_date"), output_field=TextField())).filter(d__gte=s, d__lt=e)
        return _group(qs, by, "amount" if metric == "revenue_won" else None)
    if metric == "pipeline_created":
        return _group(_recs("opportunity").filter(created), by, "amount")
    if metric == "quotes_sent":
        return _group(_recs("quote").filter(created, data__status__in=["Sent", "Accepted"]), by)
    if metric == "meetings":
        return _group(_recs("event").annotate(d=_txt("start")).filter(d__gte=s, d__lt=e), by)
    if metric == "new_leads":
        return _group(_recs("lead").filter(created), by)
    if metric == "qualified_leads":
        fallback = Cast(TruncDate("updated_at", tzinfo=tz), TextField())
        qs = _recs("lead").filter(data__status__in=QUALIFIED).annotate(d=Coalesce(_txt("qualified_date"), fallback, output_field=TextField())).filter(d__gte=s, d__lt=e)
        return _group(qs, by)
    if metric == "campaigns_run":
        return _group(_recs("campaign").annotate(d=_txt("start_date")).filter(d__gte=s, d__lt=e), by)
    if metric == "shipments_booked":
        return _group(_recs("shipment").filter(created), by)
    if metric == "gross_margin":
        return _group(_recs("shipment").filter(created), by, "margin")
    raise KeyError(metric)


# ------------------------------------------------------------------ people
class Org:
    """Users, the role tree and everybody's target rows, loaded once per request."""

    def __init__(self):
        self.users = {str(u.id): u for u in User.objects.select_related("profile")}
        self.roles = {str(r.id): r for r in Role.objects.all()}
        self.kids: dict[str, list[str]] = {}
        for rid, r in self.roles.items():
            if r.parent_id:
                self.kids.setdefault(str(r.parent_id), []).append(rid)
        self._targets: dict | None = None

    def role_name(self, u):
        r = self.roles.get(str(u.role_id)) if u.role_id else None
        return r.name if r else ""

    def sub_roles(self, role_id) -> set[str]:
        out, stack = set(), [str(role_id)] if role_id else []
        while stack:
            for c in self.kids.get(stack.pop(), []):
                if c not in out:
                    out.add(c)
                    stack.append(c)
        return out

    def is_team(self, u) -> bool:
        return bool(u.role_id and self.sub_roles(u.role_id))

    def is_executive(self, u) -> bool:
        p = u.profile.system_permissions or {}
        return bool(p.get("view_executive") or p.get("manage_setup"))

    def level(self, u) -> str:
        if self.is_executive(u):
            return "executive"
        return "manager" if self.is_team(u) else "member"

    def people_below(self, u) -> list[User]:
        """Everybody the user is responsible for (not counting the user); administrators without a role cover everyone."""
        if not u.role_id:
            if (u.profile.system_permissions or {}).get("manage_setup"):
                return [x for x in self.users.values() if x.id != u.id and x.status != "deactivated"]
            return []
        subs = self.sub_roles(u.role_id)
        return [x for x in self.users.values() if x.role_id and str(x.role_id) in subs and x.status != "deactivated"]

    def reports(self, u) -> list[User]:
        """Direct reports: people in the roles immediately under the user's role (roots for a role-less administrator)."""
        if u.role_id:
            direct = set(self.kids.get(str(u.role_id), []))
        elif (u.profile.system_permissions or {}).get("manage_setup"):
            direct = {rid for rid, r in self.roles.items() if not r.parent_id}
        else:
            direct = set()
        return sorted([x for x in self.users.values() if x.role_id and str(x.role_id) in direct and x.status != "deactivated"],
                      key=lambda x: x.full_name.lower())

    def owners(self, u) -> set[str]:
        ids = {str(u.id)}
        if self.is_team(u) or (not u.role_id and self.is_executive(u)):
            ids |= {str(x.id) for x in self.people_below(u)}
        return ids

    def load_targets(self, months: list[date]):
        self._targets = {}
        for t in Target.objects.filter(month__in=months):
            self._targets[(str(t.user_id), t.metric, t.month)] = float(t.value)

    def target(self, u, metric, month, _depth=0) -> float:
        """Explicit target, or the sum of the direct reports' targets when the user has none."""
        v = self._targets.get((str(u.id), metric, month))
        if v is not None:
            return v
        if _depth > 6:
            return 0.0
        return sum(self.target(x, metric, month, _depth + 1) for x in self.reports(u))

    def period_target(self, u, metric, months) -> float:
        return round(sum(self.target(u, metric, m) for m in months), 2)


def _sum_for(values: dict, owners) -> float:
    return round(sum(values.get(o, 0.0) for o in owners), 2)


def _status(actual, target, elapsed):
    if not target:
        return "no_target"
    if actual >= target:
        return "achieved"
    expected = target * elapsed
    if actual >= expected * 0.9:
        return "on_track"
    if actual >= expected * 0.6:
        return "at_risk"
    return "behind"


def _elapsed(start: date, end: date, today: date) -> float:
    if today >= end:
        return 1.0
    if today < start:
        return 0.0
    return (today - start).days / max((end - start).days, 1) + 1 / max((end - start).days, 1)


def _pct(actual, target):
    return round(100 * actual / target, 1) if target else None


def _visible_subject(ctx, org: Org, user_id):
    me = org.users.get(ctx.user_id)
    if not me:
        raise ApiError(404, "not_found", "User not found.")
    if user_id in (None, "", ctx.user_id):
        return me
    subject = org.users.get(str(user_id))
    if not subject or subject.status == "deactivated":
        raise ApiError(404, "not_found", "User not found.")
    if not (ctx.can("manage_setup") or str(subject.id) in {str(x.id) for x in org.people_below(me)}):
        raise ApiError(403, "forbidden", "You can only open the dashboards of people in your team.")
    return subject


# ------------------------------------------------------------------ the dashboard
@service.tx
def dashboard(ctx, *, period="month", on=None, user_id=None):
    if period not in PERIODS:
        raise ApiError(422, "validation", "Unknown period.", fields={"period": "Use month, quarter or year."})
    tz = _tz(ctx.tenant_id)
    today = timezone.now().astimezone(tz).date()
    try:
        ref = date.fromisoformat(on) if on else today
    except ValueError:
        raise ApiError(422, "validation", "Date must look like 2026-12-31.", fields={"on": "Invalid date."})
    start, end = period_bounds(period, ref)
    months = months_between(start, end)
    org = Org()
    org.load_targets(months)
    subject = _visible_subject(ctx, org, user_id)
    owners = org.owners(subject)
    level = org.level(subject)
    elapsed = _elapsed(start, end, today)
    days_left = max((end - max(today, start)).days, 0) if today < end else 0

    actual = {m: compute(m, start, end, tz) for m in METRICS}
    cards = []
    for key, meta in METRICS.items():
        tgt = org.period_target(subject, key, months)
        if tgt:
            cards.append(_card(key, meta, tgt, _sum_for(actual[key], owners), elapsed, days_left))
    if not cards:  # no targets yet: still show what has happened
        for key, meta in METRICS.items():
            act = _sum_for(actual[key], owners)
            if act:
                cards.append(_card(key, meta, 0.0, act, elapsed, days_left))
    shown = [c["metric"] for c in cards]

    rev = next((c for c in cards if c["metric"] == "revenue_won"), None)
    if rev:
        rev["forecast"] = round(rev["actual"] + _weighted_open(owners, start, end), 2)

    rows = []
    listed = org.reports(subject)
    for _ in range(3):  # an executive sees the departments straight away, not a single "Director" row
        if level == "executive" and len(listed) == 1 and org.is_team(listed[0]) and org.reports(listed[0]):
            listed = org.reports(listed[0])
    for u in listed:
        o = org.owners(u)
        cells, ratios = {}, []
        for key in shown:
            t = org.period_target(u, key, months)
            a = _sum_for(actual[key], o)
            cells[key] = {"target": t, "actual": a, "pct": _pct(a, t)}
            if t:
                ratios.append(min(a / t, 1.0))
        rows.append({"id": str(u.id), "name": u.full_name, "role": org.role_name(u), "team": org.is_team(u), "level": org.level(u),
                     "members": max(len(o) - 1, 0), "metrics": cells, "overall": round(100 * sum(ratios) / len(ratios)) if ratios else None})
    rows.sort(key=lambda r: (-(r["overall"] if r["overall"] is not None else -1), r["name"].lower()))

    out = {
        "level": level,
        "currency": Tenant.objects.get(id=ctx.tenant_id).corporate_currency,
        "period": {"type": period, "start": start.isoformat(), "end": (end - timedelta(days=1)).isoformat(), "label": period_label(period, start),
                   "elapsed_pct": round(100 * elapsed), "days_left": days_left, "today": today.isoformat(),
                   "prev": _shift(period, start, -1).isoformat(), "next": _shift(period, start, 1).isoformat()},
        "subject": {"id": str(subject.id), "name": subject.full_name, "role": org.role_name(subject), "profile": subject.profile.name,
                    "team": org.is_team(subject), "team_size": max(len(owners) - 1, 0), "is_me": str(subject.id) == ctx.user_id},
        "cards": cards, "team": rows,
        "can_set_targets": bool(ctx.can("manage_setup") or org.is_team(org.users[ctx.user_id])),
        "panels": _panels(ctx, org, subject, owners, shown, start, end, tz, today),
        "metrics": {k: {"label": v["label"], "unit": v["unit"]} for k, v in METRICS.items()},
    }
    return out


def _shift(kind, start, n):
    return _add_months(start, n * {"month": 1, "quarter": 3, "year": 12}[kind])


def _card(key, meta, target, actual, elapsed, days_left):
    remaining = max(target - actual, 0.0)
    return {"metric": key, "label": meta["label"], "unit": meta["unit"], "target": target, "actual": actual, "pct": _pct(actual, target),
            "expected": round(target * elapsed, 2), "status": _status(actual, target, elapsed), "remaining": round(remaining, 2),
            "per_day": round(remaining / days_left, 2) if days_left and remaining else 0.0}


def _weighted_open(owners, start, end) -> float:
    qs = _recs("opportunity").filter(owner_id__in=list(owners), data__stage__in=OPEN_STAGES).annotate(d=_txt("close_date")).filter(d__gte=start.isoformat(), d__lt=end.isoformat())
    total = 0.0
    for r in qs[:5000]:
        try:
            amt = float(r.data.get("amount") or 0)
            prob = float(r.data.get("probability") if r.data.get("probability") not in (None, "") else 10)
        except (TypeError, ValueError):
            continue
        total += amt * prob / 100
    return round(total, 2)


@service.tx
def trend(ctx, *, metric, period="month", on=None, user_id=None):
    if metric not in METRICS:
        raise ApiError(422, "validation", "Unknown metric.", fields={"metric": "Unknown metric."})
    tz = _tz(ctx.tenant_id)
    today = timezone.now().astimezone(tz).date()
    try:
        ref = date.fromisoformat(on) if on else today
    except ValueError:
        raise ApiError(422, "validation", "Date must look like 2026-12-31.", fields={"on": "Invalid date."})
    start, end = period_bounds(period if period in PERIODS else "month", ref)
    first = date(start.year, 1, 1) if period == "year" else _add_months(_first(end - timedelta(days=1)), -5)
    ms = months_between(first, date(start.year + 1, 1, 1)) if period == "year" else months_between(first, _add_months(first, 6))
    org = Org()
    org.load_targets(ms)
    subject = _visible_subject(ctx, org, user_id)
    owners = org.owners(subject)
    pts = []
    for m in ms:
        nxt = _add_months(m, 1)
        pts.append({"month": m.isoformat(), "label": m.strftime("%b %Y"), "actual": _sum_for(compute(metric, m, nxt, tz), owners),
                    "target": org.period_target(subject, metric, [m])})
    return {"metric": metric, "label": METRICS[metric]["label"], "unit": METRICS[metric]["unit"], "points": pts}


# ------------------------------------------------------------------ side panels
def _can_read(ctx, api_name):
    o = ObjectDef.objects.filter(api_name=api_name).first()
    return o if o and access.object_perm(ctx, o).read else None


def _panels(ctx, org, subject, owners, shown, start, end, tz, today):
    names = {uid: u.full_name for uid, u in org.users.items()}
    ids = list(owners)
    p = {}
    if _can_read(ctx, "opportunity") and (set(shown) & {"revenue_won", "deals_won", "pipeline_created", "quotes_sent"} or org.level(subject) == "executive"):
        stages = {s: {"stage": s, "count": 0, "amount": 0.0} for s in OPEN_STAGES}
        soon = []
        for r in _recs("opportunity").filter(owner_id__in=ids, data__stage__in=OPEN_STAGES).order_by("created_at")[:5000]:
            st = stages[r.data.get("stage")]
            try:
                amt = float(r.data.get("amount") or 0)
            except (TypeError, ValueError):
                amt = 0.0
            st["count"] += 1
            st["amount"] += amt
            soon.append((r.data.get("close_date") or "9999-12-31", amt, r))
        for s in stages.values():
            s["amount"] = round(s["amount"], 2)
        soon.sort(key=lambda x: x[0])
        p["pipeline"] = {"stages": list(stages.values()),
                         "closing_soon": [{"id": str(r.id), "name": r.name, "amount": a, "close_date": r.data.get("close_date"), "stage": r.data.get("stage"),
                                           "owner": names.get(str(r.owner_id), "")} for _, a, r in soon[:6]]}
    if _can_read(ctx, "lead") and (set(shown) & {"new_leads", "qualified_leads"} or org.level(subject) == "executive"):
        by_status, by_source = {}, {}
        for r in _recs("lead").filter(created_by_id__in=ids, created_at__gte=_dt(start, tz), created_at__lt=_dt(end, tz))[:5000]:
            s, src = r.data.get("status") or "New", r.data.get("source") or "Unknown"
            by_status[s] = by_status.get(s, 0) + 1
            by_source[src] = by_source.get(src, 0) + 1
        p["leads"] = {"by_status": by_status, "by_source": dict(sorted(by_source.items(), key=lambda kv: -kv[1]))}
    if _can_read(ctx, "campaign") and ("campaigns_run" in shown or "new_leads" in shown and org.level(subject) != "member"):
        rows = []
        for r in _recs("campaign").filter(data__status__in=["Planned", "Active"]).order_by("-created_at")[:6]:
            d = r.data
            rows.append({"id": str(r.id), "name": r.name, "status": d.get("status"), "budget": d.get("budget"), "actual_cost": d.get("actual_cost"),
                         "expected_revenue": d.get("expected_revenue")})
        p["campaigns"] = rows
    todo = {"overdue_tasks": 0, "due_today": 0, "meetings": []}
    if _can_read(ctx, "task"):
        for r in _recs("task").filter(owner_id__in=ids).exclude(data__status="Completed")[:5000]:
            due = r.data.get("due_date")
            if due and due < today.isoformat():
                todo["overdue_tasks"] += 1
            elif due == today.isoformat():
                todo["due_today"] += 1
    if _can_read(ctx, "event"):
        t0, t1 = today.isoformat(), (today + timedelta(days=7)).isoformat()
        evs = _recs("event").filter(owner_id__in=ids).annotate(d=_txt("start")).filter(d__gte=t0, d__lt=t1).order_by("d")[:6]
        todo["meetings"] = [{"id": str(r.id), "name": r.name, "start": r.data.get("start"), "type": r.data.get("type"), "owner": names.get(str(r.owner_id), "")} for r in evs]
    p["activity"] = todo
    if org.level(subject) == "executive":
        try:
            from . import logistics
            lo = logistics.overview(ctx)
            p["logistics"] = {k: lo.get(k) for k in ("active", "late_count", "customs_held", "open_quotes", "licences_due_30", "licences_expired", "margin_month")}
        except ApiError:
            pass
    return p


# ------------------------------------------------------------------ setting targets
def _manageable(ctx, org: Org) -> list[User]:
    me = org.users[ctx.user_id]
    if ctx.can("manage_setup"):
        people = [x for x in org.users.values() if x.status != "deactivated"]
    else:
        people = [x for x in org.people_below(me)]
    return sorted(people, key=lambda x: (org.role_name(x), x.full_name.lower()))


@service.tx
def target_grid(ctx, month=None):
    try:
        m = _first(date.fromisoformat(month + "-01")) if month else _first(timezone.localdate())
    except ValueError:
        raise ApiError(422, "validation", "Month must look like 2026-12.", fields={"month": "Invalid month."})
    org = Org()
    people = _manageable(ctx, org)
    rows = {}
    for t in Target.objects.filter(month=m, user_id__in=[x.id for x in people]):
        rows.setdefault(str(t.user_id), {})[t.metric] = float(t.value)
    return {"month": m.isoformat(), "currency": Tenant.objects.get(id=ctx.tenant_id).corporate_currency,
            "metrics": [{"key": k, "label": v["label"], "unit": v["unit"]} for k, v in METRICS.items()],
            "users": [{"id": str(x.id), "name": x.full_name, "role": org.role_name(x), "team": org.is_team(x), "targets": rows.get(str(x.id), {})} for x in people]}


@service.tx
def set_target(ctx, *, user_id, metric, month, months=1, value=None, ip=None):
    if metric not in METRICS:
        raise ApiError(422, "validation", "Unknown metric.", fields={"metric": "Unknown metric."})
    if not 1 <= int(months) <= 24:
        raise ApiError(422, "validation", "Choose between 1 and 24 months.", fields={"months": "1 to 24."})
    try:
        first = _first(date.fromisoformat(month + "-01"))
    except ValueError:
        raise ApiError(422, "validation", "Month must look like 2026-12.", fields={"month": "Invalid month."})
    org = Org()
    me = org.users[ctx.user_id]
    target_user = org.users.get(str(user_id))
    if not target_user or target_user.status == "deactivated":
        raise ApiError(404, "not_found", "User not found.")
    allowed = ctx.can("manage_setup") or (str(target_user.id) != ctx.user_id and str(target_user.id) in {str(x.id) for x in org.people_below(me)})
    if not allowed:
        raise ApiError(403, "forbidden", "You can set targets for the people in your team only (not for yourself).")
    ms = [_add_months(first, i) for i in range(int(months))]
    if value in (None, ""):
        n = Target.objects.filter(user_id=target_user.id, metric=metric, month__in=ms).delete()[0]
        audit(ctx.tenant_id, "target.clear", actor=ctx.user_id, object_type="target", detail={"user": target_user.email, "metric": metric, "from": ms[0].isoformat(), "months": len(ms)}, ip=ip)
        return {"cleared": n}
    try:
        v = Decimal(str(value))
    except InvalidOperation:
        raise ApiError(422, "validation", "Enter a number.", fields={"value": "Enter a number."})
    if v < 0 or v > Decimal("999999999999"):
        raise ApiError(422, "validation", "Enter a number from 0 upwards.", fields={"value": "Out of range."})
    for m in ms:
        Target.objects.update_or_create(tenant_id=ctx.tenant_id, user_id=target_user.id, metric=metric, month=m,
                                        defaults={"value": v, "created_by_id": ctx.user_id})
    audit(ctx.tenant_id, "target.set", actor=ctx.user_id, object_type="target",
          detail={"user": target_user.email, "metric": metric, "value": str(v), "from": ms[0].isoformat(), "months": len(ms)}, ip=ip)
    return {"saved": len(ms)}


# ------------------------------------------------------------------ record hooks
def after_lead_save(ctx, record_id):
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    if d.get("status") in QUALIFIED and not d.get("qualified_date"):
        d["qualified_date"] = timezone.localdate().isoformat()
    elif d.get("status") not in QUALIFIED and d.get("qualified_date"):
        d.pop("qualified_date")
    if d != r.data:
        r.data = d
        r.save()


def after_opportunity_save(ctx, record_id):
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    if d.get("stage") == "Closed Won" and not d.get("won_date"):
        d["won_date"] = timezone.localdate().isoformat()
    elif d.get("stage") != "Closed Won" and d.get("won_date"):
        d.pop("won_date")
    if d != r.data:
        r.data = d
        r.save()
