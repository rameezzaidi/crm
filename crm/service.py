"""Object engine services. Every function takes the AuthContext first and runs inside the tenant's transaction."""
import functools
import re

from django.db.models import DecimalField, Q, Sum
from django.db.models.functions import Cast
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone

from accounts.sessions import AuthContext
from core.audit import audit
from core.errors import ApiError
from core.models import Profile, Role, User
from core.tenancy import tenant_tx

from . import access
from .models import (FIELD_TYPES, SHARING_MODELS, FieldDef, FieldPermission, ObjectDef, ObjectPermission, Record,
                     RecordShare, SharingRule)
from .validation import clean_record

_API = re.compile(r"^[a-z][a-z0-9_]{1,59}$")


def tx(fn):
    @functools.wraps(fn)
    def wrapper(ctx: AuthContext, *a, **kw):
        with tenant_tx(ctx.tenant_id):
            return fn(ctx, *a, **kw)
    return wrapper


def _need_setup(ctx):
    if not ctx.can("manage_setup"):
        raise ApiError(403, "forbidden", "Only administrators can change setup.")


def _obj(api_name) -> ObjectDef:
    o = ObjectDef.objects.filter(api_name=api_name).first()
    if not o:
        raise ApiError(404, "not_found", "Object not found.")
    return o


def _fields(obj) -> list[FieldDef]:
    return list(FieldDef.objects.filter(object_def_id=obj.id).order_by("position", "label"))


def _field_json(f: FieldDef, acc=None):
    d = {"id": str(f.id), "api_name": f.api_name, "label": f.label, "type": f.type, "required": f.required,
         "unique": f.unique, "help_text": f.help_text, "picklist_values": f.picklist_values, "max_length": f.max_length,
         "is_standard": f.is_standard, "lookup_object": None}
    if f.lookup_object_id:
        lo = ObjectDef.objects.filter(id=f.lookup_object_id).first()
        d["lookup_object"] = lo.api_name if lo else None
    if acc is not None:
        d["can_read"], d["can_edit"] = acc.get(f.api_name, (True, True))
    return d


def _obj_json(o: ObjectDef, p: "access.Perm | None" = None):
    d = {"api_name": o.api_name, "label": o.label, "plural_label": o.plural_label, "description": o.description,
         "is_standard": o.is_standard, "sharing_model": o.sharing_model, "name_field": o.name_field,
         "list_columns": o.list_columns, "layout": o.layout}
    if p:
        d["permissions"] = {"read": p.read, "create": p.create, "edit": p.edit, "delete": p.delete}
    return d


# ------------------------------------------------------------------ objects & fields
@tx
def list_objects(ctx):
    out = []
    for o in ObjectDef.objects.order_by("label"):
        p = access.object_perm(ctx, o)
        if p.read:
            out.append(_obj_json(o, p))
    return out


@tx
def object_meta(ctx, api_name):
    o = _obj(api_name)
    p = access.object_perm(ctx, o)
    if not p.read:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    fields = _fields(o)
    acc = access.field_access(ctx, fields)
    d = _obj_json(o, p)
    d["fields"] = [_field_json(f, acc) for f in fields if acc[f.api_name][0] or ctx.can("manage_setup")]
    return d


@tx
def create_object(ctx, *, api_name, label, plural_label, description="", sharing_model="private", ip=None):
    _need_setup(ctx)
    if not _API.match(api_name):
        raise ApiError(422, "validation", "Invalid API name.", fields={"api_name": "Use lowercase letters, digits and underscores (start with a letter)."})
    if sharing_model not in SHARING_MODELS:
        raise ApiError(422, "validation", "Invalid sharing model.", fields={"sharing_model": "Invalid value."})
    if ObjectDef.objects.filter(api_name=api_name).exists():
        raise ApiError(409, "exists", "An object with this API name already exists.", fields={"api_name": "Already exists."})
    o = ObjectDef.objects.create(tenant_id=ctx.tenant_id, api_name=api_name, label=label, plural_label=plural_label,
                                 description=description, sharing_model=sharing_model, name_field="name",
                                 list_columns=["name"], layout=[{"title": "Information", "fields": ["name"]}])
    FieldDef.objects.create(tenant_id=ctx.tenant_id, object_def_id=o.id, api_name="name", label="Name", type="text",
                            required=True, is_standard=True, position=0, max_length=255)
    audit(ctx.tenant_id, "object.create", actor=ctx.user_id, object_type="object", record_id=o.id, detail={"api_name": api_name}, ip=ip)
    return _obj_json(o)


