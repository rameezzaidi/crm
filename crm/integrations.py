"""Phase 8 - API keys, the public API identity, and webhooks (signed, retried, SSRF-safe)."""
import hashlib
import hmac
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.sessions import AuthContext
from core.audit import audit
from core.crypto import decrypt_secret, encrypt_secret, random_token, sha256
from core.errors import ApiError
from core.models import Profile, User
from core.tenancy import tenant_tx

from . import service
from .models import ApiKey, ObjectDef, Webhook, WebhookDelivery

EVENTS = ["record.created", "record.updated", "record.deleted"]
MAX_ATTEMPTS = 5
_KEY = re.compile(r"^tigk_([0-9a-f-]{36})_([A-Za-z0-9_-]{43})$", re.I)


def _admin(ctx):
    service._need_setup(ctx)


# ------------------------------------------------------------------ API keys
def key_json(k, user_email=""):
    return {"id": str(k.id), "name": k.name, "prefix": "tigk_…" + k.prefix, "user_id": str(k.user_id), "user": user_email, "scope": k.scope,
            "active": k.active, "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None, "created_at": k.created_at.isoformat()}


@service.tx
def list_keys(ctx):
    _admin(ctx)
    emails = dict(User.objects.values_list("id", "email"))
    return [key_json(k, emails.get(k.user_id, "")) for k in ApiKey.objects.order_by("-created_at")]


@service.tx
def create_key(ctx, *, name, user_id, scope="read", ip=None):
    _admin(ctx)
    u = User.objects.filter(id=user_id, status="active").first()
    if not u:
        raise ApiError(422, "validation", "Choose an active user.", fields={"user_id": "Unknown user."})
    if scope not in ("read", "write") or not name.strip():
        raise ApiError(422, "validation", "Give the key a name and a scope.", fields={"name": "Required."})
    secret = random_token(32)
    token = f"tigk_{ctx.tenant_id}_{secret}"
    k = ApiKey.objects.create(tenant_id=ctx.tenant_id, name=name.strip()[:120], prefix=secret[:6], key_hash=sha256(token), user_id=u.id, scope=scope)
    audit(ctx.tenant_id, "apikey.create", actor=ctx.user_id, detail={"name": k.name, "user": u.email, "scope": scope}, ip=ip)
    return {**key_json(k, u.email), "key": token}  # the only time the key is visible


@service.tx
def set_key_active(ctx, key_id, active, ip=None):
    _admin(ctx)
    k = ApiKey.objects.filter(id=key_id).first()
    if not k:
        raise ApiError(404, "not_found", "Key not found.")
    k.active = bool(active)
    k.save(update_fields=["active"])
    audit(ctx.tenant_id, "apikey.toggle", actor=ctx.user_id, detail={"name": k.name, "active": k.active}, ip=ip)
    return key_json(k)


@service.tx
def delete_key(ctx, key_id, ip=None):
    _admin(ctx)
    k = ApiKey.objects.filter(id=key_id).first()
    if not k:
        raise ApiError(404, "not_found", "Key not found.")
    k.delete()
    audit(ctx.tenant_id, "apikey.delete", actor=ctx.user_id, detail={"name": k.name}, ip=ip)


def context_for_key(bearer):
    """Authorization header value -> (AuthContext of the key's user, scope) or None. The key acts with that user's rights."""
    m = _KEY.match((bearer or "").removeprefix("Bearer ").strip())
    if not m:
        return None
    tenant_id = m.group(1).lower()
    with tenant_tx(tenant_id):
        k = ApiKey.objects.filter(key_hash=sha256(m.group(0))).first()
        if not k or not k.active:
            return None
        u = User.objects.filter(id=k.user_id).first()
        if not u or u.status != "active":
            return None
        p = Profile.objects.get(id=u.profile_id)
        if not k.last_used_at or timezone.now() - k.last_used_at > timedelta(minutes=5):
            ApiKey.objects.filter(id=k.id).update(last_used_at=timezone.now())
        return AuthContext(tenant_id=tenant_id, session_id="apikey:" + str(k.id), mfa_verified=True, user_id=str(u.id), email=u.email,
                           full_name=u.full_name, mfa_enabled=u.mfa_enabled, profile_name=p.name, permissions=p.system_permissions or {},
                           require_mfa=False, profile_id=str(u.profile_id), role_id=str(u.role_id) if u.role_id else None), k.scope


# ------------------------------------------------------------------ webhooks
def check_url(url):
    """https only, and the host must not resolve to a private / loopback / link-local address (SSRF guard)."""
    u = urlparse(url or "")
    allow = settings.WEBHOOK_ALLOW_PRIVATE
    if u.scheme != "https" and not (allow and u.scheme == "http"):
        raise ApiError(422, "validation", "The address must start with https://", fields={"url": "Use https."})
    if not u.hostname:
        raise ApiError(422, "validation", "Enter a full address.", fields={"url": "Invalid."})
    if allow:
        return
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ApiError(422, "validation", "That host name cannot be found.", fields={"url": "Unknown host."})
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise ApiError(422, "validation", "Addresses inside private networks are not allowed.", fields={"url": "Private address."})


def hook_json(h):
    return {"id": str(h.id), "name": h.name, "url": h.url, "events": h.events, "object": h.object_api, "active": h.active, "created_at": h.created_at.isoformat()}


@service.tx
def list_hooks(ctx):
    _admin(ctx)
    return [hook_json(h) for h in Webhook.objects.order_by("name")]


@service.tx
def create_hook(ctx, *, name, url, events, object="", ip=None):
    _admin(ctx)
    if not name.strip():
        raise ApiError(422, "validation", "Give the webhook a name.", fields={"name": "Required."})
    events = [e for e in events if e in EVENTS]
    if not events:
        raise ApiError(422, "validation", "Choose at least one event.", fields={"events": "Required."})
    if object and not ObjectDef.objects.filter(api_name=object).exists():
        raise ApiError(422, "validation", "Unknown object.", fields={"object": "Unknown object."})
    check_url(url)
    secret = "whsec_" + random_token(24)
    h = Webhook.objects.create(tenant_id=ctx.tenant_id, name=name.strip()[:120], url=url.strip(), events=events, object_api=object, secret=encrypt_secret(secret, "webhook"))
    audit(ctx.tenant_id, "webhook.create", actor=ctx.user_id, detail={"name": h.name, "url": h.url}, ip=ip)
    return {**hook_json(h), "secret": secret}  # shown once


@service.tx
def set_hook_active(ctx, hook_id, active, ip=None):
    _admin(ctx)
    h = Webhook.objects.filter(id=hook_id).first()
    if not h:
        raise ApiError(404, "not_found", "Webhook not found.")
    h.active = bool(active)
    h.save(update_fields=["active"])
    return hook_json(h)


@service.tx
def delete_hook(ctx, hook_id, ip=None):
    _admin(ctx)
    h = Webhook.objects.filter(id=hook_id).first()
    if not h:
        raise ApiError(404, "not_found", "Webhook not found.")
    h.delete()
    audit(ctx.tenant_id, "webhook.delete", actor=ctx.user_id, detail={"name": h.name}, ip=ip)


@service.tx
def list_deliveries(ctx, limit=100):
    _admin(ctx)
    names = dict(Webhook.objects.values_list("id", "name"))
    return [{"id": str(d.id), "webhook": names.get(d.webhook_id, ""), "event": d.event, "object": d.object_api, "status": d.status, "attempts": d.attempts,
             "response_code": d.response_code, "error": d.error, "created_at": d.created_at.isoformat()}
            for d in WebhookDelivery.objects.order_by("-created_at")[:limit]]


@service.tx
def send_test(ctx, hook_id):
    _admin(ctx)
    h = Webhook.objects.filter(id=hook_id).first()
    if not h:
        raise ApiError(404, "not_found", "Webhook not found.")
    WebhookDelivery.objects.create(tenant_id=ctx.tenant_id, webhook_id=h.id, event="ping", object_api="", payload={"event": "ping", "message": "Hello from TIG CRM"})
    return deliver_pending(ctx.tenant_id, in_tx=True)


def emit(ctx, event, api_name, rec):
    """Queue deliveries for matching webhooks. Called inside the save's transaction; a problem here never blocks a save."""
    try:
        with transaction.atomic():
            hooks = [h for h in Webhook.objects.filter(active=True) if event in h.events and (not h.object_api or h.object_api == api_name)]
            if not hooks:
                return
            payload = {"event": event, "object": api_name, "record": rec, "occurred_at": timezone.now().isoformat(), "by": ctx.email}
            for h in hooks:
                WebhookDelivery.objects.create(tenant_id=ctx.tenant_id, webhook_id=h.id, event=event, object_api=api_name,
                                               record_id=rec.get("id"), payload=payload)
    except Exception:  # noqa: BLE001
        pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def sign(secret, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def deliver_pending(tenant_id, limit=50, in_tx=False):
    """Send due deliveries of one tenant; failures retry with back-off (1, 2, 4, 8 minutes) then are marked failed."""
    def run():
        sent = failed = 0
        for d in WebhookDelivery.objects.filter(status="pending", next_attempt_at__lte=timezone.now()).order_by("created_at")[:limit]:
            h = Webhook.objects.filter(id=d.webhook_id).first()
            d.attempts += 1
            try:
                if not h or not h.active:
                    raise RuntimeError("Webhook is switched off or deleted.")
                check_url(h.url)
                body = json.dumps({**d.payload, "delivery_id": str(d.id)}, default=str).encode()
                req = urllib.request.Request(h.url, data=body, method="POST", headers={
                    "Content-Type": "application/json", "User-Agent": "TIG-CRM-Webhook/1", "X-TIG-Event": d.event,
                    "X-TIG-Delivery": str(d.id), "X-TIG-Signature": sign(decrypt_secret(h.secret, "webhook"), body)})
                with urllib.request.build_opener(_NoRedirect).open(req, timeout=5) as resp:
                    d.response_code = resp.status
                d.status, d.error = "sent", ""
                sent += 1
            except urllib.error.HTTPError as e:
                d.response_code, d.error = e.code, f"HTTP {e.code}"
            except (urllib.error.URLError, OSError, RuntimeError, ApiError, ValueError) as e:
                d.error = (getattr(e, "message", None) or str(getattr(e, "reason", e)))[:290]
            if d.status != "sent":
                if d.attempts >= MAX_ATTEMPTS or isinstance(d.error, str) and d.error.startswith("Webhook is switched off"):
                    d.status = "failed"
                    failed += 1
                else:
                    d.next_attempt_at = timezone.now() + timedelta(minutes=2 ** (d.attempts - 1))
            d.save()
        return {"sent": sent, "failed": failed}
    if in_tx:
        return run()
    with tenant_tx(tenant_id):
        return run()
