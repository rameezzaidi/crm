from typing import Literal
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, Field

from accounts.http import api, authenticate, client_ip, parse
from core.errors import ApiError

from . import automation, sales, support
from . import service as s

FieldType = Literal["text", "longtext", "number", "currency", "percent", "date", "datetime", "checkbox", "picklist", "email", "phone", "url", "lookup"]


def ok(data=None, status=200):
    return JsonResponse(data if data is not None else {"ok": True}, status=status)


class ObjectIn(BaseModel):
    api_name: str = Field(min_length=2, max_length=60)
    label: str = Field(min_length=1, max_length=80)
    plural_label: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    sharing_model: Literal["private", "public_read", "public_rw"] = "private"


class ObjectPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    plural_label: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    sharing_model: Literal["private", "public_read", "public_rw"] | None = None
    list_columns: list[str] | None = None
    layout: list[dict] | None = None


class FieldIn(BaseModel):
    api_name: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=80)
    type: FieldType
    required: bool = False
    unique: bool = False
    help_text: str = Field(default="", max_length=200)
    picklist_values: list[str] = []
    lookup_object: str | None = None
    max_length: int | None = Field(default=None, ge=1, le=5000)


class FieldPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    required: bool | None = None
    unique: bool | None = None
    help_text: str | None = Field(default=None, max_length=200)
    picklist_values: list[str] | None = None
    max_length: int | None = Field(default=None, ge=1, le=5000)


class RecordIn(BaseModel):
    data: dict = {}
    owner_id: UUID | None = None


class RecordPatch(BaseModel):
    data: dict


class OwnerIn(BaseModel):
    owner_id: UUID


class ShareIn(BaseModel):
    user_id: UUID | None = None
    role_id: UUID | None = None
    access: Literal["read", "edit"] = "read"


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: UUID | None = None


class RolePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: UUID | None = None
    set_parent: bool = False


class UserRoleIn(BaseModel):
    role_id: UUID | None = None


class ObjPermIn(BaseModel):
    read: bool | None = None
    create: bool | None = None
    edit: bool | None = None
    delete: bool | None = None
    view_all: bool | None = None
    modify_all: bool | None = None


class FieldPermIn(BaseModel):
    can_read: bool
    can_edit: bool


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    object: str
    criteria_field: str
    criteria_op: Literal["eq", "neq"] = "eq"
    criteria_value: str = Field(max_length=200)
    role_id: UUID
    access: Literal["read", "edit"] = "read"


@require_http_methods(["GET", "POST"])
@api
def objects(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"objects": s.list_objects(c)})
    b = parse(request, ObjectIn)
    return ok(s.create_object(c, api_name=b.api_name, label=b.label, plural_label=b.plural_label, description=b.description,
                              sharing_model=b.sharing_model, ip=client_ip(request)), 201)


@require_http_methods(["GET", "PATCH"])
@api
def object_item(request, api_name):
    c = authenticate(request)
    if request.method == "GET":
        return ok(s.object_meta(c, api_name))
    b = parse(request, ObjectPatch)
    s.update_object(c, api_name, ip=client_ip(request), **b.model_dump())
    return ok(s.object_meta(c, api_name))


@require_http_methods(["POST"])
@api
def fields(request, api_name):
    c = authenticate(request)
    b = parse(request, FieldIn)
    return ok(s.create_field(c, api_name, field_api=b.api_name, label=b.label, type=b.type, required=b.required, unique=b.unique,
                             help_text=b.help_text, picklist_values=b.picklist_values, lookup_object=b.lookup_object,
                             max_length=b.max_length, ip=client_ip(request)), 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def field_item(request, api_name, field_id: UUID):
    c = authenticate(request)
    if request.method == "DELETE":
        s.delete_field(c, api_name, field_id, ip=client_ip(request))
        return ok()
    b = parse(request, FieldPatch)
    return ok(s.update_field(c, api_name, field_id, ip=client_ip(request), **b.model_dump()))


@require_http_methods(["GET", "POST"])
@api
def records(request, api_name):
    c = authenticate(request)
    if request.method == "POST":
        b = parse(request, RecordIn)
        return ok(s.create_record(c, api_name, b.data, owner_id=b.owner_id, ip=client_ip(request)), 201)
    g = request.GET
    filters = {k[2:]: v for k, v in g.items() if k.startswith("f_")}
    return ok(s.list_records(c, api_name, q=g.get("q", "")[:100], sort=g.get("sort", "created_at"),
                             direction="asc" if g.get("dir") == "asc" else "desc",
                             page=int(g["page"]) if g.get("page", "").isdigit() else 1,
                             page_size=int(g["page_size"]) if g.get("page_size", "").isdigit() else 25, filters=filters))


@require_http_methods(["GET"])
@api
def lookup(request, api_name):
    c = authenticate(request)
    return ok({"items": s.lookup_search(c, api_name, request.GET.get("q", "")[:100])})


@require_http_methods(["GET", "PATCH", "DELETE"])
@api
def record_item(request, api_name, record_id: UUID):
    c = authenticate(request)
    if request.method == "GET":
        return ok(s.get_record(c, api_name, record_id))
    if request.method == "DELETE":
        s.delete_record(c, api_name, record_id, ip=client_ip(request))
        return ok()
    b = parse(request, RecordPatch)
    return ok(s.update_record(c, api_name, record_id, b.data, ip=client_ip(request)))


@require_http_methods(["POST"])
@api
def record_owner(request, api_name, record_id: UUID):
    c = authenticate(request)
    b = parse(request, OwnerIn)
    return ok(s.change_owner(c, api_name, record_id, b.owner_id, ip=client_ip(request)))


@require_http_methods(["GET", "POST"])
@api
def shares(request, api_name, record_id: UUID):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"shares": s.list_shares(c, api_name, record_id)})
    b = parse(request, ShareIn)
    return ok({"id": s.add_share(c, api_name, record_id, user_id=b.user_id, role_id=b.role_id, access_level=b.access, ip=client_ip(request))}, 201)