@tx
def update_object(ctx, api_name, *, ip=None, **changes):
    _need_setup(ctx)
    o = _obj(api_name)
    fields = {f.api_name for f in _fields(o)}
    for k in ("label", "plural_label", "description"):
        if changes.get(k) is not None:
            setattr(o, k, changes[k])
    if changes.get("sharing_model") is not None:
        if changes["sharing_model"] not in SHARING_MODELS:
            raise ApiError(422, "validation", "Invalid sharing model.", fields={"sharing_model": "Invalid value."})
        o.sharing_model = changes["sharing_model"]
    if changes.get("list_columns") is not None:
        bad = [c for c in changes["list_columns"] if c not in fields]
        if bad:
            raise ApiError(422, "validation", "Unknown column.", fields={"list_columns": f"Unknown: {', '.join(bad)}"})
        o.list_columns = changes["list_columns"]
    if changes.get("layout") is not None:
        for sec in changes["layout"]:
            bad = [c for c in sec.get("fields", []) if c not in fields]
            if bad:
                raise ApiError(422, "validation", "Unknown field in layout.", fields={"layout": f"Unknown: {', '.join(bad)}"})
        o.layout = [{"title": str(s.get("title", ""))[:80], "fields": list(s.get("fields", []))} for s in changes["layout"]]
    o.save()
    audit(ctx.tenant_id, "object.update", actor=ctx.user_id, object_type="object", record_id=o.id, detail={"changed": [k for k, v in changes.items() if v is not None]}, ip=ip)
    return _obj_json(o)


@tx
def create_field(ctx, api_name, *, field_api, label, type, required=False, unique=False, help_text="",
                 picklist_values=None, lookup_object=None, max_length=None, ip=None):
    _need_setup(ctx)
    o = _obj(api_name)
    errs = {}
    if not _API.match(field_api):
        errs["api_name"] = "Use lowercase letters, digits and underscores (start with a letter)."
    if type not in FIELD_TYPES:
        errs["type"] = "Unsupported type."
    if FieldDef.objects.filter(object_def_id=o.id, api_name=field_api).exists():
        errs["api_name"] = "A field with this API name already exists."
    values = [str(v).strip() for v in (picklist_values or []) if str(v).strip()]
    if type == "picklist" and not values:
        errs["picklist_values"] = "Add at least one value."
    if len(set(values)) != len(values):
        errs["picklist_values"] = "Values must be unique."
    lo = None
    if type == "lookup":
        lo = ObjectDef.objects.filter(api_name=lookup_object or "").first()
        if not lo:
            errs["lookup_object"] = "Choose the object to point at."
    if errs:
        raise ApiError(422, "validation", "Please check the highlighted fields.", fields=errs)
    pos = (FieldDef.objects.filter(object_def_id=o.id).order_by("-position").values_list("position", flat=True).first() or 0) + 1
    f = FieldDef.objects.create(tenant_id=ctx.tenant_id, object_def_id=o.id, api_name=field_api, label=label, type=type,
                                required=required, unique=unique, help_text=help_text, picklist_values=values if type == "picklist" else [],
                                lookup_object_id=lo.id if lo else None, max_length=max_length, position=pos)
    layout = o.layout or [{"title": "Information", "fields": []}]
    layout[-1]["fields"].append(field_api)
    o.layout = layout
    o.save()
    audit(ctx.tenant_id, "field.create", actor=ctx.user_id, object_type="field", record_id=f.id, detail={"object": api_name, "field": field_api, "type": type}, ip=ip)
    return _field_json(f)


