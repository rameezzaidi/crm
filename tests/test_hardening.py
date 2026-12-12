"""Phase 10: security headers, request limits, CSRF, backups, security self-check, and performance at volume."""
import json
import time
from io import StringIO

import pytest
from django.core.management import call_command
from django.test import Client

from core.tenancy import tenant_tx
from crm import analytics, dataio
from crm import service as crm
from crm.models import ObjectDef, Record


def test_security_headers_everywhere(world):
    c = Client()
    for path in ("/", "/api/v1/health", "/track/acme"):
        r = c.get(path)
        assert r["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r["Content-Security-Policy"] and r["X-Content-Type-Options"] == "nosniff"
        assert r["Cross-Origin-Opener-Policy"] == "same-origin" and "Permissions-Policy" in r
    assert "script-src 'self'" in c.get("/").get("Content-Security-Policy") and "unsafe-inline" not in c.get("/")["Content-Security-Policy"]
    assert c.get("/api/v1/me")["Cache-Control"] == "no-store"


def test_unauthenticated_and_csrf_and_size_limits(world):
    c = Client(enforce_csrf_checks=True)
    assert c.get("/api/v1/objects").status_code == 401
    assert c.post("/api/v1/auth/login", "{}", content_type="application/json").status_code in (403, 400)  # no CSRF token
    big = "x" * (5 * 1024 * 1024)
    r = Client().post("/api/v1/auth/login", json.dumps({"tenant": "acme", "email": "a@b.c", "password": big}), content_type="application/json")
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"
    # API keys are accepted only in the Authorization header, never in the URL
    assert Client().get("/api/public/v1/account/records?key=tigk_x").status_code == 401


def test_api_key_cannot_escape_its_user_or_set_owner(world):
    from crm import integrations
    a = world.admin
    bob = world.add_user("bob@acme.test")
    k = integrations.create_key(a, name="rw", user_id=bob.user_id, scope="write")
    c = Client()
    r = c.post("/api/public/v1/account/records", json.dumps({"data": {"name": "X", "owner_id": a.user_id}}), content_type="application/json", HTTP_AUTHORIZATION="Bearer " + k["key"])
    assert r.status_code in (201, 422)
    if r.status_code == 201:
        assert r.json()["owner_id"] == bob.user_id
    assert c.get("/api/v1/objects", HTTP_AUTHORIZATION="Bearer " + k["key"]).status_code == 401  # keys do not work on the browser API


def test_stored_script_is_data_not_markup(world):
    a = world.admin
    x = crm.create_record(a, "account", {"name": "<script>alert(1)</script>"})
    assert crm.get_record(a, "account", x["id"])["name"] == "<script>alert(1)</script>"  # stored verbatim; pages render it with textContent
    import pathlib
    for js in pathlib.Path("static/js").glob("*.js"):
        src = js.read_text()
        assert "innerHTML" not in src and "document.write" not in src and "eval(" not in src, js.name


def test_security_check_passes_on_a_good_install(world):
    out = StringIO()
    call_command("securitycheck", stdout=out)
    text = out.getvalue()
    assert "[FAIL]" not in text and "FORCED row-level security" in text and "[PASS] Every table" in text


def test_backup_is_verified_and_old_ones_removed(world, tmp_path):
    import shutil
    if not shutil.which("pg_dump"):
        pytest.skip("pg_dump not installed")
    out = StringIO()
    for _ in range(3):
        call_command("backupdb", dir=str(tmp_path), keep=2, stdout=out)
        time.sleep(1.1)
    files = sorted(tmp_path.glob("tigcrm-*.dump"))
    assert len(files) == 2 and all(f.stat().st_size > 1000 for f in files) and "verified" in out.getvalue()


def test_performance_at_volume(world):
    """20,000 contacts: list, search, filter, sort, report and duplicate scan must stay fast (indexes from migration 0007)."""
    a = world.admin
    with tenant_tx(a.tenant_id):
        o = ObjectDef.objects.get(api_name="contact")
        Record.objects.bulk_create([Record(tenant_id=a.tenant_id, object_def_id=o.id, owner_id=a.user_id, name=f"Person {i} Khan",
                                           data={"name": f"Person {i} Khan", "email": f"p{i}@mail{i % 500}.test", "title": "Buyer" if i % 3 else "Manager"}) for i in range(20000)], batch_size=2000)
        from django.db import connection
        with connection.cursor() as cur:
            cur.execute("analyze records")

    def timed(label, fn, limit):
        t = time.perf_counter()
        r = fn()
        dt = time.perf_counter() - t
        print(f"PERF {label}: {dt * 1000:.0f} ms")
        assert dt < limit, f"{label} took {dt:.2f}s"
        return r
    page = timed("list page 1", lambda: crm.list_records(a, "contact", page=1, page_size=25), 1.0)
    assert page["total"] == 20000
    assert timed("search", lambda: crm.list_records(a, "contact", q="Person 19999"), 1.5)["total"] >= 1
    assert timed("filter by email", lambda: crm.list_records(a, "contact", filters={"email": "p77@mail77.test"}), 1.5)["total"] == 1
    timed("sort by name, page 400", lambda: crm.list_records(a, "contact", sort="name", page=400, page_size=25), 1.5)
    rep = analytics.create_report(a, object="contact", name="By title", group_by="title")
    out = timed("report over 5000-record cap", lambda: analytics.run_report(a, rep["id"]), 3.0)
    assert out["truncated"] and out["count"] == 5000
    d = timed("duplicate scan (20k)", lambda: dataio.find_duplicates(a, "contact"), 8.0)
    assert d["groups"] == []
