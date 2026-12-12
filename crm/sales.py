"""Sales cloud services (phase 3): pipeline board, stage moves, lead conversion, quote totals, sales summary."""
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from core.audit import audit
from core.errors import ApiError

from . import access, service
from .models import ObjectDef, Record
from .seed import STAGES

DEFAULT_PROBABILITY = {"Prospecting": 10, "Qualification": 25, "Proposal": 50, "Negotiation": 75, "Closed Won": 100, "Closed Lost": 0}
OPEN_STAGES = STAGES[:4]


def _num(v, default=0.0):
    try:
        return float(Decimal(str(v))) if v not in (None, "") else default
    except (InvalidOperation, ValueError):
        return default


def quote_total(data: dict) -> float:
    """(quantity x unit price) less discount, plus tax. Rounded to 2 places."""
    gross = _num(data.get("quantity"), 1.0) * _num(data.get("unit_price"))
    net = gross * (1 - _num(data.get("discount_percent")) / 100)
    return round(net * (1 + _num(data.get("tax_percent")) / 100), 2)


def recalc_quote(ctx, record_id):
    """Called by the object service after a quote is saved. Fills unit price from the product when empty."""
    r = Record.objects.get(id=record_id)
    d = dict(r.data or {})
    if not d.get("unit_price") and d.get("product"):
        p = Record.objects.filter(id=d["product"], deleted_at__isnull=True).first()
        if p and (p.data or {}).get("unit_price") is not None:
            d["unit_price"] = p.data["unit_price"]
    d["total"] = quote_total(d)
    if d != r.data:
        r.data = d
        r.save()


def _visible(ctx, api_name):
    o = service._obj(api_name)
    vq = access.visible_q(ctx, o, "read")
    if vq is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    return o, Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(vq)


@service.tx
def pipeline(ctx):
    o, qs = _visible(ctx, "opportunity")
    recs = list(qs.order_by("-created_at")[:500])
    acc_ids = {r.data.get("account") for r in recs if r.data.get("account")}
    names = {str(a.id): a.name for a in Record.objects.filter(id__in=acc_ids)}
    owners = service._owner_names(recs)
    cols = {s: {"stage": s, "count": 0, "amount": 0.0, "items": []} for s in STAGES}
    for r in recs:
        st = r.data.get("stage") if r.data.get("stage") in cols else STAGES[0]
        c = cols[st]
        amt = _num(r.data.get("amount"))
        c["count"] += 1
        c["amount"] += amt
        c["items"].append({"id": str(r.id), "name": r.name, "amount": amt, "close_date": r.data.get("close_date"),
                           "account": names.get(str(r.data.get("account")), ""), "owner": owners.get(r.owner_id, "")})
    perm = access.object_perm(ctx, o)
    return {"stages": [cols[s] for s in STAGES], "can_edit": bool(perm.edit)}


@service.tx
def move_stage(ctx, opportunity_id, stage, ip=None):
    if stage not in STAGES:
        raise ApiError(422, "validation", "Unknown stage.", fields={"stage": "Choose a valid stage."})
    rec = service.get_record(ctx, "opportunity", opportunity_id)
    data = {"stage": stage, "probability": DEFAULT_PROBABILITY[stage]}
    return service.update_record(ctx, "opportunity", rec["id"], data, ip=ip)


@service.tx
def convert_lead(ctx, lead_id, *, create_opportunity=True, opportunity_name="", ip=None):
    lead = service.get_record(ctx, "lead", lead_id)
    d = lead["data"]
    if d.get("status") == "Converted":
        raise ApiError(409, "already_converted", "This lead has already been converted.")
    company = (d.get("company") or lead["name"] or "").strip()
    if not company:
        raise ApiError(422, "validation", "Add a company or name to the lead first.")
    acc_data = {"name": company}
    for k in ("industry", "phone"):
        if d.get(k):
            acc_data[k] = d[k]
    account = service.create_record(ctx, "account", acc_data, ip=ip)
    contact_data = {"name": lead["name"], "account": account["id"]}
    for k in ("title", "email", "phone"):
        if d.get(k):
            contact_data[k] = d[k]
    contact = service.create_record(ctx, "contact", contact_data, ip=ip)
    opp = None
    if create_opportunity:
        od = {"name": (opportunity_name or f"{company} - new deal")[:255], "account": account["id"], "contact": contact["id"],
              "stage": "Prospecting", "probability": DEFAULT_PROBABILITY["Prospecting"]}
        if d.get("estimated_value") is not None:
            od["amount"] = d["estimated_value"]
        if d.get("source"):
            od["source"] = d["source"]
        opp = service.create_record(ctx, "opportunity", od, ip=ip)
    upd = {"status": "Converted", "converted_account": account["id"]}
    if opp:
        upd["converted_opportunity"] = opp["id"]
    service.update_record(ctx, "lead", lead["id"], upd, ip=ip)
    audit(ctx.tenant_id, "lead.convert", actor=ctx.user_id, object_type="lead", record_id=lead["id"],
          detail={"account": account["id"], "opportunity": opp["id"] if opp else None}, ip=ip)
    return {"account_id": account["id"], "contact_id": contact["id"], "opportunity_id": opp["id"] if opp else None}


@service.tx
def summary(ctx):
    out = {"leads": {}, "open_pipeline": 0.0, "weighted_forecast": 0.0, "won_amount": 0.0, "won_count": 0, "lost_count": 0,
           "open_count": 0, "win_rate": None}
    try:
        _, lq = _visible(ctx, "lead")
        for r in lq:
            s = r.data.get("status") or "New"
            out["leads"][s] = out["leads"].get(s, 0) + 1
    except ApiError:
        pass
    try:
        _, oq = _visible(ctx, "opportunity")
    except ApiError:
        return out
    for r in oq:
        st, amt = r.data.get("stage"), _num(r.data.get("amount"))
        if st == "Closed Won":
            out["won_amount"] += amt
            out["won_count"] += 1
        elif st == "Closed Lost":
            out["lost_count"] += 1
        else:
            out["open_pipeline"] += amt
            out["open_count"] += 1
            p = r.data.get("probability")
            out["weighted_forecast"] += amt * (_num(p, DEFAULT_PROBABILITY.get(st, 10)) / 100)
    closed = out["won_count"] + out["lost_count"]
    out["win_rate"] = round(100 * out["won_count"] / closed) if closed else None
    out["open_pipeline"] = round(out["open_pipeline"], 2)
    out["weighted_forecast"] = round(out["weighted_forecast"], 2)
    out["won_amount"] = round(out["won_amount"], 2)
    return out