@tx
def update_field(ctx, api_name, field_id, *, ip=None, **changes):
    _need_setup(ctx)
    o = _obj(api_name)
    f = FieldDef.objects.filter(id=field_id, object_def_id=o.id).first()
    if not f:
        raise ApiError(404, "not_found", "Field not found.")
    for k in ("label", "help_text", "max_length"):
        if changes.get(k) is not None:
            setattr(f, k, changes[k])
    if changes.get("required") is not None and not (f.is_standard and f.api_name == o.name_field):
        f.required = changes["required"]
    if changes.get("unique") is not None:
        f.unique = changes["unique"]
    if changes.get("picklist_values") is not None and f.type == "picklist":
        vals = [str(v).strip() for v in changes["picklist_values"] if str(v).strip()]
        if not vals or len(set(vals)) != len(vals):
            raise ApiError(422, "validation", "Invalid picklist values.", fields={"picklist_values": "Add unique, non-empty values."})
        f.picklist_values = vals
    f.save()
    audit(ctx.tenant_id, "field.update", actor=ctx.user_id, object_type="field", record_id=f.id, detail={"object": api_name, "field": f.api_name}, ip=ip)
    return _field_json(f)


@tx
def delete_field(ctx, api_name, field_id, ip=None):
    _need_setup(ctx)
    o = _obj(api_name)
    f = FieldDef.objects.filter(id=field_id, object_def_id=o.id).first()
    if not f:
        raise ApiError(404, "not_found", "Field not found.")
    if f.is_standard or f.api_name == o.name_field:
        raise ApiError(409, "protected", "Standard fields cannot be deleted.")
    o.list_columns = [c for c in o.list_columns if c != f.api_name]
    o.layout = [{"title": s["title"], "fields": [c for c in s["fields"] if c != f.api_name]} for s in o.layout]
    o.save()
    SharingRule.objects.filter(object_def_id=o.id, criteria_field=f.api_name).delete()
    f.delete()
    audit(ctx.tenant_id, "field.delete", actor=ctx.user_id, object_type="field", record_id=field_id, detail={"object": api_name, "field": f.api_name}, ip=ip)


# ------------------------------------------------------------------ records
def _owner_names(recs):
    ids = {r.owner_id for r in recs}
    return {u.id: u.full_name for u in User.objects.filter(id__in=ids)}