@require_http_methods(["DELETE"])
@api
def share_item(request, api_name, record_id: UUID, share_id: UUID):
    c = authenticate(request)
    s.remove_share(c, api_name, record_id, share_id, ip=client_ip(request))
    return ok()


@require_http_methods(["GET", "POST"])
@api
def roles(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"roles": s.list_roles(c)})
    b = parse(request, RoleIn)
    return ok({"id": s.create_role(c, b.name, b.parent_id, ip=client_ip(request))}, 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def role_item(request, role_id: UUID):
    c = authenticate(request)
    if request.method == "DELETE":
        s.delete_role(c, role_id, ip=client_ip(request))
        return ok()
    b = parse(request, RolePatch)
    s.update_role(c, role_id, name=b.name, parent_id=b.parent_id if b.set_parent else "__keep__", ip=client_ip(request))
    return ok()


@require_http_methods(["PUT"])
@api
def user_role(request, user_id: UUID):
    c = authenticate(request)
    b = parse(request, UserRoleIn)
    s.assign_user_role(c, user_id, b.role_id, ip=client_ip(request))
    return ok()


@require_http_methods(["GET"])
@api
def profile_permissions(request, profile_id: UUID):
    c = authenticate(request)
    return ok(s.get_profile_permissions(c, profile_id))


@require_http_methods(["PUT"])
@api
def object_permission(request, profile_id: UUID, api_name):
    c = authenticate(request)
    b = parse(request, ObjPermIn)
    s.set_object_permission(c, profile_id, api_name, ip=client_ip(request), **b.model_dump())
    return ok()


@require_http_methods(["PUT"])
@api
def field_permission(request, profile_id: UUID, field_id: UUID):
    c = authenticate(request)
    b = parse(request, FieldPermIn)
    s.set_field_permission(c, profile_id, field_id, can_read=b.can_read, can_edit=b.can_edit, ip=client_ip(request))
    return ok()


@require_http_methods(["GET", "POST"])
@api
def sharing_rules(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"rules": s.list_sharing_rules(c)})
    b = parse(request, RuleIn)
    return ok({"id": s.create_sharing_rule(c, name=b.name, object_api=b.object, criteria_field=b.criteria_field, criteria_op=b.criteria_op,
                                           criteria_value=b.criteria_value, role_id=b.role_id, access_level=b.access, ip=client_ip(request))}, 201)


@require_http_methods(["DELETE"])
@api
def sharing_rule_item(request, rule_id: UUID):
    c = authenticate(request)
    s.delete_sharing_rule(c, rule_id, ip=client_ip(request))
    return ok()


@require_http_methods(["GET"])
@api
def users_directory(request):
    """Names for owner/share pickers. Any signed-in user may see colleagues' names."""
    c = authenticate(request)
    from core.models import User
    from core.tenancy import tenant_tx
    with tenant_tx(c.tenant_id):
        return ok({"users": [{"id": str(u.id), "name": u.full_name} for u in User.objects.filter(status="active").order_by("full_name")]})


class RequireMfaIn(BaseModel):
    require_mfa: bool


@require_http_methods(["PUT"])
@api
def profile_require_mfa(request, profile_id: UUID):
    c = authenticate(request)
    b = parse(request, RequireMfaIn)
    s.set_profile_require_mfa(c, profile_id, b.require_mfa, ip=client_ip(request))
    return ok()


class StageIn(BaseModel):
    stage: str = Field(max_length=40)


class ConvertIn(BaseModel):
    create_opportunity: bool = True
    opportunity_name: str = Field(default="", max_length=255)


@require_http_methods(["GET"])
@api
def sales_pipeline(request):
    return ok(sales.pipeline(authenticate(request)))


@require_http_methods(["GET"])
@api
def sales_summary(request):
    return ok(sales.summary(authenticate(request)))


@require_http_methods(["POST"])
@api
def opportunity_stage(request, record_id):
    c = authenticate(request)
    b = parse(request, StageIn)
    return ok(sales.move_stage(c, record_id, b.stage, ip=client_ip(request)))


