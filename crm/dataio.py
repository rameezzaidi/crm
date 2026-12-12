"""Phase 7 - CSV import and duplicate management (find + merge)."""
import csv
import io
import re

from django.utils import timezone

from core.audit import audit
from core.errors import ApiError

from . import access, service
from .models import FieldDef, Record
from .validation import clean_record

MAX_ROWS = 2000
_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|pvt|private|co|corp|corporation|company|gmbh|sa|plc)\b")


def _norm_name(v):
    v = re.sub(r"[^a-z0-9 ]+", " ", str(v or "").lower())
    return re.sub(r"\s+", " ", _SUFFIX.sub(" ", v)).strip()


def _digits(v):
    d = re.sub(r"\D", "", str(v or ""))
    return d[-9:] if len(d) >= 7 else ""


# ------------------------------------------------------------------ import
def parse_csv(text):
    text = (text or "").lstrip("﻿")
    if not text.strip():
        raise ApiError(422, "validation", "The file is empty.", fields={"csv": "Required."})
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ApiError(422, "validation", "The file needs a header row and at least one data row.", fields={"csv": "Too short."})
    if len(rows) - 1 > MAX_ROWS:
        raise ApiError(422, "validation", f"Import at most {MAX_ROWS} rows at a time.", fields={"csv": "Too many rows."})
    return [h.strip() for h in rows[0]], rows[1:]


def csv_headers(text):
    h, rows = parse_csv(text)
    return {"headers": h, "rows": len(rows), "preview": rows[:5]}


def _find_by_name(cache, target_obj_id, name):
    key = (target_obj_id, name.lower())
    if key not in cache:
        cache[key] = Record.objects.filter(object_def_id=target_obj_id, deleted_at__isnull=True, name__iexact=name).values_list("id", flat=True).first()
    return cache[key]


@service.tx
def import_csv(ctx, api_name, text, mapping, *, dry_run=True, dedupe="create", dedupe_field="", ip=None):
    """mapping: {csv header: field api name}. dedupe: create | skip | update (when `dedupe_field` equals an existing record's).
    Every row goes through the same validation, permissions, flows and audit as a manual save. Lookup columns may
    hold the related record's NAME. Returns per-row results (first 200 problems)."""
    o = service._obj(api_name)
    p = access.object_perm(ctx, o)
    if not p.create:
        raise ApiError(403, "forbidden", "You cannot create these records.")
    if dedupe not in ("create", "skip", "update"):
        raise ApiError(422, "validation", "Unknown duplicate handling.")
    if dedupe == "update" and not p.edit:
        raise ApiError(403, "forbidden", "You cannot edit these records.")
    fields = {f.api_name: f for f in service._fields(o)}
    headers, rows = parse_csv(text)
    mapping = {h: f for h, f in (mapping or {}).items() if f and h in headers}
    if not mapping:
        raise ApiError(422, "validation", "Map at least one column.", fields={"mapping": "Required."})
    for f in mapping.values():
        if f not in fields:
            raise ApiError(422, "validation", f"Unknown field: {f}", fields={"mapping": "Unknown field."})
    if dedupe != "create" and dedupe_field not in fields and dedupe_field != "name":
        raise ApiError(422, "validation", "Choose the field that identifies duplicates.", fields={"dedupe_field": "Required."})
    idx = {h: headers.index(h) for h in mapping}
    acc = access.field_access(ctx, list(fields.values()))
    editable = {n for n, (_, e) in acc.items() if e}
    cache, summary, problems = {}, {"created": 0, "updated": 0, "skipped": 0, "errors": 0}, []
    seen_keys = set()
    for n, row in enumerate(rows, start=2):
        data = {}
        err = None
        for h, fname in mapping.items():
            v = row[idx[h]].strip() if idx[h] < len(row) else ""
            f = fields[fname]
            if v == "":
                continue
            if f.type == "lookup":
                rid = _find_by_name(cache, f.lookup_object_id, v)
                if not rid:
                    err = f"{f.label}: no record named “{v}”."
                    break
                v = str(rid)
            elif f.type == "checkbox":
                v = v.lower() in ("1", "true", "yes", "y")
            data[fname] = v
        match = None
        if not err and dedupe != "create":
            key = str(data.get(dedupe_field, "")).strip().lower()
            if key:
                if key in seen_keys:
                    match = "in-file"
                else:
                    seen_keys.add(key)
                    q = Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True)
                    q = q.filter(name__iexact=key) if dedupe_field == "name" else q.filter(**{f"data__{dedupe_field}__iexact": key})
                    match = q.first()
        try:
            if err:
                raise ApiError(422, "validation", err)
            if match == "in-file" or (match and dedupe == "skip"):
                summary["skipped"] += 1
                continue
            if match and dedupe == "update":
                if dry_run:
                    clean_record(list(fields.values()), data, partial=True, editable=editable)
                else:
                    service.update_record(ctx, api_name, match.id, data, ip=ip)
                summary["updated"] += 1
            else:
                if dry_run:
                    clean_record(list(fields.values()), data, partial=False, editable=editable)
                else:
                    service.create_record(ctx, api_name, data, ip=ip)
                summary["created"] += 1
        except ApiError as e:
            summary["errors"] += 1
            msg = "; ".join(f"{k}: {v}" for k, v in (e.extra.get("fields") or {}).items()) or e.message
            if len(problems) < 200:
                problems.append({"row": n, "message": msg})
    if not dry_run:
        audit(ctx.tenant_id, "data.import", actor=ctx.user_id, object_type=api_name, detail=summary, ip=ip)
    return {"dry_run": dry_run, "total": len(rows), **summary, "problems": problems}