def _ser(r: Record, owners, acc):
    return {"id": str(r.id), "name": r.name, "owner_id": str(r.owner_id), "owner_name": owners.get(r.owner_id, ""),
            "data": {k: v for k, v in (r.data or {}).items() if acc.get(k, (False, False))[0]},
            "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat()}


def _record_or_error(ctx, o, record_id, level="read") -> Record:
    base = Record.objects.filter(object_def_id=o.id, id=record_id, deleted_at__isnull=True)
    rec = base.first()
    if not rec:
        raise ApiError(404, "not_found", "Record not found.")
    q = access.visible_q(ctx, o, "read")
    if q is None or not base.filter(q).exists():
        raise ApiError(404, "not_found", "Record not found.")
    if level == "edit":
        qe = access.visible_q(ctx, o, "edit")
        if qe is None or not base.filter(qe).exists():
            raise ApiError(403, "forbidden", "You can view this record but not change it.")
    return rec


@tx
def list_records(ctx, api_name, *, q="", sort="created_at", direction="desc", page=1, page_size=25, filters=None):
    o = _obj(api_name)
    vq = access.visible_q(ctx, o, "read")
    if vq is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    fields = _fields(o)
    acc = access.field_access(ctx, fields)
    qs = Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(vq)
    if q:
        s = Q(name__icontains=q)
        for f in fields:
            if f.type in ("text", "email", "phone", "picklist") and acc[f.api_name][0]:
                s |= Q(**{f"data__{f.api_name}__icontains": q})
        qs = qs.filter(s)
    by_name = {f.api_name: f for f in fields}
    for k, v in (filters or {}).items():
        if k == "name" and v:
            qs = qs.filter(name__icontains=str(v)[:100])
            continue
        base, op = k, "eq"
        for suffix in ("_from", "_to"):
            if k.endswith(suffix) and k[: -len(suffix)] in by_name:
                base, op = k[: -len(suffix)], suffix[1:]
        if base not in by_name or not acc[base][0] or v in (None, ""):
            continue
        ft = by_name[base].type
        if op in ("from", "to"):
            if ft in ("number", "currency", "percent"):
                try:
                    v = float(v)
                except ValueError:
                    continue
            elif ft not in ("date", "datetime"):
                continue
            qs = qs.filter(**{f"data__{base}__{'gte' if op == 'from' else 'lte'}": v})
        elif ft in ("text", "longtext", "email", "phone", "url"):
            qs = qs.filter(**{f"data__{base}__icontains": str(v)[:100]})
        elif ft == "checkbox":
            qs = qs.filter(**{f"data__{base}": str(v).lower() in ("1", "true", "yes")})
        else:
            qs = qs.filter(**{f"data__{base}": v})
    allowed = {"name", "created_at", "updated_at"}
    order = ("-" if direction == "desc" else "") + (sort if sort in allowed else "created_at")
    if sort in by_name and acc[sort][0]:
        if by_name[sort].type in ("number", "currency", "percent"):
            qs = qs.annotate(_k=Cast(KeyTextTransform(sort, "data"), DecimalField(max_digits=30, decimal_places=4)))
        else:
            qs = qs.annotate(_k=KeyTextTransform(sort, "data"))
        order = ("-" if direction == "desc" else "") + "_k"
    page, page_size = max(page, 1), min(max(page_size, 1), 100)
    total = qs.count()
    recs = list(qs.order_by(order, "-created_at")[(page - 1) * page_size: page * page_size])
    owners = _owner_names(recs)
    cols = [c for c in o.list_columns if acc.get(c, (False, False))[0]]
    # Crystal-style grand totals over the WHOLE filtered result (not just this page) for the visible numeric columns
    totals = {}
    num_cols = [c for c in cols if by_name.get(c) and by_name[c].type in ("number", "currency", "percent")]
    if num_cols:
        agg = qs.order_by().aggregate(**{f"t_{i}": Sum(Cast(KeyTextTransform(c, "data"), DecimalField(max_digits=30, decimal_places=4)))
                                         for i, c in enumerate(num_cols)})
        totals = {c: float(agg[f"t_{i}"] or 0) for i, c in enumerate(num_cols)}
    return {"items": [_ser(r, owners, acc) for r in recs], "total": total, "page": page, "page_size": page_size, "columns": cols,
            "totals": totals}


@tx
def get_record(ctx, api_name, record_id):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id)
    fields = _fields(o)
    acc = access.field_access(ctx, fields)
    p = access.object_perm(ctx, o)
    qe = access.visible_q(ctx, o, "edit")
    can_edit = bool(qe is not None and Record.objects.filter(id=r.id).filter(qe).exists())
    d = _ser(r, _owner_names([r]), acc)
    d["permissions"] = {"edit": can_edit, "delete": can_edit and p.delete, "share": can_edit}
    d["lookups"] = _resolve_lookups(ctx, fields, d["data"])
    return d


def _resolve_lookups(ctx, fields, data):
    out = {}
    for f in fields:
        if f.type == "lookup" and data.get(f.api_name):
            t = Record.objects.filter(id=data[f.api_name], deleted_at__isnull=True).first()
            if t:
                out[f.api_name] = {"id": str(t.id), "name": t.name, "object": ObjectDef.objects.get(id=t.object_def_id).api_name}
    return out


def _check_unique_and_lookups(o, fields, cleaned, exclude_id=None):
    errs = {}
    for f in fields:
        v = cleaned.get(f.api_name)
        if v is None:
            continue
        if f.unique:
            qs = Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True, **{f"data__{f.api_name}": v})
            if exclude_id:
                qs = qs.exclude(id=exclude_id)
            if qs.exists():
                errs[f.api_name] = "This value is already used."
        if f.type == "lookup" and not Record.objects.filter(id=v, object_def_id=f.lookup_object_id, deleted_at__isnull=True).exists():
            errs[f.api_name] = "The referenced record does not exist."
    if errs:
        raise ApiError(422, "validation", "Please check the highlighted fields.", fields=errs)


def _name_of(o, data):
    v = data.get(o.name_field)
    return str(v)[:255] if v is not None else ""


