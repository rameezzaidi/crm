"""Phase 7 - campaigns: members and results."""
from core.errors import ApiError

from . import service
from .models import Record


def _campaign(ctx, campaign_id):
    o = service._obj("campaign")
    return o, service._record_or_error(ctx, o, campaign_id)


def _members(ctx, campaign_id):
    o = service._obj("campaign_member")
    q = service.access.visible_q(ctx, o, "read")
    if q is None:
        return []
    return list(Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True, data__campaign=str(campaign_id)).filter(q))


@service.tx
def add_members(ctx, campaign_id, *, lead_ids=(), contact_ids=(), status="Sent", ip=None):
    _, camp = _campaign(ctx, campaign_id)
    if len(lead_ids) + len(contact_ids) > 500:
        raise ApiError(422, "validation", "Add at most 500 people at a time.")
    have = {(k, (m.data or {}).get(k)) for m in _members(ctx, campaign_id) for k in ("lead", "contact") if (m.data or {}).get(k)}
    added = skipped = 0
    for kind, ids in (("lead", lead_ids), ("contact", contact_ids)):
        for i in ids:
            if (kind, str(i)) in have:
                skipped += 1
                continue
            target = service._record_or_error(ctx, service._obj(kind), i)
            service.create_record(ctx, "campaign_member", {"name": f"{target.name} - {camp.name}"[:255], "campaign": str(campaign_id),
                                                           kind: str(i), "status": status}, ip=ip)
            added += 1
    return {"added": added, "skipped": skipped}


@service.tx
def summary(ctx, campaign_id):
    _, camp = _campaign(ctx, campaign_id)
    d = camp.data or {}
    members = _members(ctx, campaign_id)
    by = {"Sent": 0, "Responded": 0, "Converted": 0}
    converted_leads = 0
    for m in members:
        st = (m.data or {}).get("status") or "Sent"
        by[st] = by.get(st, 0) + 1
    lead_ids = [(m.data or {}).get("lead") for m in members if (m.data or {}).get("lead")]
    if lead_ids:
        converted_leads = Record.objects.filter(id__in=lead_ids, data__status="Converted", deleted_at__isnull=True).count()
    total = len(members)
    converted = max(by.get("Converted", 0), converted_leads)
    responded = by.get("Responded", 0) + by.get("Converted", 0)
    cost = float(d.get("actual_cost") or 0)
    revenue = float(d.get("expected_revenue") or 0)
    return {"members": total, "by_status": by, "responded": responded, "converted": converted,
            "response_rate": round(100 * responded / total, 1) if total else 0,
            "conversion_rate": round(100 * converted / total, 1) if total else 0,
            "budget": float(d.get("budget") or 0), "actual_cost": cost, "expected_revenue": revenue,
            "cost_per_member": round(cost / total, 2) if total and cost else None,
            "roi_percent": round(100 * (revenue - cost) / cost, 1) if cost else None}
