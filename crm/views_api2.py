"""API for phases 6-8: activities & email, marketing, import / duplicates, reports, dashboards, integrations, AI."""
import json
from typing import Literal
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, Field

from accounts.http import api, authenticate, client_ip, parse
from core.errors import ApiError
from core.ratelimit import rate_limit
from core.tenancy import resolve_tenant, tenant_tx

from . import activities, ai, analytics, dataio, integrations, marketing, performance
from . import service as s
from .views_api import ActiveIn, ok


# ------------------------------------------------------------------ activities
@require_http_methods(["GET"])
@api
def agenda(request):
    return ok(activities.agenda(authenticate(request)))


@require_http_methods(["GET"])
@api
def calendar(request):
    c = authenticate(request)
    return ok(activities.calendar(c, request.GET.get("from", ""), request.GET.get("to", ""), request.GET.get("scope", "mine")))


@require_http_methods(["POST"])
@api
def task_complete(request, record_id):
    return ok(activities.complete_task(authenticate(request), record_id, ip=client_ip(request)))


@require_http_methods(["GET"])
@api
def record_activities(request, api_name, record_id):
    return ok(activities.related(authenticate(request), api_name, record_id))


class EmailIn(BaseModel):
    to: str = Field(max_length=255, pattern=r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(default="", max_length=20000)
    related_object: str | None = None
    related_id: UUID | None = None


@require_http_methods(["POST"])
@api
def email_send(request):
    c = authenticate(request)
    b = parse(request, EmailIn)
    return ok(activities.send_email(c, to=str(b.to), subject=b.subject, body=b.body, related_object=b.related_object, related_id=b.related_id,
                                    ip=client_ip(request)), 201)


@require_http_methods(["GET", "POST"])
@api
def inbound_token(request):
    c = authenticate(request)
    s._need_setup(c)
    if request.method == "POST":
        return ok({"token": activities.new_inbound_token(c, ip=client_ip(request)), "path": f"/api/v1/email/inbound/{_slug(c)}"})
    with tenant_tx(c.tenant_id):
        return ok({"set": activities.inbound_token_set(c.tenant_id), "path": f"/api/v1/email/inbound/{_slug(c)}"})


def _slug(c):
    from core.models import Tenant
    with tenant_tx(c.tenant_id):
        return Tenant.objects.get(id=c.tenant_id).slug


@csrf_exempt
@require_http_methods(["POST"])
@api
def email_inbound(request, slug):
    """Mail gateway / forwarding rule -> CRM. Body: JSON {from,to,subject,body} or {raw: "<RFC822 text>"}. Header X-Inbound-Token."""
    allowed, wait = rate_limit(f"inbound:{client_ip(request)}", 60, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", f"Too many requests. Try again in {wait}s.")
    t = resolve_tenant(slug)
    token = request.headers.get("X-Inbound-Token", "")
    if not t:
        raise ApiError(401, "unauthenticated", "Invalid token.")
    with tenant_tx(t["id"]):
        if not activities.check_inbound_token(t["id"], token):
            raise ApiError(401, "unauthenticated", "Invalid token.")
        try:
            data = json.loads(request.body or b"{}")
        except ValueError:
            raise ApiError(400, "bad_json", "Request body must be JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "Request body must be a JSON object.")
        if data.get("raw"):
            msg = activities.parse_raw(str(data["raw"]).encode())
        else:
            msg = dict(from_address=str(data.get("from", "")), to_address=str(data.get("to", "")), subject=str(data.get("subject", "")), body=str(data.get("body", "")))
        return ok({"id": activities.ingest(t["id"], **msg)}, 201)


# ------------------------------------------------------------------ marketing
class MembersIn(BaseModel):
    lead_ids: list[UUID] = []
    contact_ids: list[UUID] = []
    status: Literal["Sent", "Responded", "Converted"] = "Sent"


@require_http_methods(["POST"])
@api
def campaign_members(request, record_id):
    c = authenticate(request)
    b = parse(request, MembersIn)
    return ok(marketing.add_members(c, record_id, lead_ids=b.lead_ids, contact_ids=b.contact_ids, status=b.status, ip=client_ip(request)), 201)


@require_http_methods(["GET"])
@api
def campaign_summary(request, record_id):
    return ok(marketing.summary(authenticate(request), record_id))


# ------------------------------------------------------------------ import / duplicates
class CsvIn(BaseModel):
    csv: str = Field(max_length=3_000_000)


class ImportIn(CsvIn):
    mapping: dict[str, str] = {}
    dry_run: bool = True
    dedupe: Literal["create", "skip", "update"] = "create"
    dedupe_field: str = ""


@require_http_methods(["POST"])
@api
def import_preview(request, api_name):
    authenticate(request)
    return ok(dataio.csv_headers(parse(request, CsvIn).csv))


@require_http_methods(["POST"])
@api
def import_run(request, api_name):
    c = authenticate(request)
    b = parse(request, ImportIn)
    return ok(dataio.import_csv(c, api_name, b.csv, b.mapping, dry_run=b.dry_run, dedupe=b.dedupe, dedupe_field=b.dedupe_field, ip=client_ip(request)))


@require_http_methods(["GET"])
@api
def duplicates(request, api_name):
    return ok(dataio.find_duplicates(authenticate(request), api_name))


class MergeIn(BaseModel):
    master_id: UUID
    duplicate_ids: list[UUID] = Field(min_length=1, max_length=20)


@require_http_methods(["POST"])
@api
def merge(request, api_name):
    c = authenticate(request)
    b = parse(request, MergeIn)
    return ok(dataio.merge(c, api_name, b.master_id, b.duplicate_ids, ip=client_ip(request)))


# ------------------------------------------------------------------ reports / dashboards
class CondIn(BaseModel):
    field: str
    op: str
    value: str = ""


class ReportIn(BaseModel):
    object: str
    name: str = Field(min_length=1, max_length=120)
    columns: list[str] = []
    filters: list[CondIn] = []
    group_by: str = ""
    agg_op: str = "count"
    agg_field: str = ""
    chart: str = "table"


@require_http_methods(["GET", "POST"])
@api
def reports(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"reports": analytics.list_reports(c)})
    b = parse(request, ReportIn)
    return ok(analytics.create_report(c, object=b.object, name=b.name, columns=b.columns, filters=[x.model_dump() for x in b.filters], group_by=b.group_by,
                                      agg_op=b.agg_op, agg_field=b.agg_field, chart=b.chart, ip=client_ip(request)), 201)


@require_http_methods(["DELETE"])
@api
def report_item(request, report_id):
    analytics.delete_report(authenticate(request), report_id, ip=client_ip(request))
    return ok()


@require_http_methods(["GET"])
@api
def report_run(request, report_id):
    return ok(analytics.run_report(authenticate(request), report_id))


class WidgetIn(BaseModel):
    report_id: UUID
    title: str = ""


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    widgets: list[WidgetIn] = []


@require_http_methods(["GET", "POST"])
@api
def dashboards(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"dashboards": analytics.list_dashboards(c)})
    b = parse(request, DashboardIn)
    return ok(analytics.save_dashboard(c, name=b.name, widgets=[{"report_id": str(w.report_id), "title": w.title} for w in b.widgets], ip=client_ip(request)), 201)


@require_http_methods(["PUT", "DELETE"])
@api
def dashboard_item(request, dashboard_id):
    c = authenticate(request)
    if request.method == "DELETE":
        analytics.delete_dashboard(c, dashboard_id, ip=client_ip(request))
        return ok()
    b = parse(request, DashboardIn)
    return ok(analytics.save_dashboard(c, name=b.name, dashboard_id=dashboard_id, widgets=[{"report_id": str(w.report_id), "title": w.title} for w in b.widgets], ip=client_ip(request)))


# ------------------------------------------------------------------ integrations
class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    user_id: UUID
    scope: Literal["read", "write"] = "read"


@require_http_methods(["GET", "POST"])
@api
def api_keys(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"keys": integrations.list_keys(c)})
    b = parse(request, KeyIn)
    return ok(integrations.create_key(c, name=b.name, user_id=b.user_id, scope=b.scope, ip=client_ip(request)), 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def api_key_item(request, key_id):
    c = authenticate(request)
    if request.method == "DELETE":
        integrations.delete_key(c, key_id, ip=client_ip(request))
        return ok()
    return ok(integrations.set_key_active(c, key_id, parse(request, ActiveIn).active, ip=client_ip(request)))


class HookIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(max_length=500)
    events: list[str] = []
    object: str = ""


@require_http_methods(["GET", "POST"])
@api
def webhooks(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"webhooks": integrations.list_hooks(c), "events": integrations.EVENTS})
    b = parse(request, HookIn)
    return ok(integrations.create_hook(c, name=b.name, url=b.url, events=b.events, object=b.object, ip=client_ip(request)), 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def webhook_item(request, hook_id):
    c = authenticate(request)
    if request.method == "DELETE":
        integrations.delete_hook(c, hook_id, ip=client_ip(request))
        return ok()
    return ok(integrations.set_hook_active(c, hook_id, parse(request, ActiveIn).active, ip=client_ip(request)))


@require_http_methods(["POST"])
@api
def webhook_test(request, hook_id):
    return ok(integrations.send_test(authenticate(request), hook_id))


@require_http_methods(["POST"])
@api
def webhook_deliver_now(request):
    c = authenticate(request)
    s._need_setup(c)
    return ok(integrations.deliver_pending(c.tenant_id))


@require_http_methods(["GET"])
@api
def webhook_deliveries(request):
    return ok({"deliveries": integrations.list_deliveries(authenticate(request))})


# ------------------------------------------------------------------ AI assist
class AiIn(BaseModel):
    object: str
    record_id: UUID
    task: Literal["summarize", "draft_email", "next_step"]


@require_http_methods(["POST"])
@api
def ai_assist(request):
    c = authenticate(request)
    allowed, wait = rate_limit(f"ai:{c.user_id}", 20, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", f"Too many requests. Try again in {wait}s.")
    b = parse(request, AiIn)
    return ok(ai.assist(c, b.object, b.record_id, b.task))


# ------------------------------------------------------------------ public API (Bearer key)
def _key_ctx(request, write=False):
    allowed, wait = rate_limit(f"pubapi:{client_ip(request)}", 300, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", f"Too many requests. Try again in {wait}s.")
    r = integrations.context_for_key(request.headers.get("Authorization", ""))
    if not r:
        raise ApiError(401, "unauthenticated", "Missing or invalid API key.")
    ctx, scope = r
    if write and scope != "write":
        raise ApiError(403, "forbidden", "This key is read-only.")
    return ctx


@csrf_exempt
@require_http_methods(["GET", "POST"])
@api
def public_records(request, api_name):
    if request.method == "GET":
        c = _key_ctx(request)
        g = request.GET
        filters = {k[2:]: v for k, v in g.items() if k.startswith("f_")}
        try:
            page, size = int(g.get("page", 1)), int(g.get("page_size", 25))
        except ValueError:
            raise ApiError(422, "validation", "page and page_size must be numbers.")
        return ok(s.list_records(c, api_name, q=g.get("q", ""), sort=g.get("sort", "created_at"), direction=g.get("dir", "desc"), page=page, page_size=size, filters=filters))
    c = _key_ctx(request, write=True)
    b = parse(request, _RecIn)
    return ok(s.create_record(c, api_name, b.data, ip=client_ip(request)), 201)


class _RecIn(BaseModel):
    data: dict = {}


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
@api
def public_record(request, api_name, record_id):
    if request.method == "GET":
        return ok(s.get_record(_key_ctx(request), api_name, record_id))
    c = _key_ctx(request, write=True)
    if request.method == "DELETE":
        s.delete_record(c, api_name, record_id, ip=client_ip(request))
        return ok()
    return ok(s.update_record(c, api_name, record_id, parse(request, _RecIn).data, ip=client_ip(request)))


# ------------------------------------------------------------------ phase 9: logistics
from . import logistics  # noqa: E402


@require_http_methods(["GET"])
@api
def logistics_overview(request):
    return ok(logistics.overview(authenticate(request)))


@require_http_methods(["POST"])
@api
def quote_convert(request, record_id):
    return ok(logistics.convert_quote(authenticate(request), record_id, ip=client_ip(request)), 201)


@require_http_methods(["GET"])
@api
def public_track(request, slug):
    """No sign-in: needs the shipment number and its secret tracking code."""
    allowed, wait = rate_limit(f"track:{client_ip(request)}", 30, 60)
    if not allowed:
        raise ApiError(429, "rate_limited", f"Too many requests. Try again in {wait}s.")
    return ok(logistics.track(slug, request.GET.get("number", ""), request.GET.get("code", "")))


# ------------------------------------------------------------------ phase 11: targets and performance
@require_http_methods(["GET"])
@api
def performance_dashboard(request):
    g = request.GET
    return ok(performance.dashboard(authenticate(request), period=g.get("period", "month"), on=g.get("on") or None, user_id=g.get("user") or None))


@require_http_methods(["GET"])
@api
def performance_trend(request):
    g = request.GET
    return ok(performance.trend(authenticate(request), metric=g.get("metric", ""), period=g.get("period", "month"), on=g.get("on") or None,
                                user_id=g.get("user") or None))


class TargetIn(BaseModel):
    user_id: UUID
    metric: str = Field(max_length=40)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    months: int = Field(default=1, ge=1, le=24)
    value: float | None = Field(default=None, ge=0, le=999_999_999_999)


@require_http_methods(["GET", "PUT"])
@api
def targets(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok(performance.target_grid(c, request.GET.get("month") or None))
    b = parse(request, TargetIn)
    return ok(performance.set_target(c, user_id=b.user_id, metric=b.metric, month=b.month, months=b.months, value=b.value, ip=client_ip(request)))
