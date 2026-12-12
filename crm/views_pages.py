from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.views_pages import _guard, _shell
from core.errors import ApiError

from . import service as s


def _page(request, template, active, *, api_name=None, record_id=None, setup=False, extra=None):
    ctx, r = _guard(request, permission="manage_setup" if setup else None)
    if r:
        return r
    data = {"api_name": api_name, "record_id": str(record_id) if record_id else ""}
    if api_name:
        try:
            meta = s.object_meta(ctx, api_name)
        except ApiError:
            return render(request, "workspace/forbidden.html", {"ctx": ctx, "theme": "light"}, status=404)
        data["obj"] = meta
    data.update(extra or {})
    return _shell(request, template, ctx, active, data)


@ensure_csrf_cookie
def list_page(request, api_name):
    return _page(request, "workspace/records_list.html", "o:" + api_name, api_name=api_name)


@ensure_csrf_cookie
def new_page(request, api_name):
    return _page(request, "workspace/record.html", "o:" + api_name, api_name=api_name, extra={"mode": "new"})


@ensure_csrf_cookie
def record_page(request, api_name, record_id):
    return _page(request, "workspace/record.html", "o:" + api_name, api_name=api_name, record_id=record_id, extra={"mode": "view"})


@ensure_csrf_cookie
def objects_page(request):
    return _page(request, "workspace/setup_objects.html", "objects", setup=True)


@ensure_csrf_cookie
def object_setup_page(request, api_name):
    return _page(request, "workspace/setup_object.html", "objects", api_name=api_name, setup=True)


@ensure_csrf_cookie
def roles_page(request):
    return _page(request, "workspace/setup_roles.html", "roles", setup=True)


@ensure_csrf_cookie
def permissions_page(request):
    return _page(request, "workspace/setup_permissions.html", "permissions", setup=True)


@ensure_csrf_cookie
def sharing_page(request):
    return _page(request, "workspace/setup_sharing.html", "sharing", setup=True)


@ensure_csrf_cookie
def pipeline_page(request):
    return _page(request, "workspace/pipeline.html", "pipeline")


@ensure_csrf_cookie
def service_console_page(request):
    return _page(request, "workspace/service_console.html", "service")


@ensure_csrf_cookie
def approvals_page(request):
    return _page(request, "workspace/approvals.html", "approvals")


@ensure_csrf_cookie
def automation_page(request):
    return _page(request, "workspace/setup_automation.html", "automation", setup=True)


@ensure_csrf_cookie
def activities_page(request):
    return _page(request, "workspace/activities.html", "activities")


@ensure_csrf_cookie
def reports_page(request):
    return _page(request, "workspace/reports.html", "reports")


@ensure_csrf_cookie
def dashboards_page(request):
    return _page(request, "workspace/dashboards.html", "dashboards")


@ensure_csrf_cookie
def data_page(request):
    return _page(request, "workspace/data.html", "data")


@ensure_csrf_cookie
def integrations_page(request):
    return _page(request, "workspace/setup_integrations.html", "integrations", setup=True)


@ensure_csrf_cookie
def logistics_page(request):
    return _page(request, "workspace/logistics.html", "logistics")


@ensure_csrf_cookie
def performance_page(request):
    return _page(request, "workspace/performance.html", "performance")


@ensure_csrf_cookie
def targets_page(request):
    return _page(request, "workspace/targets.html", "targets")


def track_page(request, slug):
    """Public shipment tracking page (no sign-in)."""
    from django.shortcuts import render
    return render(request, "track.html", {"slug": slug})