@tx
def create_record(ctx, api_name, data, *, owner_id=None, ip=None):
    o = _obj(api_name)
    p = access.object_perm(ctx, o)
    if not p.create:
        raise ApiError(403, "forbidden", "You cannot create these records.")
    fields = _fields(o)
    acc = access.field_access(ctx, fields)
    cleaned = clean_record(fields, data, partial=False, editable={n for n, (_, e) in acc.items() if e})
    _check_unique_and_lookups(o, fields, cleaned)
    automation.check_validation(o, {k: v for k, v in cleaned.items() if v is not None}, is_create=True)
    owner = ctx.user_id
    if owner_id and str(owner_id) != ctx.user_id:
        if not p.modify_all:
            raise ApiError(403, "forbidden", "You cannot create records for someone else.")
        if not User.objects.filter(id=owner_id, status="active").exists():
            raise ApiError(422, "validation", "Unknown owner.", fields={"owner_id": "Unknown user."})
        owner = str(owner_id)
    r = Record.objects.create(tenant_id=ctx.tenant_id, object_def_id=o.id, owner_id=owner, name=_name_of(o, cleaned),
                              data={k: v for k, v in cleaned.items() if v is not None}, created_by_id=ctx.user_id, updated_by_id=ctx.user_id)
    audit(ctx.tenant_id, "record.create", actor=ctx.user_id, object_type=api_name, record_id=r.id, detail={"name": r.name}, ip=ip)
    _after_save(ctx, api_name, r.id)
    automation.run_flows(ctx, o, Record.objects.get(id=r.id), created=True)
    out = get_record(ctx, api_name, r.id)
    integrations.emit(ctx, "record.created", api_name, _hook_record(out))
    return out


@tx
def update_record(ctx, api_name, record_id, data, *, ip=None):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id, "edit")
    automation.assert_unlocked(r.id)
    fields = _fields(o)
    acc = access.field_access(ctx, fields)
    cleaned = clean_record(fields, data, partial=True, editable={n for n, (_, e) in acc.items() if e})
    _check_unique_and_lookups(o, fields, cleaned, exclude_id=r.id)
    changes, new = {}, dict(r.data or {})
    for k, v in cleaned.items():
        if new.get(k) != v:
            changes[k] = {"from": new.get(k), "to": v}
        if v is None:
            new.pop(k, None)
        else:
            new[k] = v
    automation.check_validation(o, new, is_create=False)
    if changes:
        r.data, r.name, r.updated_by_id = new, _name_of(o, new), ctx.user_id
        r.save()
        audit(ctx.tenant_id, "record.update", actor=ctx.user_id, object_type=api_name, record_id=r.id, detail={"changes": changes}, ip=ip)
    _after_save(ctx, api_name, r.id)
    if changes:
        automation.run_flows(ctx, o, Record.objects.get(id=r.id), created=False)
    out = get_record(ctx, api_name, r.id)
    if changes:
        integrations.emit(ctx, "record.updated", api_name, _hook_record(out))
    return out


def _hook_record(rec):
    return {"id": rec["id"], "name": rec["name"], "owner_id": rec["owner_id"], "data": rec["data"], "created_at": rec["created_at"], "updated_at": rec["updated_at"]}


def _after_save(ctx, api_name, record_id):
    if api_name == "quote":
        from . import sales
        sales.recalc_quote(ctx, record_id)
    elif api_name == "case":
        from . import support
        support.after_case_save(ctx, record_id)
    elif api_name == "shipment":
        from . import logistics
        logistics.after_shipment_save(ctx, record_id)
    elif api_name == "freight_quote":
        from . import logistics
        logistics.after_quote_save(ctx, record_id)
    elif api_name == "lead":
        from . import performance
        performance.after_lead_save(ctx, record_id)
    elif api_name == "opportunity":
        from . import performance
        performance.after_opportunity_save(ctx, record_id)


@tx
def delete_record(ctx, api_name, record_id, ip=None):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id, "edit")
    automation.assert_unlocked(r.id)
    if not access.object_perm(ctx, o).delete:
        raise ApiError(403, "forbidden", "You cannot delete these records.")
    r.deleted_at = timezone.now()
    r.save()
    audit(ctx.tenant_id, "record.delete", actor=ctx.user_id, object_type=api_name, record_id=r.id, detail={"name": r.name}, ip=ip)
    integrations.emit(ctx, "record.deleted", api_name, {"id": str(r.id), "name": r.name})


