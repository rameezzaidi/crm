"""Phase 6 - activities (tasks, events, calendar) and email (compose, outbox, inbound)."""
import email as emaillib
import hmac
import re
from datetime import date, datetime, timedelta
from email import policy
from email.utils import parseaddr

from django.utils import timezone

from core.audit import audit
from core.crypto import random_token, sha256
from core.errors import ApiError
from core.models import OutboxEmail, Tenant, User

from . import access, service
from .models import ObjectDef, Record

RELATED = ["account", "contact", "lead", "opportunity", "case"]
_CASE_NO = re.compile(r"\bC-\d{6}\b")


def _visible(ctx, api_name):
    o = service._obj(api_name)
    q = access.visible_q(ctx, o, "read")
    if q is None:
        raise ApiError(403, "forbidden", "You do not have access to this object.")
    return o, Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True).filter(q)


def _lookup_names(ids):
    return {str(r.id): r.name for r in Record.objects.filter(id__in=[i for i in ids if i])}


def _item(kind, r, title_field_start):
    d = r.data or {}
    rel = next(((k, d[k]) for k in RELATED if d.get(k)), None)
    return {"kind": kind, "id": str(r.id), "title": r.name, "start": d.get(title_field_start), "end": d.get("end"),
            "status": d.get("status"), "due_date": d.get("due_date"), "priority": d.get("priority"), "type": d.get("type"),
            "related_object": rel[0] if rel else None, "related_id": rel[1] if rel else None}


@service.tx
def calendar(ctx, start, end, scope="mine"):
    """Events starting in [start, end) and tasks due in [start, end). Dates are YYYY-MM-DD (max 62 days)."""
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise ApiError(422, "validation", "Use dates like 2026-12-01.", fields={"from": "Invalid date."})
    if e <= s or (e - s).days > 62:
        raise ApiError(422, "validation", "Choose a range of 1 to 62 days.", fields={"to": "Invalid range."})
    items = []
    _, ev = _visible(ctx, "event")
    _, tk = _visible(ctx, "task")
    if scope != "all":
        ev, tk = ev.filter(owner_id=ctx.user_id), tk.filter(owner_id=ctx.user_id)
    for r in ev.filter(data__start__gte=s.isoformat(), data__start__lt=e.isoformat()).order_by("data__start")[:500]:
        items.append(_item("event", r, "start"))
    for r in tk.filter(data__due_date__gte=s.isoformat(), data__due_date__lt=e.isoformat()).order_by("data__due_date")[:500]:
        it = _item("task", r, "due_date")
        it["end"] = None
        items.append(it)
    return {"from": s.isoformat(), "to": e.isoformat(), "items": items}


@service.tx
def agenda(ctx):
    """What needs attention: overdue and today's open tasks, upcoming tasks, events in the next 7 days."""
    today = timezone.localdate()
    _, tk = _visible(ctx, "task")
    _, ev = _visible(ctx, "event")
    tk = tk.filter(owner_id=ctx.user_id)  # (not .exclude(): a JSON key that is missing would drop the row in SQL)
    mine = [_item("task", r, "due_date") for r in tk.order_by("data__due_date")[:600] if (r.data or {}).get("status") != "Completed"][:300]
    ev = ev.filter(owner_id=ctx.user_id, data__start__gte=today.isoformat(), data__start__lt=(today + timedelta(days=8)).isoformat())
    events = [_item("event", r, "start") for r in ev.order_by("data__start")[:100]]
    t0 = today.isoformat()
    return {"today": t0,
            "overdue": [t for t in mine if t["due_date"] and t["due_date"] < t0],
            "due_today": [t for t in mine if t["due_date"] == t0],
            "upcoming": [t for t in mine if t["due_date"] and t["due_date"] > t0],
            "no_date": [t for t in mine if not t["due_date"]],
            "events": events}


@service.tx
def complete_task(ctx, task_id, ip=None):
    return service.update_record(ctx, "task", task_id, {"status": "Completed"}, ip=ip)


@service.tx
def related(ctx, api_name, record_id):
    """Open tasks, upcoming events and emails linked to a record (only what the viewer may see)."""
    if api_name not in RELATED:
        return {"tasks": [], "events": [], "emails": []}
    service._record_or_error(ctx, service._obj(api_name), record_id)
    rid = str(record_id)
    out = {}
    for key, obj, order in (("tasks", "task", "data__due_date"), ("events", "event", "-data__start"), ("emails", "email_message", "-created_at")):
        try:
            _, qs = _visible(ctx, obj)
        except ApiError:
            out[key] = []
            continue
        out[key] = [{"id": str(r.id), "title": r.name, "status": (r.data or {}).get("status"), "due_date": (r.data or {}).get("due_date"),
                     "start": (r.data or {}).get("start"), "direction": (r.data or {}).get("direction"),
                     "when": (r.data or {}).get("sent_at") or r.created_at.isoformat()}
                    for r in qs.filter(**{f"data__{api_name}": rid}).order_by(order)[:20]]
    return out


