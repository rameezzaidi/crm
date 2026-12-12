"""Phase 5 - automation: validation rules, record-triggered flows and approval processes.
All functions run inside the tenant transaction (via service.tx) so row-level security applies to every query."""
import contextvars
import re

from django.utils import timezone

from core.audit import audit
from core.errors import ApiError
from core.models import OutboxEmail, User

from . import access, service
from .models import ApprovalProcess, ApprovalRequest, AutomationLog, AutomationRule, FieldDef, ObjectDef, Record
from .validation import clean_record

OPS = ["eq", "neq", "empty", "not_empty", "gt", "lt", "contains"]
ACTION_TYPES = ["set_field", "assign_owner", "send_email", "create_record", "start_approval"]
MAX_CONDITIONS, MAX_ACTIONS = 8, 8
_depth = contextvars.ContextVar("automation_depth", default=0)
_MERGE = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")


# ------------------------------------------------------------------ conditions
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def matches(conditions, data) -> bool:
    """ALL conditions must hold (an empty list always matches)."""
    for c in conditions or []:
        v, want, op = data.get(c["field"]), c.get("value"), c["op"]
        empty = v is None or v == ""
        if op == "empty" and not empty:
            return False
        if op == "not_empty" and empty:
            return False
        if op in ("empty", "not_empty"):
            continue
        if op == "eq" and str(v).lower() != str(want).lower():
            return False
        if op == "neq" and str(v).lower() == str(want).lower():
            return False
        if op == "contains" and str(want).lower() not in str(v or "").lower():
            return False
        if op in ("gt", "lt"):
            a, b = _num(v), _num(want)
            if a is None or b is None:
                a, b = str(v or ""), str(want or "")
            if not (a > b if op == "gt" else a < b):
                return False
    return True


def _merge(text, rec):
    d = dict(rec.data or {})
    d.update({"name": rec.name, "id": str(rec.id)})
    return _MERGE.sub(lambda m: str(d.get(m.group(1), "")), text or "")


# ------------------------------------------------------------------ definitions (admin)
def _need_admin(ctx):
    service._need_setup(ctx)


def _fields_of(obj):
    return {f.api_name: f for f in FieldDef.objects.filter(object_def_id=obj.id)}


def _check_conditions(obj, conditions):
    fields = _fields_of(obj)
    if len(conditions or []) > MAX_CONDITIONS:
        raise ApiError(422, "validation", f"At most {MAX_CONDITIONS} conditions.", fields={"conditions": "Too many."})
    out = []
    for c in conditions or []:
        if c.get("field") not in fields:
            raise ApiError(422, "validation", f'Unknown field "{c.get("field")}".', fields={"conditions": "Unknown field."})
        if c.get("op") not in OPS:
            raise ApiError(422, "validation", "Unknown operator.", fields={"conditions": "Unknown operator."})
        out.append({"field": c["field"], "op": c["op"], "value": str(c.get("value", ""))[:200]})
    return out


def _check_actions(ctx, obj, actions):
    fields = _fields_of(obj)
    if not actions or len(actions) > MAX_ACTIONS:
        raise ApiError(422, "validation", f"Add 1 to {MAX_ACTIONS} actions.", fields={"actions": "Required."})
    out = []
    for a in actions:
        t = a.get("type")
        if t not in ACTION_TYPES:
            raise ApiError(422, "validation", "Unknown action type.", fields={"actions": "Unknown action."})
        if t == "set_field":
            if a.get("field") not in fields or fields[a["field"]].type == "lookup":
                raise ApiError(422, "validation", "Choose a field to set.", fields={"actions": "Invalid field."})
            out.append({"type": t, "field": a["field"], "value": str(a.get("value", ""))[:500]})
        elif t == "assign_owner":
            if not User.objects.filter(id=a.get("user_id"), status="active").exists():
                raise ApiError(422, "validation", "Choose an active user.", fields={"actions": "Invalid user."})
            out.append({"type": t, "user_id": str(a["user_id"])})
        elif t == "send_email":
            to = a.get("to") or "owner"
            if to not in ("owner", "me") and "@" not in to:
                raise ApiError(422, "validation", "Email recipient must be owner, me or an address.", fields={"actions": "Invalid recipient."})
            out.append({"type": t, "to": to[:200], "subject": str(a.get("subject", ""))[:200] or "Notification", "body": str(a.get("body", ""))[:2000]})
        elif t == "create_record":
            tgt = ObjectDef.objects.filter(api_name=a.get("object")).first()
            if not tgt or not isinstance(a.get("data"), dict) or not a["data"]:
                raise ApiError(422, "validation", "Choose an object and give it values.", fields={"actions": "Invalid."})
            out.append({"type": t, "object": tgt.api_name, "data": {str(k)[:60]: str(v)[:500] for k, v in a["data"].items()}})
        elif t == "start_approval":
            if not ApprovalProcess.objects.filter(id=a.get("process_id"), object_def_id=obj.id).exists():
                raise ApiError(422, "validation", "Choose an approval process of this object.", fields={"actions": "Invalid process."})
            out.append({"type": t, "process_id": str(a["process_id"])})
    return out


