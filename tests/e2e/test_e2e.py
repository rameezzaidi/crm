"""Browser tests. Need: PostgreSQL + `playwright install chromium`. Run: pytest tests/e2e (uses database tigcrm_e2e)."""
import os
import subprocess
import sys
import time
import urllib.request

import pyotp
import pytest

playwright = pytest.importorskip("playwright.sync_api")

HOST = os.getenv("TEST_PG_HOST", "127.0.0.1:54329")
PORT = 8765
PW = "Strong-Pass-Phrase-42"
ENV = {**os.environ, "TIG_ENV": "test", "SECRET_KEY": "e2e-secret-key-e2e-secret-key-e2e-secret-key-0123456789",
       "APP_DB_PASSWORD": "app_pw_e2e", "DATABASE_URL": f"postgresql://tig_app:app_pw_e2e@{HOST}/tigcrm_e2e",
       "MIGRATION_DATABASE_URL": f"postgresql://postgres@{HOST}/tigcrm_e2e", "APP_URL": f"http://127.0.0.1:{PORT}",
       "ALLOWED_HOSTS": "127.0.0.1,localhost", "SEED_TENANT_SLUG": "tig", "SEED_ADMIN_EMAIL": "boss@tig.test",
       "SEED_ADMIN_PASSWORD": PW}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(scope="module")
def server():
    if os.path.exists("/tmp/e2e-mfa-secret"):
        os.remove("/tmp/e2e-mfa-secret")
    def run(*args):
        subprocess.run([sys.executable, "manage.py", *args], cwd=ROOT, env=ENV, check=True, capture_output=True)
    run("tigmigrate")
    subprocess.run([sys.executable, "-c", "import os,django;os.environ['DJANGO_SETTINGS_MODULE']='config.settings';django.setup();"
                    "from django.db import connection as c;cur=c.cursor();cur.execute('alter table audit_log disable trigger user');"
                    "cur.execute('truncate tenants cascade');cur.execute('alter table audit_log enable trigger user')"],
                   cwd=ROOT, env={**ENV, "DATABASE_URL": ENV["MIGRATION_DATABASE_URL"]}, check=True)
    run("seedtig")
    p = subprocess.Popen([sys.executable, "manage.py", "runserver", f"127.0.0.1:{PORT}", "--noreload"], cwd=ROOT, env=ENV,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/v1/health"); break
        except Exception:
            time.sleep(0.5)
    yield f"http://127.0.0.1:{PORT}"
    p.terminate()


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 800}, {"width": 390, "height": 800}])
def test_signin_mfa_users_audit(server, viewport):
    from playwright.sync_api import sync_playwright
    mobile = viewport["width"] < 600
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport=viewport).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(server + "/login")
        page.fill("[name=email]", "boss@tig.test"); page.fill("[name=password]", PW)
        page.click("#login-form button[type=submit]")
        if not os.path.exists("/tmp/e2e-mfa-secret"):
            # two-step sign-in is OPTIONAL: we land straight on the dashboard, then enable it voluntarily
            page.wait_for_url("**/workspace")
            page.goto(server + "/workspace/security")
            page.click("#mfa-start"); page.wait_for_selector("#mfa-secret:not(:empty)")
            secret = page.inner_text("#mfa-secret"); open("/tmp/e2e-mfa-secret", "w").write(secret)
            page.fill("#mfa-confirm [name=code]", pyotp.TOTP(secret).now()); page.click("#mfa-confirm button")
            page.wait_for_url("**/workspace")
        else:
            secret = open("/tmp/e2e-mfa-secret").read()
            page.wait_for_selector("#mfa-form:not([hidden])")  # MFA already on -> a code is demanded
            page.fill("#mfa-form [name=code]", pyotp.TOTP(secret).now()); page.click("#mfa-form button")
            page.wait_for_url("**/workspace")
        assert "Welcome back" in page.inner_text("h1")
        page.wait_for_selector("#chart svg"); page.wait_for_selector("#activity li strong")
        page.screenshot(path=f"/tmp/e2e-dash-{viewport['width']}.png")
        if mobile:
            page.click("#menu-btn")
        page.click(".sidebar nav >> text=Users")
        page.wait_for_url("**/setup/users")
        page.fill("#user-form [name=full_name]", "Sara Khan"); page.fill("#user-form [name=email]", f"sara{int(time.time())}@tig-group.com")
        page.click("#user-form button[type=submit]")
        page.wait_for_selector("#grid >> text=Sara Khan")
        page.goto(server + "/workspace/setup/audit"); page.wait_for_selector("#audit-grid >> text=user.create")
        page.click("#theme-toggle")   # light -> dark
        assert page.evaluate("document.documentElement.dataset.theme") == "dark"
        page.screenshot(path=f"/tmp/e2e-{viewport['width']}.png")
        page.click("#logout"); page.wait_for_url("**/login")
        assert not [e for e in errors if "Content Security" in e], errors
        b.close()


