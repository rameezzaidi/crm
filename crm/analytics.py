"""Phase 8 - reports and dashboards. A report runs over the records the VIEWER may see (so sharing, roles and
field security always apply), up to 5000 records."""
from core.audit import audit
from core.errors import ApiError

from . import access, automation, service
from .models import AGG_OPS, CHARTS, Dashboard, ObjectDef, Record, Report

MAX_RECORDS = 5000
NUMERIC = ("number", "currency", "percent")


def _check(ctx, obj, columns, filters, group_by, agg_op, agg_field, chart):
    fields = {f.api_name: f for f in service._fields(obj)}
    acc = access.field_access(ctx, list(fields.values()))

    def need(name, label):
        if name != "name" and (name not in fields or not acc[name][0]):
            raise ApiError(422, "validation", f"Unknown or hidden field: {name}", fields={label: "Unknown field."})
    cols = [c for c in (columns or []) if c]
    for c in cols:
        need(c, "columns")
    conds = automation._check_conditions(obj, filters)
    if group_by:
        need(group_by, "group_by")
    if agg_op not in AGG_OPS:
        raise ApiError(422, "validation", "Unknown calculation.", fields={"agg_op": "Invalid."})
    if agg_op != "count":
        if agg_field not in fields or fields[agg_field].type not in NUMERIC:
            raise ApiError(422, "validation", "Choose a number field to calculate on.", fields={"agg_field": "Choose a number field."})
        need(agg_field, "agg_field")
    if chart not in CHARTS:
        raise ApiError(422, "validation", "Unknown chart.", fields={"chart": "Invalid."})
    if chart == "bar" and not group_by:
        raise ApiError(422, "validation", "A bar chart needs a grouping field.", fields={"group_by": "Required."})
    return cols, conds


def rep_json(r, obj_api=None):
    return {"id": str(r.id), "name": r.name, "object": obj_api or ObjectDef.objects.get(id=r.object_def_id).api_name, "columns": r.columns,
            "filters": r.filters, "group_by": r.group_by, "agg_op": r.agg_op, "agg_field": r.agg_field, "chart": r.chart,
            "created_by": str(r.created_by_id) if r.created_by_id else None, "created_at": r.created_at.isoformat()}


@service.tx
def list_reports(ctx):
    objs = {o.id: o.api_name for o in ObjectDef.objects.all()}
    out = []
    for r in Report.objects.order_by("name"):
        o = ObjectDef.objects.get(id=r.object_def_id)
        if access.object_perm(ctx, o).read:
            out.append(rep_json(r, objs[r.object_def_id]))
    return out


@service.tx
def create_report(ctx, *, object, name, columns=(), filters=(), group_by="", agg_op="count", agg_field="", chart="table", ip=None):
    o = service._obj(object)
    if not access.object_perm(ctx, o).read:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    if not name.strip():
        raise ApiError(422, "validation", "Give the report a name.", fields={"name": "Required."})
    cols, conds = _check(ctx, o, columns, filters, group_by, agg_op, agg_field, chart)
    r = Report.objects.create(tenant_id=ctx.tenant_id, object_def_id=o.id, name=name.strip()[:120], columns=cols, filters=conds,
                              group_by=group_by, agg_op=agg_op, agg_field=agg_field if agg_op != "count" else "", chart=chart, created_by_id=ctx.user_id)
    audit(ctx.tenant_id, "report.create", actor=ctx.user_id, detail={"name": r.name}, ip=ip)
    return rep_json(r, o.api_name)


def _own_or_admin(ctx, created_by_id):
    if not (ctx.can("manage_setup") or str(created_by_id) == ctx.user_id):
        raise ApiError(403, "forbidden", "Only the author or an administrator can change this.")


@service.tx
def delete_report(ctx, report_id, ip=None):
    r = Report.objects.filter(id=report_id).first()
    if not r:
        raise ApiError(404, "not_found", "Report not found.")
    _own_or_admin(ctx, r.created_by_id)
    for d in Dashboard.objects.all():
        d.widgets = [w for w in d.widgets if w.get("report_id") != str(r.id)]
        d.save(update_fields=["widgets"])
    r.delete()
    audit(ctx.tenant_id, "report.delete", actor=ctx.user_id, detail={"name": r.name}, ip=ip)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@service.tx
