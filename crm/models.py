"""Phase 2: metadata-driven object engine. Objects and fields are rows (not tables), record values live in JSONB.
Every table carries tenant_id and gets forced row-level security in migrations/0002_rls.py."""
from django.db import models
from django.db.models import Q

from core.models import Profile, Role, TenantModel, User

FIELD_TYPES = ["text", "longtext", "number", "currency", "percent", "date", "datetime", "checkbox", "picklist",
               "email", "phone", "url", "lookup"]
SHARING_MODELS = ["private", "public_read", "public_rw"]


class ObjectDef(TenantModel):
    api_name = models.CharField(max_length=60)
    label = models.CharField(max_length=80)
    plural_label = models.CharField(max_length=80)
    description = models.TextField(blank=True, default="")
    is_standard = models.BooleanField(default=False)
    sharing_model = models.CharField(max_length=20, default="private")  # org-wide default
    name_field = models.CharField(max_length=60, default="name")
    list_columns = models.JSONField(default=list)  # [api_name, ...]
    layout = models.JSONField(default=list)        # [{"title": "...", "fields": [api_name, ...]}]
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "object_defs"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="object_defs_tenant_id_uq"),
            models.UniqueConstraint(fields=["tenant", "api_name"], name="object_defs_api_uq"),
            models.CheckConstraint(condition=Q(sharing_model__in=SHARING_MODELS), name="object_defs_sharing_valid"),
            models.CheckConstraint(condition=Q(api_name__regex=r"^[a-z][a-z0-9_]{1,59}$"), name="object_defs_api_fmt"),
        ]


class FieldDef(TenantModel):
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    api_name = models.CharField(max_length=60)
    label = models.CharField(max_length=80)
    type = models.CharField(max_length=20)
    required = models.BooleanField(default=False)
    unique = models.BooleanField(default=False)
    help_text = models.CharField(max_length=200, blank=True, default="")
    picklist_values = models.JSONField(default=list)
    lookup_object = models.ForeignKey(ObjectDef, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    max_length = models.IntegerField(null=True, blank=True)
    is_standard = models.BooleanField(default=False)
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "field_defs"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="field_defs_tenant_id_uq"),
            models.UniqueConstraint(fields=["tenant", "object_def", "api_name"], name="field_defs_api_uq"),
            models.CheckConstraint(condition=Q(type__in=FIELD_TYPES), name="field_defs_type_valid"),
            models.CheckConstraint(condition=Q(api_name__regex=r"^[a-z][a-z0-9_]{0,59}$"), name="field_defs_api_fmt"),
        ]


class ObjectPermission(TenantModel):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="+")
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    can_read = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_edit = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)
    view_all = models.BooleanField(default=False)
    modify_all = models.BooleanField(default=False)

    class Meta:
        db_table = "object_permissions"
        constraints = [models.UniqueConstraint(fields=["tenant", "profile", "object_def"], name="object_perm_uq")]


class FieldPermission(TenantModel):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="+")
    field = models.ForeignKey(FieldDef, on_delete=models.CASCADE, related_name="+")
    can_read = models.BooleanField(default=True)
    can_edit = models.BooleanField(default=True)

    class Meta:
        db_table = "field_permissions"
        constraints = [models.UniqueConstraint(fields=["tenant", "profile", "field"], name="field_perm_uq")]


class Record(TenantModel):
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255, blank=True, default="")
    data = models.JSONField(default=dict)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "records"
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="records_tenant_id_uq")]
        indexes = [models.Index(fields=["tenant", "object_def", "-created_at"], name="records_obj_time"),
                   models.Index(fields=["tenant", "owner"], name="records_owner")]


class RecordShare(TenantModel):
    record = models.ForeignKey(Record, on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    access = models.CharField(max_length=10, default="read")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "record_shares"
        constraints = [
            models.CheckConstraint(condition=Q(access__in=["read", "edit"]), name="record_shares_access_valid"),
            models.CheckConstraint(condition=(Q(user__isnull=False) & Q(role__isnull=True)) | (Q(user__isnull=True) & Q(role__isnull=False)),
                                   name="record_shares_one_target"),
        ]


class SharingRule(TenantModel):
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    criteria_field = models.CharField(max_length=60)
    criteria_op = models.CharField(max_length=5, default="eq")  # eq | neq
    criteria_value = models.CharField(max_length=200)
    share_with_role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="+")
    access = models.CharField(max_length=10, default="read")

    class Meta:
        db_table = "sharing_rules"
        constraints = [
            models.CheckConstraint(condition=Q(access__in=["read", "edit"]), name="sharing_rules_access_valid"),
            models.CheckConstraint(condition=Q(criteria_op__in=["eq", "neq"]), name="sharing_rules_op_valid"),
        ]


# ---------------------------------------------------------------- phase 5: automation
RULE_KINDS = ["validation", "flow"]
RULE_TRIGGERS = ["create", "update", "create_update"]
APPROVAL_STATUS = ["pending", "approved", "rejected"]


class AutomationRule(TenantModel):
    """kind=validation: blocks a save with `error_message` when ALL conditions are true.
    kind=flow: after a save that matches the trigger and conditions, runs `actions` in order."""
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=12)
    name = models.CharField(max_length=120)
    active = models.BooleanField(default=True)
    trigger = models.CharField(max_length=14, default="create_update")
    conditions = models.JSONField(default=list)   # [{"field","op","value"}]
    actions = models.JSONField(default=list)      # flows: [{"type", ...}]
    error_message = models.CharField(max_length=300, blank=True, default="")
    error_field = models.CharField(max_length=60, blank=True, default="")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "automation_rules"
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=RULE_KINDS), name="automation_rules_kind_valid"),
            models.CheckConstraint(condition=Q(trigger__in=RULE_TRIGGERS), name="automation_rules_trigger_valid"),
        ]