def rule_json(r):
    return {"id": str(r.id), "object": ObjectDef.objects.get(id=r.object_def_id).api_name, "kind": r.kind, "name": r.name, "active": r.active,
            "trigger": r.trigger, "conditions": r.conditions, "actions": r.actions, "error_message": r.error_message,
            "error_field": r.error_field, "created_at": r.created_at.isoformat()}


@service.tx
def list_rules(ctx, kind=None):
    _need_admin(ctx)
    qs = AutomationRule.objects.order_by("name")
    if kind:
        qs = qs.filter(kind=kind)
    return [rule_json(r) for r in qs]


@service.tx
def create_rule(ctx, *, object, kind, name, trigger="create_update", conditions=None, actions=None, error_message="", error_field="", active=True, ip=None):
    _need_admin(ctx)
    obj = service._obj(object)
    if kind not in ("validation", "flow"):
        raise ApiError(422, "validation", "Unknown kind.")
    conds = _check_conditions(obj, conditions)
    acts = []
    if kind == "validation":
        if not error_message.strip():
            raise ApiError(422, "validation", "Write the message people will see.", fields={"error_message": "Required."})
        if not conds:
            raise ApiError(422, "validation", "Add at least one condition.", fields={"conditions": "Required."})
        if error_field and error_field not in _fields_of(obj):
            raise ApiError(422, "validation", "Unknown field for the message.", fields={"error_field": "Unknown field."})
    else:
        acts = _check_actions(ctx, obj, actions)
    r = AutomationRule.objects.create(tenant_id=ctx.tenant_id, object_def_id=obj.id, kind=kind, name=name.strip()[:120], active=active, trigger=trigger,
                                      conditions=conds, actions=acts, error_message=error_message.strip()[:300], error_field=error_field,
                                      created_by_id=ctx.user_id)
    audit(ctx.tenant_id, "automation.create", actor=ctx.user_id, object_type=object, record_id=r.id, detail={"kind": kind, "name": r.name}, ip=ip)
    return rule_json(r)


@service.tx
def set_rule_active(ctx, rule_id, active, ip=None):
    _need_admin(ctx)
    r = AutomationRule.objects.filter(id=rule_id).first()
    if not r:
        raise ApiError(404, "not_found", "Rule not found.")
    r.active = bool(active)
    r.save()
    audit(ctx.tenant_id, "automation.toggle", actor=ctx.user_id, record_id=r.id, detail={"name": r.name, "active": r.active}, ip=ip)
    return rule_json(r)


@service.tx
def delete_rule(ctx, rule_id, ip=None):
    _need_admin(ctx)
    r = AutomationRule.objects.filter(id=rule_id).first()
    if not r:
        raise ApiError(404, "not_found", "Rule not found.")
    audit(ctx.tenant_id, "automation.delete", actor=ctx.user_id, record_id=r.id, detail={"name": r.name}, ip=ip)
    r.delete()


@service.tx
def list_log(ctx, limit=100):
    _need_admin(ctx)
    return [{"id": l.id, "rule": l.rule_name, "record_id": str(l.record_id) if l.record_id else None, "status": l.status, "detail": l.detail,
             "created_at": l.created_at.isoformat()} for l in AutomationLog.objects.order_by("-id")[: min(limit, 300)]]