@require_http_methods(["POST"])
@api
def lead_convert(request, record_id):
    c = authenticate(request)
    b = parse(request, ConvertIn)
    return ok(sales.convert_lead(c, record_id, create_opportunity=b.create_opportunity, opportunity_name=b.opportunity_name,
                                 ip=client_ip(request)), 201)


class CaseStatusIn(BaseModel):
    status: str = Field(max_length=40)
    resolution: str = Field(default="", max_length=5000)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    public: bool = False


@require_http_methods(["GET"])
@api
def service_console(request):
    return ok(support.console(authenticate(request)))


@require_http_methods(["POST"])
@api
def case_status(request, record_id):
    c = authenticate(request)
    b = parse(request, CaseStatusIn)
    return ok(support.set_status(c, record_id, b.status, resolution=b.resolution, ip=client_ip(request)))


@require_http_methods(["POST"])
@api
def case_comment(request, record_id):
    c = authenticate(request)
    b = parse(request, CommentIn)
    return ok(support.add_comment(c, record_id, b.body, public=b.public, ip=client_ip(request)), 201)


class CondIn(BaseModel):
    field: str = Field(max_length=60)
    op: Literal["eq", "neq", "empty", "not_empty", "gt", "lt", "contains"]
    value: str = Field(default="", max_length=200)


class RuleCreateIn(BaseModel):
    object: str
    kind: Literal["validation", "flow"]
    name: str = Field(min_length=1, max_length=120)
    trigger: Literal["create", "update", "create_update"] = "create_update"
    conditions: list[CondIn] = []
    actions: list[dict] = []
    error_message: str = Field(default="", max_length=300)
    error_field: str = Field(default="", max_length=60)
    active: bool = True


class ActiveIn(BaseModel):
    active: bool


class PairIn(BaseModel):
    field: str = Field(max_length=60)
    value: str = Field(default="", max_length=500)


class ProcessIn(BaseModel):
    object: str
    name: str = Field(min_length=1, max_length=120)
    approver_id: UUID
    conditions: list[CondIn] = []
    on_approve: list[PairIn] = []
    on_reject: list[PairIn] = []
    lock_record: bool = True


class SubmitIn(BaseModel):
    process_id: UUID | None = None
    comment: str = Field(default="", max_length=500)


class DecideIn(BaseModel):
    approve: bool
    comment: str = Field(default="", max_length=500)


@require_http_methods(["GET", "POST"])
@api
def automation_rules(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"rules": automation.list_rules(c, request.GET.get("kind") or None)})
    b = parse(request, RuleCreateIn)
    return ok(automation.create_rule(c, object=b.object, kind=b.kind, name=b.name, trigger=b.trigger, conditions=[x.model_dump() for x in b.conditions],
                                     actions=b.actions, error_message=b.error_message, error_field=b.error_field, active=b.active, ip=client_ip(request)), 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def automation_rule_item(request, rule_id):
    c = authenticate(request)
    if request.method == "DELETE":
        automation.delete_rule(c, rule_id, ip=client_ip(request))
        return ok()
    return ok(automation.set_rule_active(c, rule_id, parse(request, ActiveIn).active, ip=client_ip(request)))


@require_http_methods(["GET"])
@api
def automation_log(request):
    return ok({"entries": automation.list_log(authenticate(request))})


@require_http_methods(["GET", "POST"])
@api
def approval_processes(request):
    c = authenticate(request)
    if request.method == "GET":
        return ok({"processes": automation.list_processes(c)})
    b = parse(request, ProcessIn)
    return ok(automation.create_process(c, object=b.object, name=b.name, approver_id=b.approver_id, conditions=[x.model_dump() for x in b.conditions],
                                        on_approve=[x.model_dump() for x in b.on_approve], on_reject=[x.model_dump() for x in b.on_reject],
                                        lock_record=b.lock_record, ip=client_ip(request)), 201)


@require_http_methods(["PATCH", "DELETE"])
@api
def approval_process_item(request, process_id):
    c = authenticate(request)
    if request.method == "DELETE":
        automation.delete_process(c, process_id, ip=client_ip(request))
        return ok()
    return ok(automation.set_process_active(c, process_id, parse(request, ActiveIn).active, ip=client_ip(request)))


@require_http_methods(["GET"])
@api
def approvals_list(request):
    scope = request.GET.get("scope", "mine")
    return ok({"requests": automation.list_requests(authenticate(request), scope if scope in ("mine", "submitted", "all") else "mine")})


@require_http_methods(["POST"])
@api
def approval_decide(request, request_id):
    c = authenticate(request)
    b = parse(request, DecideIn)
    return ok(automation.decide(c, request_id, b.approve, b.comment, ip=client_ip(request)))


@require_http_methods(["GET", "POST"])
@api
def record_approvals(request, api_name, record_id):
    c = authenticate(request)
    if request.method == "GET":
        return ok(automation.record_approvals(c, api_name, record_id))
    b = parse(request, SubmitIn)
    return ok(automation.submit(c, api_name, record_id, process_id=b.process_id, comment=b.comment, ip=client_ip(request)), 201)