@tx
def change_owner(ctx, api_name, record_id, new_owner_id, ip=None):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id, "edit")
    if not User.objects.filter(id=new_owner_id, status="active").exists():
        raise ApiError(422, "validation", "Unknown owner.", fields={"owner_id": "Unknown user."})
    old = str(r.owner_id)
    r.owner_id = new_owner_id
    r.save()
    audit(ctx.tenant_id, "record.owner_change", actor=ctx.user_id, object_type=api_name, record_id=r.id, detail={"from": old, "to": str(new_owner_id)}, ip=ip)
    return get_record(ctx, api_name, r.id)


@tx
def lookup_search(ctx, api_name, q=""):
    o = _obj(api_name)
    vq = access.visible_q(ctx, o, "read")
    if vq is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    qs = Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(vq)
    if q:
        qs = qs.filter(name__icontains=q)
    return [{"id": str(r.id), "name": r.name} for r in qs.order_by("name")[:20]]


# ------------------------------------------------------------------ manual sharing
@tx
def list_shares(ctx, api_name, record_id):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id)
    users = {u.id: u.full_name for u in User.objects.all()}
    roles = {x.id: x.name for x in Role.objects.all()}
    return [{"id": str(s.id), "access": s.access, "user_id": str(s.user_id) if s.user_id else None, "role_id": str(s.role_id) if s.role_id else None,
             "label": users.get(s.user_id) or roles.get(s.role_id) or ""} for s in RecordShare.objects.filter(record_id=r.id)]


@tx
def add_share(ctx, api_name, record_id, *, user_id=None, role_id=None, access_level="read", ip=None):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id, "edit")
    if bool(user_id) == bool(role_id) or access_level not in ("read", "edit"):
        raise ApiError(422, "validation", "Choose exactly one user or role, and read or edit access.")
    if user_id and not User.objects.filter(id=user_id).exists() or role_id and not Role.objects.filter(id=role_id).exists():
        raise ApiError(422, "validation", "Unknown user or role.")
    s = RecordShare.objects.create(tenant_id=ctx.tenant_id, record_id=r.id, user_id=user_id, role_id=role_id, access=access_level, created_by_id=ctx.user_id)
    audit(ctx.tenant_id, "record.share", actor=ctx.user_id, object_type=api_name, record_id=r.id,
          detail={"user_id": str(user_id) if user_id else None, "role_id": str(role_id) if role_id else None, "access": access_level}, ip=ip)
    return str(s.id)


@tx
def remove_share(ctx, api_name, record_id, share_id, ip=None):
    o = _obj(api_name)
    r = _record_or_error(ctx, o, record_id, "edit")
    n, _ = RecordShare.objects.filter(id=share_id, record_id=r.id).delete()
    if not n:
        raise ApiError(404, "not_found", "Share not found.")
    audit(ctx.tenant_id, "record.unshare", actor=ctx.user_id, object_type=api_name, record_id=r.id, ip=ip)


# ------------------------------------------------------------------ roles, permissions, sharing rules (setup)
@tx
def list_roles(ctx):
    counts = {}
    for rid in User.objects.exclude(role_id=None).values_list("role_id", flat=True):
        counts[rid] = counts.get(rid, 0) + 1
    return [{"id": str(r.id), "name": r.name, "parent_id": str(r.parent_id) if r.parent_id else None, "user_count": counts.get(r.id, 0)}
            for r in Role.objects.order_by("name")]


def _check_parent(role_id, parent_id):
    if parent_id and role_id and (str(parent_id) == str(role_id) or str(parent_id) in access.descendants(role_id)):
        raise ApiError(422, "validation", "A role cannot sit below itself.", fields={"parent_id": "This would create a loop."})
    if parent_id and not Role.objects.filter(id=parent_id).exists():
        raise ApiError(422, "validation", "Unknown parent role.", fields={"parent_id": "Unknown role."})


