"""Phase 9 - TIG industry pack: shipments, freight quotes, customs, licences, tracking."""
import hmac
import secrets
from datetime import date, timedelta

from django.utils import timezone

from core.errors import ApiError
from core.tenancy import tenant_tx

from . import access, service
from .models import ObjectDef, Record

DONE = ("Delivered", "Cancelled")
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def after_shipment_save(ctx, record_id):
    """Number + tracking code, default status, margin, delivered date, and a public milestone whenever the status changes."""
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    if not d.get("shipment_number"):
        n = Record.objects.filter(object_def_id=r.object_def_id).count()
        while Record.objects.filter(object_def_id=r.object_def_id, data__shipment_number=f"S-{n:06d}").exists():
            n += 1
        d["shipment_number"] = f"S-{n:06d}"
    if not d.get("tracking_code"):
        d["tracking_code"] = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    d.setdefault("status", "Booked")
    d["margin"] = round(_num(d.get("sell_price")) - _num(d.get("freight_cost")), 2) if d.get("sell_price") not in (None, "") else d.get("margin")
    if d["status"] == "Delivered" and not d.get("delivered_date"):
        d["delivered_date"] = timezone.localdate().isoformat()
    if d["status"] != d.get("last_status"):
        ev = ObjectDef.objects.filter(api_name="shipment_event").first()
        if ev:
            Record.objects.create(tenant_id=r.tenant_id, object_def_id=ev.id, owner_id=r.owner_id, name=d["status"], created_by_id=ctx.user_id,
                                  data={"name": d["status"], "shipment": str(r.id), "event_time": timezone.now().isoformat(), "public": True})
        d["last_status"] = d["status"]
    if d != r.data:
        r.data = d
        r.save()


def after_quote_save(ctx, record_id):
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    d.setdefault("status", "Draft")
    if d.get("cost") not in (None, "") and d.get("price") in (None, ""):
        d["price"] = round(_num(d["cost"]) * (1 + _num(d.get("margin_percent", 15)) / 100), 2)
        d.setdefault("margin_percent", 15)
    if d != r.data:
        r.data = d
        r.save()


@service.tx
def convert_quote(ctx, quote_id, ip=None):
    """Accepted freight quote -> a shipment carrying route, cargo, cost and price."""
    q = service._record_or_error(ctx, service._obj("freight_quote"), quote_id, "edit")
    d = q.data or {}
    if d.get("shipment"):
        raise ApiError(409, "conflict", "This quote already became a shipment.")
    if d.get("status") in ("Rejected", "Expired"):
        raise ApiError(409, "conflict", f"A {d['status'].lower()} quote cannot be booked.")
    ship = {"name": q.name, "mode": d.get("mode"), "origin": d.get("origin"), "destination": d.get("destination"), "commodity": d.get("commodity"),
            "weight_kg": d.get("weight_kg"), "volume_cbm": d.get("volume_cbm"), "freight_cost": d.get("cost"), "sell_price": d.get("price"), "status": "Booked"}
    if d.get("account"):
        ship["account"] = d["account"]
    rec = service.create_record(ctx, "shipment", {k: v for k, v in ship.items() if v not in (None, "")}, ip=ip)
    service.update_record(ctx, "freight_quote", quote_id, {"status": "Accepted", "shipment": rec["id"]}, ip=ip)
    return rec


def _visible(ctx, api):
    o = service._obj(api)
    q = access.visible_q(ctx, o, "read")
    if q is None:
        return o, Record.objects.none()
    return o, Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(q)


@service.tx
def overview(ctx):
    today = timezone.localdate()
    t0 = today.isoformat()
    _, ships = _visible(ctx, "shipment")
    rows = list(ships.order_by("-created_at")[:5000])
    by, late, margin, month_margin = {}, [], 0.0, 0.0
    names = {str(i): n for i, n in Record.objects.filter(id__in=[(r.data or {}).get("account") for r in rows if (r.data or {}).get("account")]).values_list("id", "name")}
    for r in rows:
        d = r.data or {}
        st = d.get("status") or "Booked"
        by[st] = by.get(st, 0) + 1
        margin += _num(d.get("margin"))
        if st == "Delivered" and str(d.get("delivered_date", ""))[:7] == t0[:7]:
            month_margin += _num(d.get("margin"))
        if st not in DONE and d.get("eta") and d["eta"] < t0:
            late.append({"id": str(r.id), "number": d.get("shipment_number", ""), "title": r.name, "customer": names.get(str(d.get("account")), ""),
                         "status": st, "eta": d["eta"], "days_late": (today - date.fromisoformat(d["eta"])).days})
    late.sort(key=lambda x: -x["days_late"])
    _, quotes = _visible(ctx, "freight_quote")
    open_quotes = sum(1 for r in quotes[:5000] if (r.data or {}).get("status") in (None, "Draft", "Sent"))
    _, cust = _visible(ctx, "customs_entry")
    held = sum(1 for r in cust[:5000] if (r.data or {}).get("status") == "Held")
    _, lic = _visible(ctx, "licence")
    soon, expired = [], 0
    for r in lic[:5000]:
        d = r.data or {}
        exp = d.get("expiry_date")
        if not exp or d.get("status") == "Suspended":
            continue
        days = (date.fromisoformat(exp) - today).days
        if days < 0:
            expired += 1
        if days <= 60:
            soon.append({"id": str(r.id), "title": r.name, "type": d.get("type", ""), "number": d.get("number", ""), "expiry": exp, "days_left": days})
    soon.sort(key=lambda x: x["days_left"])
    return {"by_status": by, "total": len(rows), "active": sum(v for k, v in by.items() if k not in DONE), "late": late[:15], "late_count": len(late),
            "open_quotes": open_quotes, "customs_held": held, "licences_expiring": soon[:15], "licences_expired": expired,
            "licences_due_30": sum(1 for x in soon if 0 <= x["days_left"] <= 30), "margin_total": round(margin, 2), "margin_month": round(month_margin, 2)}


def track(slug, number, code):
    """Public tracking. Needs both the shipment number and its secret tracking code. Never exposes prices or other customers."""
    from core.tenancy import resolve_tenant
    t = resolve_tenant(slug)
    fail = ApiError(404, "not_found", "We could not find a shipment with that number and code.")
    if not t or not number or not code:
        raise fail
    with tenant_tx(t["id"]):
        o = ObjectDef.objects.filter(api_name="shipment").first()
        r = o and Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True, data__shipment_number=number.strip().upper()).first()
        if not r or not hmac.compare_digest(str((r.data or {}).get("tracking_code", "")), code.strip().upper()):
            raise fail
        d = r.data
        ev = ObjectDef.objects.filter(api_name="shipment_event").first()
        events = [{"name": e.name, "when": (e.data or {}).get("event_time") or e.created_at.isoformat(), "location": (e.data or {}).get("location", "")}
                  for e in Record.objects.filter(object_def_id=ev.id, deleted_at__isnull=True, data__shipment=str(r.id), data__public=True).order_by("-created_at")[:50]] if ev else []
        return {"company": t["name"], "number": d.get("shipment_number"), "status": d.get("status"), "mode": d.get("mode"), "origin": d.get("origin"),
                "destination": d.get("destination"), "etd": d.get("etd"), "eta": d.get("eta"), "delivered_date": d.get("delivered_date"),
                "container_no": d.get("container_no"), "events": events}