# ------------------------------------------------------------------ validation rules (called by service before saving)
def check_validation(obj, data, *, is_create):
    for r in AutomationRule.objects.filter(object_def_id=obj.id, kind="validation", active=True):
        if matches(r.conditions, data):
            fields = {r.error_field: r.error_message} if r.error_field else None
            raise ApiError(422, "validation", r.error_message, fields=fields)


# ------------------------------------------------------------------ flows (called by service after saving)
def _log(ctx, rule, rec_id, status, detail=""):
    AutomationLog.objects.create(tenant_id=ctx.tenant_id, rule=rule, rule_name=rule.name, record_id=rec_id, status=status, detail=detail[:500])


def run_flows(ctx, obj, rec: Record, *, created: bool):
    if _depth.get() >= 2:       # a flow that creates records can start other flows, but never loop forever
        return
    token = _depth.set(_depth.get() + 1)
    try:
        want = "create" if created else "update"
        for r in AutomationRule.objects.filter(object_def_id=obj.id, kind="flow", active=True).order_by("created_at"):
            if r.trigger not in (want, "create_update") or not matches(r.conditions, rec.data or {}):
                continue
            try:
                _execute(ctx, obj, rec, r)
                _log(ctx, r, rec.id, "ok", f"{len(r.actions)} action(s)")
            except Exception as e:  # a broken flow must never block the user's save
                _log(ctx, r, rec.id, "error", str(getattr(e, "message", e)))
    finally:
        _depth.reset(token)


def _execute(ctx, obj, rec, rule):
    fields = list(FieldDef.objects.filter(object_def_id=obj.id))
    for a in rule.actions:
        t = a["type"]
        if t == "set_field":
            d = clean_record(fields, {a["field"]: _merge(a["value"], rec)}, partial=True, editable={f.api_name for f in fields})
            new = dict(rec.data or {})
            for k, v in d.items():
                new.pop(k, None) if v is None else new.__setitem__(k, v)
            rec.data = new
            if a["field"] == obj.name_field:
                rec.name = str(new.get(a["field"], ""))[:255]
            rec.save()
        elif t == "assign_owner":
            rec.owner_id = a["user_id"]
            rec.save()
        elif t == "send_email":
            to = a["to"]
            if to == "owner":
                to = User.objects.get(id=rec.owner_id).email
            elif to == "me":
                to = User.objects.get(id=ctx.user_id).email
            OutboxEmail.objects.create(tenant_id=ctx.tenant_id, to_address=to, subject=_merge(a["subject"], rec)[:255], body_text=_merge(a["body"], rec))
        elif t == "create_record":
            data = {k: _merge(v, rec) for k, v in a["data"].items()}
            service.create_record(ctx, a["object"], data, owner_id=rec.owner_id if str(rec.owner_id) != ctx.user_id else None)
        elif t == "start_approval":
            _submit(ctx, obj, rec, ApprovalProcess.objects.get(id=a["process_id"]), "Started by flow: " + rule.name, requester=ctx.user_id, force=True)


# ------------------------------------------------------------------ approvals
def process_json(p):
    return {"id": str(p.id), "object": ObjectDef.objects.get(id=p.object_def_id).api_name, "name": p.name, "active": p.active, "conditions": p.conditions,
            "approver_id": str(p.approver_id), "approver_name": User.objects.get(id=p.approver_id).full_name, "on_approve": p.on_approve,
            "on_reject": p.on_reject, "lock_record": p.lock_record}


def _check_pairs(obj, pairs):
    fields = _fields_of(obj)
    out = []
    for x in pairs or []:
        if x.get("field") not in fields or fields[x["field"]].type == "lookup":
            raise ApiError(422, "validation", "Choose valid fields to update.", fields={"on_approve": "Invalid field."})
        out.append({"field": x["field"], "value": str(x.get("value", ""))[:500]})
    return out[:8]


@service.tx
def list_processes(ctx):
    _need_admin(ctx)
    return [process_json(p) for p in ApprovalProcess.objects.order_by("name")]