# ------------------------------------------------------------------ outgoing email
@service.tx
def send_email(ctx, *, to, subject, body, related_object=None, related_id=None, ip=None):
    """Queues the mail in the outbox and keeps a copy on the record's timeline. Sending itself is done by
    `python manage.py sendoutbox` (or runworker) when SMTP is configured; until then the mail stays queued."""
    subject, body = subject.strip(), body.strip()
    if not subject:
        raise ApiError(422, "validation", "Write a subject.", fields={"subject": "Required."})
    data = {"name": subject[:255], "direction": "Outbound", "status": "Queued", "from_address": ctx.email, "to_address": to,
            "sent_at": timezone.now().isoformat(), "body": body}
    if related_object:
        if related_object not in RELATED:
            raise ApiError(422, "validation", "Cannot link an email to that object.")
        service._record_or_error(ctx, service._obj(related_object), related_id)
        data[related_object] = str(related_id)
    ob = OutboxEmail.objects.create(tenant_id=ctx.tenant_id, to_address=to, subject=subject[:255], body_text=body, status="queued")
    data["outbox_id"] = str(ob.pk)
    rec = service.create_record(ctx, "email_message", data, ip=ip)
    audit(ctx.tenant_id, "email.queue", actor=ctx.user_id, object_type="email_message", record_id=rec["id"], detail={"to": to}, ip=ip)
    return rec


def send_queued(tenant_id, limit=50):
    """Send queued OutboxEmail rows for one tenant. Returns (sent, failed). Needs EMAIL_HOST."""
    from django.conf import settings
    from django.core.mail import get_connection, send_mail
    from core.tenancy import tenant_tx
    if not settings.EMAIL_HOST:
        return 0, 0
    sent = failed = 0
    with tenant_tx(tenant_id):
        conn = get_connection(timeout=15)
        for ob in OutboxEmail.objects.filter(status="queued").order_by("created_at")[:limit]:
            try:
                send_mail(ob.subject, ob.body_text, settings.DEFAULT_FROM_EMAIL, [ob.to_address], connection=conn)
                ob.status, sent = "sent", sent + 1
            except Exception:  # noqa: BLE001 - any SMTP problem marks the mail failed, never crashes the worker
                ob.status, failed = "failed", failed + 1
            ob.save(update_fields=["status"])
            for r in Record.objects.filter(data__outbox_id=str(ob.pk)):
                r.data = {**r.data, "status": "Sent" if ob.status == "sent" else "Failed"}
                r.save(update_fields=["data"])
    return sent, failed


# ------------------------------------------------------------------ incoming email
@service.tx
def new_inbound_token(ctx, ip=None):
    if not ctx.can("manage_setup"):
        raise ApiError(403, "forbidden", "Only administrators can change setup.")
    token = random_token(32)
    t = Tenant.objects.get(id=ctx.tenant_id)
    st = dict(t.settings or {})
    st["email"] = {**(st.get("email") or {}), "inbound_hash": sha256(token)}
    t.settings = st
    t.save(update_fields=["settings"])
    audit(ctx.tenant_id, "email.inbound_token", actor=ctx.user_id, ip=ip)
    return token


def inbound_token_set(tenant_id):
    return bool(((Tenant.objects.get(id=tenant_id).settings or {}).get("email") or {}).get("inbound_hash"))


def check_inbound_token(tenant_id, token):
    h = ((Tenant.objects.get(id=tenant_id).settings or {}).get("email") or {}).get("inbound_hash")
    return bool(h and token and hmac.compare_digest(h, sha256(token)))


def ingest(tenant_id, *, from_address, to_address="", subject="", body="", when=None):
    """Store an incoming email on the matching contact / lead (by sender address) and, if the subject holds a
    case number like C-000012, on that case. Runs inside tenant_tx. Returns the new record id."""
    sender = parseaddr(from_address)[1].lower()
    if not sender or "@" not in sender:
        raise ApiError(422, "validation", "The sender address is missing.", fields={"from": "Required."})
    eml = ObjectDef.objects.filter(api_name="email_message").first()
    if not eml:
        raise ApiError(404, "not_found", "Email object is not set up. Run: python manage.py tigmigrate")
    data = {"name": (subject or "(no subject)").strip()[:255], "direction": "Inbound", "status": "Received", "from_address": sender,
            "to_address": to_address[:500], "sent_at": (when or timezone.now()).isoformat(), "body": body[:20000]}
    owner = None
    for obj in ("contact", "lead"):
        o = ObjectDef.objects.filter(api_name=obj).first()
        m = o and Record.objects.filter(object_def_id=o.id, deleted_at__isnull=True, data__email__iexact=sender).first()
        if m:
            data[obj] = str(m.id)
            owner = owner or m.owner_id
            if obj == "contact" and (m.data or {}).get("account"):
                data["account"] = m.data["account"]
            break
    cn = _CASE_NO.search(subject or "")
    if cn:
        co = ObjectDef.objects.filter(api_name="case").first()
        c = co and Record.objects.filter(object_def_id=co.id, deleted_at__isnull=True, data__case_number=cn.group(0)).first()
        if c:
            data["case"] = str(c.id)
            owner = owner or c.owner_id
    if not owner:
        owner = User.objects.filter(status="active").order_by("created_at").values_list("id", flat=True).first()
    r = Record.objects.create(tenant_id=tenant_id, object_def_id=eml.id, owner_id=owner, name=data["name"], data=data)
    audit(tenant_id, "email.inbound", object_type="email_message", record_id=r.id, detail={"from": sender})
    return str(r.id)


def parse_raw(raw: bytes):
    msg = emaillib.message_from_bytes(raw, policy=policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    body = part.get_content() if part else ""
    when = None
    try:
        when = emaillib.utils.parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
    except (TypeError, ValueError):
        pass
    return dict(from_address=str(msg["From"] or ""), to_address=str(msg["To"] or ""), subject=str(msg["Subject"] or ""), body=str(body), when=when)