@tx
def create_role(ctx, name, parent_id=None, ip=None):
    _need_setup(ctx)
    if Role.objects.filter(name__iexact=name).exists():
        raise ApiError(409, "exists", "A role with this name already exists.", fields={"name": "Already exists."})
    _check_parent(None, parent_id)
    r = Role.objects.create(tenant_id=ctx.tenant_id, name=name, parent_id=parent_id)
    audit(ctx.tenant_id, "role.create", actor=ctx.user_id, object_type="role", record_id=r.id, detail={"name": name}, ip=ip)
    return str(r.id)


@tx
def update_role(ctx, role_id, *, name=None, parent_id="__keep__", ip=None):
    _need_setup(ctx)
    r = Role.objects.filter(id=role_id).first()
    if not r:
        raise ApiError(404, "not_found", "Role not found.")
    if name is not None:
        if Role.objects.filter(name__iexact=name).exclude(id=r.id).exists():
            raise ApiError(409, "exists", "A role with this name already exists.", fields={"name": "Already exists."})
        r.name = name
    if parent_id != "__keep__":
        _check_parent(r.id, parent_id)
        r.parent_id = parent_id
    r.save()
    audit(ctx.tenant_id, "role.update", actor=ctx.user_id, object_type="role", record_id=r.id, ip=ip)


@tx
def delete_role(ctx, role_id, ip=None):
    _need_setup(ctx)
    if Role.objects.filter(parent_id=role_id).exists() or User.objects.filter(role_id=role_id).exists():
        raise ApiError(409, "in_use", "Move its sub-roles and users first.")
    n, _ = Role.objects.filter(id=role_id).delete()
    if not n:
        raise ApiError(404, "not_found", "Role not found.")
    audit(ctx.tenant_id, "role.delete", actor=ctx.user_id, object_type="role", record_id=role_id, ip=ip)


@tx
def assign_user_role(ctx, user_id, role_id, ip=None):
    _need_setup(ctx)
    if role_id and not Role.objects.filter(id=role_id).exists():
        raise ApiError(422, "validation", "Unknown role.", fields={"role_id": "Unknown role."})
    n = User.objects.filter(id=user_id).update(role_id=role_id)
    if not n:
        raise ApiError(404, "not_found", "User not found.")
    audit(ctx.tenant_id, "user.role_change", actor=ctx.user_id, object_type="user", record_id=user_id, detail={"role_id": str(role_id) if role_id else None}, ip=ip)


@tx
def get_profile_permissions(ctx, profile_id):
    _need_setup(ctx)
    p = Profile.objects.filter(id=profile_id).first()
    if not p:
        raise ApiError(404, "not_found", "Profile not found.")
    perms = {x.object_def_id: x for x in ObjectPermission.objects.filter(profile_id=p.id)}
    fperms = {x.field_id: x for x in FieldPermission.objects.filter(profile_id=p.id)}
    objects = []
    for o in ObjectDef.objects.order_by("label"):
        x = perms.get(o.id)
        objects.append({"api_name": o.api_name, "label": o.label,
                        "read": bool(x and x.can_read), "create": bool(x and x.can_create), "edit": bool(x and x.can_edit),
                        "delete": bool(x and x.can_delete), "view_all": bool(x and x.view_all), "modify_all": bool(x and x.modify_all),
                        "fields": [{"id": str(f.id), "api_name": f.api_name, "label": f.label,
                                    "can_read": fperms[f.id].can_read if f.id in fperms else True,
                                    "can_edit": fperms[f.id].can_edit if f.id in fperms else True} for f in _fields(o)]})
    return {"profile": {"id": str(p.id), "name": p.name, "is_admin": bool(p.system_permissions.get("manage_setup")), "require_mfa": p.require_mfa}, "objects": objects}