@service.tx
def create_process(ctx, *, object, name, approver_id, conditions=None, on_approve=None, on_reject=None, lock_record=True, ip=None):
    _need_admin(ctx)
    obj = service._obj(object)
    if not User.objects.filter(id=approver_id, status="active").exists():
        raise ApiError(422, "validation", "Choose an active approver.", fields={"approver_id": "Invalid user."})
    p = ApprovalProcess.objects.create(tenant_id=ctx.tenant_id, object_def_id=obj.id, name=name.strip()[:120], approver_id=approver_id,
                                       conditions=_check_conditions(obj, conditions), on_approve=_check_pairs(obj, on_approve),
                                       on_reject=_check_pairs(obj, on_reject), lock_record=lock_record)
    audit(ctx.tenant_id, "approval_process.create", actor=ctx.user_id, object_type=object, record_id=p.id, detail={"name": p.name}, ip=ip)
    return process_json(p)


@service.tx
def set_process_active(ctx, process_id, active, ip=None):
    _need_admin(ctx)
    p = ApprovalProcess.objects.filter(id=process_id).first()
    if not p:
        raise ApiError(404, "not_found", "Process not found.")
    p.active = bool(active)
    p.save()
    return process_json(p)


@service.tx
def delete_process(ctx, process_id, ip=None):
    _need_admin(ctx)
    p = ApprovalProcess.objects.filter(id=process_id).first()
    if not p:
        raise ApiError(404, "not_found", "Process not found.")
    if ApprovalRequest.objects.filter(process_id=p.id, status="pending").exists():
        raise ApiError(409, "in_use", "Decide the pending requests first, or switch the process off instead.")
    audit(ctx.tenant_id, "approval_process.delete", actor=ctx.user_id, record_id=p.id, detail={"name": p.name}, ip=ip)
    p.delete()


def _request_json(r, names=None):
    rec = Record.objects.filter(id=r.record_id).first()
    obj = ObjectDef.objects.filter(id=rec.object_def_id).first() if rec else None
    u = {x.id: x.full_name for x in User.objects.filter(id__in=[r.requested_by_id, r.approver_id])}
    return {"id": str(r.id), "status": r.status, "process": ApprovalProcess.objects.get(id=r.process_id).name,
            "object": obj.api_name if obj else "", "object_label": obj.label if obj else "", "record_id": str(r.record_id), "record_name": rec.name if rec else "",
            "requested_by": u.get(r.requested_by_id, ""), "approver": u.get(r.approver_id, ""), "submit_comment": r.submit_comment,
            "decision_comment": r.decision_comment, "created_at": r.created_at.isoformat(), "decided_at": r.decided_at.isoformat() if r.decided_at else None}


def is_locked(record_id) -> bool:
    return ApprovalRequest.objects.filter(record_id=record_id, status="pending", process__lock_record=True).exists()


def assert_unlocked(record_id):
    if is_locked(record_id):
        raise ApiError(409, "locked", "This record is waiting for approval and cannot be changed right now.")


def _submit(ctx, obj, rec, process, comment, requester, force=False):
    if not process.active or process.object_def_id != obj.id:
        raise ApiError(422, "validation", "This approval process is not available.")
    if not force and not matches(process.conditions, rec.data or {}):
        raise ApiError(422, "validation", "This record does not meet the approval entry criteria.")
    if ApprovalRequest.objects.filter(record_id=rec.id, status="pending").exists():
        raise ApiError(409, "already_pending", "This record is already waiting for approval.")
    req = ApprovalRequest.objects.create(tenant_id=ctx.tenant_id, process_id=process.id, record_id=rec.id, requested_by_id=requester,
                                         approver_id=process.approver_id, submit_comment=(comment or "")[:500])
    appr = User.objects.get(id=process.approver_id)
    OutboxEmail.objects.create(tenant_id=ctx.tenant_id, to_address=appr.email, subject=f"Approval needed: {rec.name}",
                               body_text=f'{obj.label} "{rec.name}" is waiting for your decision ({process.name}).\n{comment or ""}\n')
    audit(ctx.tenant_id, "approval.submit", actor=ctx.user_id, object_type=obj.api_name, record_id=rec.id, detail={"process": process.name}, ip=None)
    return req