def run_report(ctx, report_id, detail_limit=200):
    r = Report.objects.filter(id=report_id).first()
    if not r:
        raise ApiError(404, "not_found", "Report not found.")
    o = ObjectDef.objects.get(id=r.object_def_id)
    q = access.visible_q(ctx, o, "read")
    if q is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    fields = {f.api_name: f for f in service._fields(o)}
    acc = access.field_access(ctx, list(fields.values()))
    qs = Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(q).order_by("-created_at")
    recs = list(qs[: MAX_RECORDS + 1])
    truncated = len(recs) > MAX_RECORDS
    recs = recs[:MAX_RECORDS]
    rows = [x for x in recs if automation.matches(r.filters, {**(x.data or {}), "name": x.name})]

    def val(x, f):
        return x.name if f == "name" else (x.data or {}).get(f)

    def agg(items):
        if r.agg_op == "count":
            return float(len(items))
        nums = [n for n in (_num(val(x, r.agg_field)) for x in items) if n is not None]
        if not nums:
            return 0.0
        return {"sum": sum(nums), "avg": sum(nums) / len(nums), "max": max(nums), "min": min(nums)}[r.agg_op]

    groups = []
    if r.group_by:
        gf = fields.get(r.group_by)
        bucket = {}
        for x in rows:
            k = val(x, r.group_by)
            k = "" if k is None else (str(k)[:7] if gf and gf.type in ("date", "datetime") else str(k))
            bucket.setdefault(k, []).append(x)
        names = {}
        if gf and gf.type == "lookup":
            names = {str(i): n for i, n in Record.objects.filter(id__in=[k for k in bucket if k]).values_list("id", "name")}
        for k, items in bucket.items():
            groups.append({"key": k, "label": names.get(k, k) or "(none)", "count": len(items), "value": round(agg(items), 2)})
        groups.sort(key=(lambda g: g["key"]) if gf and gf.type in ("date", "datetime") else (lambda g: -g["value"]))
    cols = r.columns or [c for c in o.list_columns if c in fields][:6] or ["name"]
    meta = [{"api_name": c, "label": "Name" if c == "name" and c not in fields else fields[c].label, "type": fields[c].type if c in fields else "text"}
            for c in cols if c == "name" or (c in fields and acc[c][0])]
    lookups = {}
    for c in meta:
        if c["type"] == "lookup":
            ids = {(x.data or {}).get(c["api_name"]) for x in rows[:detail_limit]} - {None, ""}
            lookups[c["api_name"]] = {str(i): n for i, n in Record.objects.filter(id__in=list(ids)).values_list("id", "name")}
    detail = []
    for x in rows[:detail_limit]:
        d = {}
        for c in meta:
            v = val(x, c["api_name"])
            d[c["api_name"]] = lookups.get(c["api_name"], {}).get(str(v), v) if c["type"] == "lookup" else v
        detail.append({"id": str(x.id), "values": d})
    return {"report": rep_json(r, o.api_name), "count": len(rows), "value": round(agg(rows), 2), "groups": groups, "columns": meta,
            "rows": detail, "truncated": truncated}


# ------------------------------------------------------------------ dashboards
def dash_json(d):
    return {"id": str(d.id), "name": d.name, "widgets": d.widgets, "created_by": str(d.created_by_id) if d.created_by_id else None}


@service.tx
def list_dashboards(ctx):
    return [dash_json(d) for d in Dashboard.objects.order_by("name")]


@service.tx
def save_dashboard(ctx, *, name, widgets, dashboard_id=None, ip=None):
    if not name.strip():
        raise ApiError(422, "validation", "Give the dashboard a name.", fields={"name": "Required."})
    if len(widgets) > 12:
        raise ApiError(422, "validation", "A dashboard holds at most 12 widgets.", fields={"widgets": "Too many."})
    clean = []
    for w in widgets:
        rep = Report.objects.filter(id=w.get("report_id")).first()
        if not rep:
            raise ApiError(422, "validation", "A widget points to a report that does not exist.", fields={"widgets": "Unknown report."})
        clean.append({"report_id": str(rep.id), "title": str(w.get("title") or rep.name)[:120]})
    if dashboard_id:
        d = Dashboard.objects.filter(id=dashboard_id).first()
        if not d:
            raise ApiError(404, "not_found", "Dashboard not found.")
        _own_or_admin(ctx, d.created_by_id)
        d.name, d.widgets = name.strip()[:120], clean
        d.save()
    else:
        d = Dashboard.objects.create(tenant_id=ctx.tenant_id, name=name.strip()[:120], widgets=clean, created_by_id=ctx.user_id)
    audit(ctx.tenant_id, "dashboard.save", actor=ctx.user_id, detail={"name": d.name}, ip=ip)
    return dash_json(d)


@service.tx
def delete_dashboard(ctx, dashboard_id, ip=None):
    d = Dashboard.objects.filter(id=dashboard_id).first()
    if not d:
        raise ApiError(404, "not_found", "Dashboard not found.")
    _own_or_admin(ctx, d.created_by_id)
    d.delete()
    audit(ctx.tenant_id, "dashboard.delete", actor=ctx.user_id, detail={"name": d.name}, ip=ip)