@tx
def set_object_permission(ctx, profile_id, api_name, *, ip=None, **flags):
    _need_setup(ctx)
    o = _obj(api_name)
    if not Profile.objects.filter(id=profile_id).exists():
        raise ApiError(404, "not_found", "Profile not found.")
    names = {"read": "can_read", "create": "can_create", "edit": "can_edit", "delete": "can_delete", "view_all": "view_all", "modify_all": "modify_all"}
    vals = {names[k]: bool(v) for k, v in flags.items() if k in names and v is not None}
    if vals.get("modify_all"):
        vals.update(can_read=True, can_edit=True, can_delete=True, view_all=True)
    if vals.get("view_all"):
        vals["can_read"] = True
    if vals.get("can_read") is False:
        vals.update(can_create=False, can_edit=False, can_delete=False, view_all=False, modify_all=False)
    ObjectPermission.objects.update_or_create(tenant_id=ctx.tenant_id, profile_id=profile_id, object_def_id=o.id, defaults=vals)
    audit(ctx.tenant_id, "permission.object", actor=ctx.user_id, object_type="profile", record_id=profile_id, detail={"object": api_name, **vals}, ip=ip)


@tx
def set_field_permission(ctx, profile_id, field_id, *, can_read, can_edit, ip=None):
    _need_setup(ctx)
    if not Profile.objects.filter(id=profile_id).exists() or not FieldDef.objects.filter(id=field_id).exists():
        raise ApiError(404, "not_found", "Not found.")
    FieldPermission.objects.update_or_create(tenant_id=ctx.tenant_id, profile_id=profile_id, field_id=field_id,
                                             defaults={"can_read": bool(can_read), "can_edit": bool(can_read and can_edit)})
    audit(ctx.tenant_id, "permission.field", actor=ctx.user_id, object_type="profile", record_id=profile_id,
          detail={"field_id": str(field_id), "can_read": bool(can_read), "can_edit": bool(can_read and can_edit)}, ip=ip)


@tx
def list_sharing_rules(ctx):
    _need_setup(ctx)
    roles = {r.id: r.name for r in Role.objects.all()}
    objs = {o.id: o.api_name for o in ObjectDef.objects.all()}
    return [{"id": str(r.id), "name": r.name, "object": objs.get(r.object_def_id), "criteria_field": r.criteria_field, "criteria_op": r.criteria_op,
             "criteria_value": r.criteria_value, "role_id": str(r.share_with_role_id), "role": roles.get(r.share_with_role_id), "access": r.access}
            for r in SharingRule.objects.order_by("name")]


@tx
def create_sharing_rule(ctx, *, name, object_api, criteria_field, criteria_op, criteria_value, role_id, access_level, ip=None):
    _need_setup(ctx)
    o = _obj(object_api)
    if not FieldDef.objects.filter(object_def_id=o.id, api_name=criteria_field).exists():
        raise ApiError(422, "validation", "Unknown field.", fields={"criteria_field": "Unknown field."})
    if not Role.objects.filter(id=role_id).exists():
        raise ApiError(422, "validation", "Unknown role.", fields={"role_id": "Unknown role."})
    r = SharingRule.objects.create(tenant_id=ctx.tenant_id, object_def_id=o.id, name=name, criteria_field=criteria_field, criteria_op=criteria_op,
                                   criteria_value=criteria_value, share_with_role_id=role_id, access=access_level)
    audit(ctx.tenant_id, "sharing_rule.create", actor=ctx.user_id, object_type="sharing_rule", record_id=r.id, detail={"name": name}, ip=ip)
    return str(r.id)


@tx
def delete_sharing_rule(ctx, rule_id, ip=None):
    _need_setup(ctx)
    n, _ = SharingRule.objects.filter(id=rule_id).delete()
    if not n:
        raise ApiError(404, "not_found", "Rule not found.")
    audit(ctx.tenant_id, "sharing_rule.delete", actor=ctx.user_id, object_type="sharing_rule", record_id=rule_id, ip=ip)


@tx
def set_profile_require_mfa(ctx, profile_id, require, ip=None):
    """Optional hardening: force every user of a profile to use two-step sign-in (off by default)."""
    _need_setup(ctx)
    n = Profile.objects.filter(id=profile_id).update(require_mfa=bool(require))
    if not n:
        raise ApiError(404, "not_found", "Profile not found.")
    audit(ctx.tenant_id, "profile.require_mfa", actor=ctx.user_id, object_type="profile", record_id=profile_id, detail={"require_mfa": bool(require)}, ip=ip)


from . import automation, integrations  # noqa: E402,F401  (bottom imports: they use service.tx)
