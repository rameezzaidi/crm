"""Service cloud services (phase 4): case numbers, SLA clocks, service console, status changes, comments."""
from datetime import timedelta

from django.utils import timezone

from core.audit import audit
from core.errors import ApiError
from core.models import Tenant

from . import access, service
from .models import Record
from .seed import CASE_PRIORITY, CASE_STATUS

DEFAULT_SLA_HOURS = {"Critical": 4, "High": 8, "Medium": 24, "Low": 72}
DONE = ("Resolved", "Closed")
DUE_SOON = timedelta(hours=4)


def sla_hours(tenant_id):
    """Per-priority SLA targets. A tenant can override them in Tenant.settings["service"]["sla_hours"]."""
    custom = ((Tenant.objects.get(id=tenant_id).settings or {}).get("service") or {}).get("sla_hours") or {}
    out = dict(DEFAULT_SLA_HOURS)
    for k, v in custom.items():
        if k in out and isinstance(v, (int, float)) and 0 < v <= 24 * 90:
            out[k] = v
    return out


def after_case_save(ctx, record_id):
    """Fills defaults: case number, status, priority, SLA due date from priority, closed_at when resolved/closed."""
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    if not d.get("case_number"):
        n = Record.objects.filter(object_def_id=r.object_def_id).count()
        d["case_number"] = f"C-{n:06d}"
    d.setdefault("status", "New")
    d.setdefault("priority", "Medium")
    if not d.get("sla_due"):
        d["sla_due"] = (r.created_at + timedelta(hours=sla_hours(ctx.tenant_id)[d["priority"]])).isoformat()
    if d["status"] in DONE and not d.get("closed_at"):
        d["closed_at"] = timezone.now().isoformat()
    elif d["status"] not in DONE and d.get("closed_at"):
        d.pop("closed_at")
    if d != r.data:
        r.data = d
        r.save()


def sla_state(d, now=None):
    now = now or timezone.now()
    if d.get("status") in DONE:
        return "done"
    due = d.get("sla_due")
    if not due:
        return "ok"
    try:
        dt = timezone.datetime.fromisoformat(due)
    except ValueError:
        return "ok"
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return "breached" if dt < now else "due_soon" if dt - now <= DUE_SOON else "ok"


def _cases(ctx):
    o = service._obj("case")
    vq = access.visible_q(ctx, o, "read")
    if vq is None:
        raise ApiError(403, "forbidden", "You do not have access to cases.")
    return o, Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(vq)


@service.tx
def console(ctx):
    o, qs = _cases(ctx)
    recs = list(qs.order_by("-created_at")[:1000])
    now = timezone.now()
    acc_ids = {r.data.get("account") for r in recs if r.data.get("account")}
    names = {str(a.id): a.name for a in Record.objects.filter(id__in=acc_ids)}
    owners = service._owner_names(recs)
    out = {"open": 0, "breached": 0, "due_soon": 0, "resolved": 0, "by_status": {s: 0 for s in CASE_STATUS},
           "by_priority": {p: 0 for p in CASE_PRIORITY}, "queue": [], "can_edit": bool(access.object_perm(ctx, o).edit)}
    for r in recs:
        d = r.data or {}
        st = d.get("status") or "New"
        out["by_status"][st] = out["by_status"].get(st, 0) + 1
        state = sla_state(d, now)
        if st in DONE:
            out["resolved"] += 1
            continue
        out["open"] += 1
        out["by_priority"][d.get("priority") or "Medium"] = out["by_priority"].get(d.get("priority") or "Medium", 0) + 1
        out["breached"] += state == "breached"
        out["due_soon"] += state == "due_soon"
        out["queue"].append({"id": str(r.id), "number": d.get("case_number", ""), "subject": r.name, "account": names.get(str(d.get("account")), ""),
                             "priority": d.get("priority") or "Medium", "status": st, "queue": d.get("queue") or "", "sla_due": d.get("sla_due"),
                             "sla_state": state, "owner": owners.get(r.owner_id, "")})
    out["queue"].sort(key=lambda x: x["sla_due"] or "9999")
    return out


@service.tx
def set_status(ctx, case_id, status, resolution=None, ip=None):
    if status not in CASE_STATUS:
        raise ApiError(422, "validation", "Unknown status.", fields={"status": "Choose a valid status."})
    data = {"status": status}
    if resolution:
        data["resolution"] = resolution
    r = service.update_record(ctx, "case", case_id, data, ip=ip)
    audit(ctx.tenant_id, "case.status", actor=ctx.user_id, object_type="case", record_id=r["id"], detail={"status": status}, ip=ip)
    return r


@service.tx
def add_comment(ctx, case_id, body, public=False, ip=None):
    case = service.get_record(ctx, "case", case_id)
    body = (body or "").strip()
    if not body:
        raise ApiError(422, "validation", "Write a comment first.", fields={"body": "Required."})
    return service.create_record(ctx, "case_comment", {"name": body.splitlines()[0][:80], "case": case["id"], "body": body[:5000], "is_public": bool(public)}, ip=ip)