class ApprovalProcess(TenantModel):
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    active = models.BooleanField(default=True)
    conditions = models.JSONField(default=list)    # entry criteria (all must match; empty = always)
    approver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    on_approve = models.JSONField(default=list)    # [{"field","value"}]
    on_reject = models.JSONField(default=list)
    lock_record = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "approval_processes"
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="approval_processes_tenant_id_uq")]


class ApprovalRequest(TenantModel):
    process = models.ForeignKey(ApprovalProcess, on_delete=models.CASCADE, related_name="+")
    record = models.ForeignKey(Record, on_delete=models.CASCADE, related_name="+")
    requested_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    approver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=10, default="pending")
    submit_comment = models.CharField(max_length=500, blank=True, default="")
    decision_comment = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "approval_requests"
        constraints = [models.CheckConstraint(condition=Q(status__in=APPROVAL_STATUS), name="approval_requests_status_valid")]
        indexes = [models.Index(fields=["tenant", "approver", "status"], name="approval_req_approver"),
                   models.Index(fields=["tenant", "record"], name="approval_req_record")]


class AutomationLog(TenantModel):
    rule = models.ForeignKey(AutomationRule, null=True, on_delete=models.SET_NULL, related_name="+")
    rule_name = models.CharField(max_length=120)
    record_id = models.UUIDField(null=True)
    status = models.CharField(max_length=10)   # ok | error
    detail = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "automation_log"
        indexes = [models.Index(fields=["tenant", "-created_at"], name="automation_log_time")]


# ---------------------------------------------------------------- phase 8: analytics & integration
CHARTS = ["table", "bar", "metric"]
AGG_OPS = ["count", "sum", "avg", "max", "min"]


class Report(TenantModel):
    """A saved question about one object: filters -> optional grouping -> count/sum/avg/min/max."""
    object_def = models.ForeignKey(ObjectDef, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    columns = models.JSONField(default=list)       # field api names shown in the detail table
    filters = models.JSONField(default=list)       # [{"field","op","value"}]
    group_by = models.CharField(max_length=60, blank=True, default="")
    agg_op = models.CharField(max_length=5, default="count")
    agg_field = models.CharField(max_length=60, blank=True, default="")
    chart = models.CharField(max_length=10, default="table")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reports"
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="reports_tenant_id_uq"),
                       models.CheckConstraint(condition=Q(chart__in=CHARTS), name="reports_chart_valid"),
                       models.CheckConstraint(condition=Q(agg_op__in=AGG_OPS), name="reports_agg_valid")]


class Dashboard(TenantModel):
    name = models.CharField(max_length=120)
    widgets = models.JSONField(default=list)       # [{"report_id","title"}] (chart type comes from the report)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "dashboards"


class ApiKey(TenantModel):
    """Machine access. Only the SHA-256 of the secret is stored; the key is shown once at creation."""
    name = models.CharField(max_length=120)
    prefix = models.CharField(max_length=16)
    key_hash = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")  # the key acts as this user (their permissions apply)
    scope = models.CharField(max_length=5, default="read")  # read | write
    active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "api_keys"
        constraints = [models.CheckConstraint(condition=Q(scope__in=["read", "write"]), name="api_keys_scope_valid")]


class Webhook(TenantModel):
    name = models.CharField(max_length=120)
    url = models.CharField(max_length=500)
    events = models.JSONField(default=list)        # ["record.created","record.updated","record.deleted"]
    object_api = models.CharField(max_length=60, blank=True, default="")  # "" = every object
    secret = models.CharField(max_length=200)      # encrypted at rest (core.crypto), used for the HMAC signature
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "webhooks"
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="webhooks_tenant_id_uq")]


class WebhookDelivery(TenantModel):
    webhook = models.ForeignKey(Webhook, on_delete=models.CASCADE, related_name="+")
    event = models.CharField(max_length=30)
    object_api = models.CharField(max_length=60)
    record_id = models.UUIDField(null=True)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=10, default="pending")  # pending | sent | failed
    attempts = models.IntegerField(default=0)
    response_code = models.IntegerField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True, default="")
    next_attempt_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "webhook_deliveries"
        indexes = [models.Index(fields=["tenant", "status", "next_attempt_at"], name="webhook_deliv_due"),
                   models.Index(fields=["tenant", "-created_at"], name="webhook_deliv_time")]


# ---------------------------------------------------------------- phase 11: targets and performance dashboards
class Target(TenantModel):
    """A monthly target for one user and one metric (see crm/performance.py METRICS). Quarter and year targets are
    the sum of their months. A user whose role has sub-roles is measured on the whole team, others on their own work."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    metric = models.CharField(max_length=40)
    month = models.DateField()  # always the 1st of the month
    value = models.DecimalField(max_digits=18, decimal_places=2)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "targets"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "user", "metric", "month"], name="targets_uq"),
            models.CheckConstraint(condition=Q(value__gte=0), name="targets_value_positive"),
        ]
        indexes = [models.Index(fields=["tenant", "month"], name="targets_month")]