# ------------------------------------------------------------------ duplicates
def _dup_key(api_name, d, name):
    if api_name in ("contact", "lead"):
        e = str(d.get("email") or "").strip().lower()
        if e:
            return "email:" + e
        ph, nm = _digits(d.get("phone")), _norm_name(name)
        return f"namephone:{nm}:{ph}" if nm and ph else None
    nm = _norm_name(name)
    return "name:" + nm if nm else None


@service.tx
def find_duplicates(ctx, api_name, limit=100):
    o = service._obj(api_name)
    q = access.visible_q(ctx, o, "read")
    if q is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    fields = service._fields(o)
    acc = access.field_access(ctx, fields)
    groups = {}
    for r in Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(q).order_by("created_at")[:20000]:
        k = _dup_key(api_name, r.data or {}, r.name)
        if k:
            groups.setdefault(k, []).append(r)
    out = []
    owners = service._owner_names([r for g in groups.values() if len(g) > 1 for r in g])
    for k, g in groups.items():
        if len(g) < 2:
            continue
        out.append({"key": k.split(":", 1)[1] or k, "reason": {"email": "Same email", "namephone": "Same name and phone", "name": "Same name"}[k.split(":", 1)[0]],
                    "records": [service._ser(r, owners, acc) for r in g]})
        if len(out) >= limit:
            break
    return {"object": api_name, "groups": out, "columns": [c for c in o.list_columns if acc.get(c, (False, False))[0]][:5]}


@service.tx
def merge(ctx, api_name, master_id, duplicate_ids, ip=None):
    """Keep `master`, copy values it lacks from the duplicates (first duplicate wins), re-point every lookup that
    referred to a duplicate to the master, then move the duplicates to the recycle state (soft delete)."""
    o = service._obj(api_name)
    ids = [str(i) for i in duplicate_ids if str(i) != str(master_id)]
    if not ids:
        raise ApiError(422, "validation", "Choose at least one duplicate to merge.")
    if not access.object_perm(ctx, o).delete:
        raise ApiError(403, "forbidden", "You need delete permission to merge records.")
    master = service._record_or_error(ctx, o, master_id, "edit")
    dups = [service._record_or_error(ctx, o, i, "edit") for i in ids]
    from . import automation
    for r in [master] + dups:
        automation.assert_unlocked(r.id)
    fields = service._fields(o)
    acc = access.field_access(ctx, fields)
    new = dict(master.data or {})
    filled = []
    for d in dups:
        for k, v in (d.data or {}).items():
            if new.get(k) in (None, "") and v not in (None, "") and acc.get(k, (False, False))[1]:
                new[k] = v
                filled.append(k)
    repointed = 0
    for f in FieldDef.objects.filter(lookup_object_id=o.id):
        for r in Record.objects.filter(object_def_id=f.object_def_id, deleted_at__isnull=True, **{f"data__{f.api_name}__in": ids}):
            r.data = {**r.data, f.api_name: str(master.id)}
            r.save(update_fields=["data", "updated_at"])
            repointed += 1
    if new != master.data:
        master.data, master.updated_by_id = new, ctx.user_id
        master.save()
    now = timezone.now()
    for d in dups:
        d.deleted_at = now
        d.save(update_fields=["deleted_at"])
    audit(ctx.tenant_id, "record.merge", actor=ctx.user_id, object_type=api_name, record_id=master.id,
          detail={"merged": ids, "filled_fields": sorted(set(filled)), "repointed": repointed}, ip=ip)
    return {"master_id": str(master.id), "merged": len(dups), "filled_fields": sorted(set(filled)), "repointed": repointed}
