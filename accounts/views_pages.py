import re

from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from core.models import Tenant
from core.tenancy import tenant_tx

from .sessions import SESSION_COOKIE, load_session

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _theme(request):
    v = request.COOKIES.get("theme")
    return v if v in ("light", "dark") else "light"   # light is the default look


def home(request):
    return redirect("/workspace" if request.COOKIES.get(SESSION_COOKIE) else "/login")


@ensure_csrf_cookie
def login_page(request):
    return render(request, "login.html", {"theme": _theme(request)})


@ensure_csrf_cookie
def forgot_page(request):
    return render(request, "forgot.html", {"theme": _theme(request)})


@ensure_csrf_cookie
def reset_page(request):
    return render(request, "reset.html", {"theme": _theme(request), "token": request.GET.get("token", "")})


def _guard(request, *, permission=None, allow_enrolment=False):
    """Returns (ctx, redirect_response)."""
    ctx = load_session(request.COOKIES.get(SESSION_COOKIE))
    if not ctx:
        return None, redirect("/login")
    if ctx.mfa_enabled and not ctx.mfa_verified:
        return None, redirect("/login?mfa=1")
    if ctx.mfa_enrolment_required and not allow_enrolment:
        return None, redirect("/workspace/security")
    if permission and not ctx.can(permission):
        return None, redirect("/workspace")
    return ctx, None


# (group label, icon, [(kind, label-or-api, href, active-key)]) kind: "page" always shown, "obj" shown when the user can read that object
NAV = [
    ("Overview", "i-home", [("page", "Performance", "/workspace/performance", "performance"), ("page", "Targets", "/workspace/targets", "targets"),
                            ("page", "Admin overview", "/workspace", "home"), ("page", "Dashboards", "/workspace/dashboards", "dashboards"),
                            ("page", "Reports", "/workspace/reports", "reports")]),
    ("Sales", "i-briefcase", [("page", "Sales pipeline", "/workspace/sales/pipeline", "pipeline"), ("obj", "lead"), ("obj", "account"), ("obj", "contact"),
                              ("obj", "opportunity"), ("obj", "quote"), ("obj", "product")]),
    ("Marketing", "i-megaphone", [("obj", "campaign"), ("obj", "campaign_member"), ("page", "Import & duplicates", "/workspace/data", "data")]),
    ("Service", "i-headset", [("page", "Service console", "/workspace/service/console", "service"), ("obj", "case"), ("obj", "case_comment"),
                              ("obj", "knowledge_article"), ("page", "Approvals", "/workspace/approvals", "approvals")]),
    ("Logistics", "i-truck", [("page", "Logistics console", "/workspace/logistics", "logistics"), ("obj", "shipment"), ("obj", "freight_quote"),
                              ("obj", "customs_entry"), ("obj", "licence"), ("obj", "shipment_event")]),
    ("Activities", "i-calendar", [("page", "Calendar and agenda", "/workspace/activities", "activities"), ("obj", "task"), ("obj", "event"), ("obj", "email_message")]),
]
CREATE_MENU = [("lead", "Lead", "i-userplus"), ("opportunity", "Opportunity", "i-trend"), ("account", "Account", "i-briefcase"), ("contact", "Contact", "i-users"),
               ("task", "Task", "i-calendar"), ("event", "Event", "i-calendar"), ("case", "Case", "i-headset"), ("quote", "Quote", "i-file"),
               ("shipment", "Shipment", "i-truck"), ("freight_quote", "Freight quote", "i-truck")]