@service.tx
def submit(ctx, api_name, record_id, *, process_id=None, comment="", ip=None):
    obj = service._obj(api_name)
    rec = service._record_or_error(ctx, obj, record_id, "edit")
    q = ApprovalProcess.objects.filter(object_def_id=obj.id, active=True)
    candidates = [p for p in q.order_by("name") if matches(p.conditions, rec.data or {})]
    if process_id:
        candidates = [p for p in candidates if str(p.id) == str(process_id)]
    if not candidates:
        raise ApiError(422, "validation", "No approval process applies to this record.")
    req = _submit(ctx, obj, rec, candidates[0], comment, requester=ctx.user_id)
    return _request_json(req)


@service.tx
def record_approvals(ctx, api_name, record_id):
    obj = service._obj(api_name)
    rec = service._record_or_error(ctx, obj, record_id, "read")
    hist = [_request_json(r) for r in ApprovalRequest.objects.filter(record_id=rec.id).order_by("-created_at")[:20]]
    pending = any(h["status"] == "pending" for h in hist)
    can_edit = access.visible_q(ctx, obj, "edit") is not None and Record.objects.filter(id=rec.id).filter(access.visible_q(ctx, obj, "edit")).exists()
    avail = []
    if can_edit and not pending:
        avail = [{"id": str(p.id), "name": p.name} for p in ApprovalProcess.objects.filter(object_def_id=obj.id, active=True).order_by("name")
                 if matches(p.conditions, rec.data or {})]
    return {"history": hist, "available": avail, "locked": is_locked(rec.id)}


@service.tx
def list_requests(ctx, scope="mine"):
    qs = ApprovalRequest.objects.order_by("-created_at")
    if scope == "mine":
        qs = qs.filter(approver_id=ctx.user_id, status="pending")
    elif scope == "submitted":
        qs = qs.filter(requested_by_id=ctx.user_id)
    elif not ctx.can("manage_setup"):
        raise ApiError(403, "forbidden", "Only administrators can see every request.")
    return [dict(_request_json(r), can_decide=(r.status == "pending" and (str(r.approver_id) == ctx.user_id))) for r in qs[:300]]


@service.tx
def decide(ctx, request_id, approve, comment="", ip=None):
    req = ApprovalRequest.objects.filter(id=request_id).first()
    if not req:
        raise ApiError(404, "not_found", "Request not found.")
    if str(req.approver_id) != ctx.user_id:
        raise ApiError(403, "forbidden", "Only the approver can decide this request.")
    if req.status != "pending":
        raise ApiError(409, "already_decided", "This request has already been decided.")
    proc = ApprovalProcess.objects.get(id=req.process_id)
    rec = Record.objects.get(id=req.record_id)
    obj = ObjectDef.objects.get(id=rec.object_def_id)
    req.status = "approved" if approve else "rejected"
    req.decision_comment = (comment or "")[:500]
    req.decided_at = timezone.now()
    req.save()
    pairs = proc.on_approve if approve else proc.on_reject
    if pairs:
        fields = list(FieldDef.objects.filter(object_def_id=obj.id))
        d = clean_record(fields, {p["field"]: _merge(p["value"], rec) for p in pairs}, partial=True, editable={f.api_name for f in fields})
        new = dict(rec.data or {})
        for k, v in d.items():
            new.pop(k, None) if v is None else new.__setitem__(k, v)
        rec.data = new
        rec.save()
    who = User.objects.get(id=req.requested_by_id)
    OutboxEmail.objects.create(tenant_id=ctx.tenant_id, to_address=who.email, subject=f'{"Approved" if approve else "Rejected"}: {rec.name}',
                               body_text=f'Your request for "{rec.name}" was {req.status}.\n{req.decision_comment}\n')
    audit(ctx.tenant_id, "approval.decide", actor=ctx.user_id, object_type=obj.api_name, record_id=rec.id, detail={"status": req.status}, ip=ip)
    return _request_json(req)