def _login(page, server):
    page.goto(server + "/login")
    page.fill("[name=email]", "boss@tig.test"); page.fill("[name=password]", PW)
    page.click("#login-form button[type=submit]")
    secret = open("/tmp/e2e-mfa-secret").read()
    page.wait_for_selector("#mfa-form:not([hidden]), [role=alert]:not([hidden])")
    if not page.locator("#mfa-form:not([hidden])").count():  # the sign-in limiter (10 per minute) is doing its job: wait and retry
        page.wait_for_timeout(62000)
        page.click("#login-form button[type=submit]")
        page.wait_for_selector("#mfa-form:not([hidden])")
    page.fill("#mfa-form [name=code]", pyotp.TOTP(secret).now()); page.click("#mfa-form button")
    page.wait_for_url("**/workspace")


def test_objects_records_roles_flow(server):
    """Admin builds a custom object with fields, creates/edits/shares a record, builds a role tree and a sharing rule."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1280, "height": 800}).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Content Security" in m.text else None)
        _login(page, server)
        # --- object manager
        page.goto(server + "/workspace/setup/objects")
        page.fill("#obj-form [name=label]", "Parcel"); page.fill("#obj-form [name=plural_label]", "Parcels")
        page.click("#obj-form button[type=submit]"); page.wait_for_url("**/setup/objects/parcel")
        page.fill("#field-form [name=label]", "Status"); page.select_option("#ftype", "picklist")
        page.fill("#field-form [name=picklist]", "Booked\nIn transit\nDelivered"); page.click("#field-form button[type=submit]")
        page.wait_for_selector("#fields >> text=status")
        page.fill("#field-form [name=label]", "Weight kg"); page.select_option("#ftype", "number")
        page.click("#field-form button[type=submit]"); page.wait_for_selector("#fields >> text=weight_kg")
        page.screenshot(path="/tmp/e2e-setup-object.png")
        # --- records
        page.goto(server + "/workspace/o/parcel")
        page.click("text=New parcel"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "SHP-1001"); page.select_option("#f_status", "In transit"); page.fill("#f_weight_kg", "1250")
        page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=SHP-1001")
        page.wait_for_selector("dd >> text=In transit")
        page.click("text=Edit"); page.select_option("#f_status", "Delivered"); page.click("#form button[type=submit]")
        page.wait_for_selector("dd >> text=Delivered")
        page.screenshot(path="/tmp/e2e-record.png")
        page.goto(server + "/workspace/o/parcel"); page.fill(".g-search", "1001")
        page.wait_for_selector(".g-table >> text=SHP-1001")
        # validation error is shown inline
        page.click("text=New parcel"); page.click("#form button[type=submit]")
        page.wait_for_selector("#form-error:not([hidden])")
        # --- standard objects exist for everyone
        page.goto(server + "/workspace/o/account"); page.wait_for_selector("#count")
        # --- roles
        page.goto(server + "/workspace/setup/roles")
        page.fill("#role-form [name=name]", "Sales Manager"); page.click("#role-form button[type=submit]")
        page.wait_for_selector("#tree >> text=Sales Manager")
        # --- settings: pick an accent colour, switch an option off
        page.goto(server + "/workspace/setup/settings"); page.wait_for_selector(".swatch")
        page.click('.swatch[aria-label="Emerald"]'); page.click("#save"); page.wait_for_selector("#saved:not([hidden])")
        page.screenshot(path="/tmp/e2e-settings.png")
        # --- permissions + sharing pages load
        page.goto(server + "/workspace/setup/permissions"); page.wait_for_selector("#matrix >> text=Parcel")
        page.goto(server + "/workspace/setup/sharing"); page.wait_for_selector("#defaults >> text=Parcel")
        page.screenshot(path="/tmp/e2e-permissions.png")
        assert not errors, errors
        b.close()


def test_sales_lead_convert_and_pipeline(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1280, "height": 800}).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Content Security" in m.text else None)
        _login(page, server)
        page.goto(server + "/workspace/o/lead/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Sara Khan"); page.fill("#f_company", "Khan Coffee"); page.fill("#f_estimated_value", "7500")
        page.select_option("#f_status", "Qualified")
        page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Sara Khan")
        page.click("text=Convert lead")
        page.wait_for_url("**/workspace/o/opportunity/*")
        page.wait_for_selector("dd >> text=Prospecting")
        page.goto(server + "/workspace/sales/pipeline"); page.wait_for_selector(".deal")
        page.select_option(".deal select", "Proposal")
        page.wait_for_selector('.col[data-stage="Proposal"] .deal')
        page.screenshot(path="/tmp/e2e-pipeline.png")
        assert not errors


def test_grid_pagination_filters_totals_export(server):
    """Report-style grid: pagination, column filter, sort, totals footer, column chooser, CSV export, no CSP errors."""
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1366, "height": 850}, accept_downloads=True).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        _login(page, server)
        # 30 opportunities through the API so the grid has several pages
        page.goto(server + "/workspace")
        page.evaluate("""async () => {
          const c = document.cookie.match(/csrftoken=([^;]+)/)[1], h = {'X-CSRFToken': c};
          const old = (await (await fetch('/api/v1/objects/opportunity/records?page_size=100')).json()).items;
          for (const o of old) await fetch('/api/v1/objects/opportunity/records/' + o.id, {method:'DELETE', headers:h});
          for (let i = 1; i <= 30; i++) await fetch('/api/v1/objects/opportunity/records', {method:'POST', headers:{'Content-Type':'application/json','X-CSRFToken':c},
            body: JSON.stringify({data:{name:'Deal '+String(i).padStart(2,'0'), stage: i%2 ? 'Proposal':'Negotiation', amount: i*100}})});
        }""")
        page.goto(server + "/workspace/o/opportunity"); page.wait_for_selector(".g-table tbody tr")
        assert "Showing 1–25 of 30" in page.inner_text(".g-info")
        page.click('.g-pages button[aria-label="Next page"]')
        expect(page.locator('.g-info')).to_contain_text('26–30 of 30')
        page.select_option(".g-size", "10"); expect(page.locator('.g-info')).to_contain_text('1–10 of 30')
        page.select_option('.g-filters select[aria-label="Filter Stage"]', "Proposal")
        expect(page.locator('.g-info')).to_contain_text('of 15')
        assert "Grand total" in page.inner_text("tfoot")                      # 100+300+...+2900 = 22,500
        assert "22,500" in page.inner_text("tfoot tr.grand")
        page.click(".th-btn >> text=Amount"); page.click(".th-btn >> text=Amount")   # descending
        expect(page.locator("tbody tr:first-child")).to_contain_text("Deal 29")
        page.fill(".g-search", "Deal 07"); expect(page.locator('.g-info')).to_contain_text('of 1')
        page.screenshot(path="/tmp/e2e-grid-search.png")
        page.click("text=Clear filters"); expect(page.locator('.g-info')).to_contain_text('of 30')
        page.click("button:has-text('Columns')"); page.uncheck(".g-menu label:has-text('Stage') input")
        assert page.locator("th:has-text('Stage')").count() == 0
        with page.expect_download() as d:
            page.click("button:has-text('Export CSV')")
        csv = open(d.value.path(), encoding="utf-8-sig").read()
        assert csv.count("\n") == 30 and "Deal 30" in csv                       # header + 30 rows, all pages, not just the visible one
        page.keyboard.press("Escape"); page.select_option(".g-size", "25")
        page.screenshot(path="/tmp/e2e-grid.png")
        assert not errors, errors


def test_service_console_and_case_comments_responsive(server):
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1280, "height": 800}).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        _login(page, server)
        assert page.evaluate("document.documentElement.dataset.theme") == "light"      # light is the default look
        page.goto(server + "/workspace/o/case/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Container stuck at port"); page.select_option("#f_priority", "Critical")
        page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Container stuck at port")
        page.fill("textarea[aria-label='New comment']", "Called the shipping line"); page.click("text=Add comment")
        expect(page.locator(".comment")).to_contain_text("Called the shipping line")
        page.goto(server + "/workspace/service/console"); page.wait_for_selector(".g-table tbody tr a")
        expect(page.locator("#kpis")).to_contain_text("Open cases")
        page.screenshot(path="/tmp/e2e-service.png")
        page.select_option(".g-table tbody select", "Resolved")
        expect(page.locator(".g-info")).to_contain_text("0 results")
        # phone layout: no sideways scrolling, tables turn into cards
        m = b.new_context(viewport={"width": 390, "height": 800}).new_page()
        _login(m, server)
        m.goto(server + "/workspace/o/opportunity"); m.wait_for_selector(".g-table tbody tr")
        assert m.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        m.screenshot(path="/tmp/e2e-mobile-grid.png")
        assert not errors, errors


def test_automation_validation_rule_and_approval_ui(server):
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Content Security" in m.text else None)
        _login(page, server)
        page.goto(server + "/workspace/setup/automation"); page.wait_for_selector("#val-form")
        f = "#val-form "
        page.select_option(f + "[name=object]", "opportunity")
        page.fill(f + "[name=name]", "Lost needs next step")
        page.click(f + "button:has-text('Add condition')"); page.wait_for_selector(f + ".cond-row")
        page.select_option(f + ".cond-row select >> nth=0", "stage"); page.select_option(f + ".cond-row select >> nth=1", "eq")
        page.fill(f + ".cond-row input", "Closed Lost")
        page.fill(f + "[name=error_message]", "Explain why the deal was lost in Next step.")
        page.click(f + "button[type=submit]")
        expect(page.locator("#val-grid")).to_contain_text("Lost needs next step")
        screenshot_ok = page.screenshot(path="/tmp/e2e-automation.png")
        # the rule is enforced on the record form
        page.goto(server + "/workspace/o/opportunity/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Rule check deal"); page.select_option("#f_stage", "Closed Lost")
        page.click("#form button[type=submit]")
        expect(page.locator("#form-error")).to_contain_text("Explain why the deal was lost")
        # approval process: boss approves own request
        page.goto(server + "/workspace/setup/automation"); page.wait_for_selector("#val-grid .g-table"); page.click(".tab[data-tab=approval]")
        page.select_option("#appr-form [name=object]", "opportunity"); page.fill("#appr-form [name=name]", "Deal sign-off")
        page.fill("#appr-form [name=on_approve]", "next_step=Signed off")
        page.click("#appr-form button[type=submit]")
        expect(page.locator("#appr-grid")).to_contain_text("Deal sign-off")
        page.goto(server + "/workspace/o/opportunity/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Needs sign-off"); page.select_option("#f_stage", "Proposal")
        page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Needs sign-off")
        page.click("text=Submit for approval: Deal sign-off")
        expect(page.locator(".approval-panel")).to_contain_text("locked")
        page.goto(server + "/workspace/approvals"); page.wait_for_selector(".g-table tbody tr a")
        page.click("tbody button:text-is('Approve')")
        expect(page.locator(".g-info")).to_contain_text("0 results")
        page.click(".tab[data-scope=submitted]"); expect(page.locator(".g-table")).to_contain_text("approved")
        assert not errors, errors


def test_phase6_7_8_ui(server):
    """Activities + calendar, record panels (email, AI), campaign, CSV import, duplicates, reports, dashboards, integrations."""
    from datetime import date
    from playwright.sync_api import expect, sync_playwright
    today = date.today().isoformat()
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Content Security" in m.text else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        _login(page, server)
        # --- an account with a task (created from the record page, linked automatically)
        page.goto(server + "/workspace/o/account/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Karachi Metals Ltd"); page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Karachi Metals Ltd")
        page.wait_for_selector("text=Activities & email")
        page.click("a:text-is('New task')"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Send price list"); page.fill("#f_due_date", today)
        expect(page.locator("#f_account")).to_have_value(page.url.split("account=")[1].split("&")[0])
        page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Send price list")
        # --- agenda + calendar
        page.goto(server + "/workspace/activities"); expect(page.locator("#agenda")).to_contain_text("Send price list")
        page.click("button.tab[data-tab=calendar]"); expect(page.locator(".cal .chip.task")).to_contain_text("Send price list")
        page.screenshot(path="/tmp/e2e-calendar.png")
        page.click("#agenda .act-item button:text-is('Done')") if page.locator("#agenda").is_visible() else None
        # --- email + AI on the account page
        page.goto(server + "/workspace/o/account"); page.click("a:has-text('Karachi Metals Ltd')"); page.wait_for_selector("text=Activities & email")
        page.click("button:text-is('Write email')"); page.fill("[aria-label=To]", "buyer@client.test"); page.fill("[aria-label=Subject]", "Price list")
        page.fill("[aria-label=Message]", "Please find our prices."); page.click("button:text-is('Queue email')")
        expect(page.locator(".act-list")).to_contain_text("Price list")
        page.click("button:text-is('Summarize')"); expect(page.locator(".ai-text")).to_contain_text("Karachi Metals Ltd")
        page.screenshot(path="/tmp/e2e-record-panels.png", full_page=True)
        # --- campaign with members and results
        page.goto(server + "/workspace/o/lead/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Expo Lead"); page.fill("#f_email", "expo@lead.test"); page.click("#form button[type=submit]"); page.wait_for_selector("h1 >> text=Expo Lead")
        page.goto(server + "/workspace/o/campaign/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Gulfood expo"); page.fill("#f_actual_cost", "1000"); page.fill("#f_expected_revenue", "3000"); page.click("#form button[type=submit]")
        page.wait_for_selector("text=Campaign results"); page.fill("[aria-label='Search people']", "Expo")
        page.wait_for_selector("select[aria-label='People to add'] option:text-is('Expo Lead')"); page.select_option("select[aria-label='People to add']", label="Expo Lead")
        page.click("button:text-is('Add selected to campaign')"); expect(page.locator(".kpis")).to_contain_text("Members")
        expect(page.locator(".act-list")).to_contain_text("Expo Lead")
        expect(page.locator(".kpis")).to_contain_text("200%")
        # --- CSV import with a dry run, then duplicates
        page.goto(server + "/workspace/data"); page.wait_for_selector("#imp-object")
        page.select_option("#imp-object", "contact")
        page.evaluate("document.querySelector('details').open = true")
        page.fill("#imp-text", "Full name,Email,Phone\nAmna Shah,amna@x.test,+92 300 1234567\nAmna S,AMNA@x.test,\nBad Row,not-an-email,\n")
        page.click("#imp-read"); page.wait_for_selector("#imp-map:not([hidden])")
        page.select_option("#imp-rows select >> nth=0", "name"); page.select_option("#imp-rows select >> nth=1", "email"); page.select_option("#imp-rows select >> nth=2", "phone")
        page.click("#imp-check"); expect(page.locator("#imp-result")).to_contain_text("Problems")
        expect(page.locator("#imp-result .g-table")).to_contain_text("valid email")
        page.screenshot(path="/tmp/e2e-import.png", full_page=True)
        page.click("#imp-go"); expect(page.locator("#imp-result")).to_contain_text("Import finished")
        page.click("button.tab[data-tab=dupes]"); page.select_option("#dup-object", "contact"); page.click("#dup-go")
        expect(page.locator("#dup-out")).to_contain_text("Same email")
        page.click("#dup-out button:text-is('Merge into the selected record')"); expect(page.locator("#dup-out")).to_contain_text("Merged 1")
        # --- report + dashboard
        page.goto(server + "/workspace/reports"); page.wait_for_selector("#rep-cols option", state="attached")
        page.select_option("#rep-form [name=object]", "lead"); page.fill("#rep-form [name=name]", "Leads by status"); page.select_option("#rep-form [name=chart]", "bar")
        page.wait_for_selector("#rep-group option[value=company]", state="attached"); page.select_option("#rep-group", "status"); page.click("#rep-form button[type=submit]")
        expect(page.locator("#rep-result")).to_contain_text("Records"); expect(page.locator("#rep-result .bar-row")).not_to_have_count(0)
        page.screenshot(path="/tmp/e2e-report.png", full_page=True)
        page.goto(server + "/workspace/dashboards"); page.click("#dash-new"); page.fill("#dash-form [name=name]", "Overview")
        page.check("#dash-reports input"); page.click("#dash-form button[type=submit]")
        expect(page.locator("#dash-widgets")).to_contain_text("Leads by status"); expect(page.locator("#dash-widgets .bar-row")).not_to_have_count(0)
        # --- integrations: key (shown once) and webhook (private address refused)
        page.goto(server + "/workspace/setup/integrations"); page.wait_for_selector("#key-form")
        page.wait_for_selector("#key-form select[name=user_id] option", state="attached"); page.fill("#key-form [name=name]", "ERP"); page.click("#key-form button[type=submit]")
        expect(page.locator("#secret-val")).to_contain_text("tigk_"); expect(page.locator("#key-grid")).to_contain_text("ERP")
        page.click("button.tab[data-tab=hooks]"); page.fill("#hook-form [name=name]", "Bad"); page.fill("#hook-form [name=url]", "https://127.0.0.1/hook")
        page.click("#hook-form button[type=submit]"); expect(page.locator("#int-error")).to_contain_text("private")
        page.screenshot(path="/tmp/e2e-integrations.png", full_page=True)
        # --- mobile calendar has no horizontal scroll
        m = b.new_context(viewport={"width": 390, "height": 800}); mp = m.new_page(); _login(mp, server)
        mp.goto(server + "/workspace/activities"); mp.click("button.tab[data-tab=calendar]"); mp.wait_for_selector(".cal-d")
        assert mp.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        mp.screenshot(path="/tmp/e2e-calendar-mobile.png")
        assert not errors, errors


def test_phase9_logistics_ui_and_public_tracking(server):
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        _login(page, server)
        page.goto(server + "/workspace/o/shipment/new"); page.wait_for_selector("#f_name")
        page.fill("#f_name", "Colombian coffee to Karachi"); page.fill("#f_origin", "Cartagena"); page.fill("#f_destination", "Karachi")
        page.fill("#f_eta", "2026-01-05"); page.fill("#f_freight_cost", "1000"); page.fill("#f_sell_price", "1250")
        page.click("#form button[type=submit]"); page.wait_for_selector("text=Tracking")
        number = page.locator("p:has(code.secret) strong").inner_text(); code = page.locator("code.secret").inner_text()
        assert number.startswith("S-") and len(code) == 8
        page.goto(server + "/workspace/logistics")
        expect(page.locator("#lg-kpis")).to_contain_text("Running late"); expect(page.locator("#lg-late")).to_contain_text(number)
        page.screenshot(path="/tmp/e2e-logistics.png", full_page=True)
        anon = b.new_context(viewport={"width": 390, "height": 800}).new_page()
        anon.goto(server + "/track/tig"); anon.fill("[name=number]", number); anon.fill("[name=code]", "WRONG123"); anon.click("#track-form button")
        expect(anon.locator("#track-error")).to_contain_text("could not find")
        anon.fill("[name=code]", code); anon.click("#track-form button")
        expect(anon.locator("#track-result")).to_contain_text("Booked"); expect(anon.locator("#track-result")).to_contain_text("Cartagena")
        assert "1250" not in anon.content() and "1000" not in anon.content()
        anon.screenshot(path="/tmp/e2e-track.png")
        assert not errors, errors