def _nav(ctx, objects, show_targets, active):
    by_api = {o["api_name"]: o for o in objects}
    placed, groups = set(), []
    is_admin = bool(ctx.can("manage_users") or ctx.can("manage_setup") or ctx.can("view_audit"))
    for label, icon, items in NAV:
        out = []
        for it in items:
            if it[0] == "page":
                if it[3] == "targets" and not show_targets:
                    continue
                if it[3] == "home" and not is_admin:
                    continue
                out.append({"label": it[1], "href": it[2], "key": it[3]})
            elif it[1] in by_api:
                placed.add(it[1])
                o = by_api[it[1]]
                out.append({"label": o["plural_label"], "href": "/workspace/o/" + it[1], "key": "o:" + it[1]})
        if out:
            groups.append({"label": label, "icon": icon, "items": out})
    rest = [o for o in objects if o["api_name"] not in placed]
    if rest:
        groups.append({"label": "More records", "icon": "i-layers", "items": [{"label": o["plural_label"], "href": "/workspace/o/" + o["api_name"], "key": "o:" + o["api_name"]} for o in rest]})
    setup = []
    if ctx.can("manage_setup"):
        setup += [("Objects & fields", "/workspace/setup/objects", "objects"), ("Roles", "/workspace/setup/roles", "roles"), ("Permissions", "/workspace/setup/permissions", "permissions"),
                  ("Settings", "/workspace/setup/settings", "settings"), ("Automation", "/workspace/setup/automation", "automation"),
                  ("Integrations", "/workspace/setup/integrations", "integrations"), ("Sharing rules", "/workspace/setup/sharing", "sharing")]
    if ctx.can("manage_users"):
        setup.append(("Users", "/workspace/setup/users", "users"))
    if ctx.can("view_audit"):
        setup.append(("Audit log", "/workspace/setup/audit", "audit"))
    if setup:
        groups.append({"label": "Setup", "icon": "i-sliders", "items": [{"label": a, "href": b, "key": c} for a, b, c in setup]})
    for g in groups:
        g["open"] = any(i["key"] == active for i in g["items"])
    create = [{"label": lab, "icon": ic, "href": f"/workspace/o/{api}/new"} for api, lab, ic in CREATE_MENU if api in by_api and by_api[api].get("permissions", {}).get("create")]
    return groups, create


def _shell(request, template, ctx, active, extra=None):
    with tenant_tx(ctx.tenant_id):
        tenant = Tenant.objects.get(id=ctx.tenant_id)
    from crm.service import list_objects
    with tenant_tx(ctx.tenant_id):
        from core.models import Role
        leads_team = bool(ctx.role_id) and Role.objects.filter(parent_id=ctx.role_id).exists()
    objects = list_objects(ctx)
    groups, create = _nav(ctx, objects, bool(ctx.can("manage_setup") or leads_team), active)
    data = {"ctx": ctx, "tenant": tenant, "active": active, "theme": _theme(request), "nav_objects": objects, "nav_groups": groups, "create_menu": create}
    data.update(extra or {})
    return render(request, template, data)


@ensure_csrf_cookie
def workspace(request):
    ctx, r = _guard(request)
    if r:
        return r
    if not (ctx.can("manage_users") or ctx.can("manage_setup") or ctx.can("view_audit")):
        return redirect("/workspace/performance")  # people who only work with the CRM start on their own target dashboard
    return _shell(request, "workspace/home.html", ctx, "home", {"roadmap": ROADMAP})


@ensure_csrf_cookie
def users_page(request):
    ctx, r = _guard(request, permission="manage_users")
    return r or _shell(request, "workspace/users.html", ctx, "users")


@ensure_csrf_cookie
def settings_page(request):
    ctx, r = _guard(request, permission="manage_setup")
    return r or _shell(request, "workspace/settings.html", ctx, "settings")


@ensure_csrf_cookie
def audit_page(request):
    ctx, r = _guard(request, permission="view_audit")
    return r or _shell(request, "workspace/audit.html", ctx, "audit")


@ensure_csrf_cookie
def security_page(request):
    ctx, r = _guard(request, allow_enrolment=True)
    return r or _shell(request, "workspace/security.html", ctx, "security")


def brand_css(request):
    """Tenant brand colour as a stylesheet so the page needs no inline styles (strict CSP)."""
    ctx = load_session(request.COOKIES.get(SESSION_COOKIE))
    colour = "#1d4ed8"
    if ctx:
        with tenant_tx(ctx.tenant_id):
            c = Tenant.objects.get(id=ctx.tenant_id).brand_primary
        if _HEX.match(c or ""):
            colour = c
    return HttpResponse(f":root{{--brand:{colour};}}\n", content_type="text/css")


ROADMAP = [
    ("1", "Foundation", "Tenants, sign-in, two-step verification, users, audit log", True),
    ("2", "Objects & access", "Custom objects, fields, roles, sharing rules, record pages", True),
    ("3", "Sales", "Leads, accounts, contacts, opportunities, pipeline, quotes", True),
    ("4", "Service", "Cases, queues, SLAs, knowledge base", True),
    ("5", "Automation", "Flows, approvals, validation rules", True),
    ("6", "Activities & email", "Tasks, events, calendar, email sync", True),
    ("7", "Marketing & data", "Campaigns, import/export, duplicate management", True),
    ("8", "Analytics & integration", "Reports, dashboards, API, webhooks, AI assist", True),
    ("9", "TIG industry pack", "Shipments, freight quotes, customs and logistics objects", True),
    ("10", "Hardening", "Performance, backups, penetration-test fixes", True),
]
