# TIG CRM — Phases 1–2 (Python / Django)

Multi-tenant enterprise CRM. First tenant: **TIG Group**. This is **Phase 1 – Foundation**:
tenants with database-enforced isolation, sign-in (Argon2id), two-step verification (TOTP), account lockout,
sessions, password reset, user invites/freeze/deactivate, append-only audit log, responsive light/dark UI.

**Phase 2** adds the object engine: standard objects (Account, Contact), custom objects and fields (13 field types), role hierarchy,
profile object permissions and field-level security, sharing (org-wide defaults, manual shares, criteria sharing rules),
and generic list/detail/edit pages generated from metadata.

Roadmap of all 10 phases: `docs/PHASES.md`.

## Requirements
- Python 3.11+
- PostgreSQL 14+ (local installer, or a free Neon database). No Docker and no Node.js needed.

## Quick start (Windows CMD)
See the command block in the delivery message, or:

1. `python -m venv .venv` then `.venv\Scripts\activate`
2. `pip install -r requirements.txt`
3. `copy .env.example .env` and edit it (database URLs, SECRET_KEY, SEED_ADMIN_EMAIL)
4. `python manage.py tigmigrate`   (creates the restricted `tig_app` role, tables, row-level security, and the standard Account/Contact objects for existing tenants)
5. `python manage.py seedtig`      (creates the TIG Group tenant + first admin; prints a password once if you did not set one)
6. `python manage.py runserver`    → http://localhost:8000/login  (Company ID: `tig`)

Two-step sign-in is optional (Security page). Admins can require it per profile under Setup → Permissions.

## Production
`python -m waitress --port=8000 config.wsgi:application` (works on Windows). Set `TIG_ENV=production`, a 50+ char
`SECRET_KEY`, `APP_URL=https://your-domain`, `TRUST_PROXY=true` only behind a trusted proxy.
Run `python manage.py collectstatic --noinput` once (WhiteNoise serves the files).

## Tests
Need a PostgreSQL superuser URL: set `TEST_PG_HOST` (default `127.0.0.1:54329`) and create databases `tigcrm_test`
and `tigcrm_e2e`.
`pip install -r requirements-dev.txt`, `playwright install chromium`, then `pytest`.

## Layout
- `core/` – models, migrations (incl. RLS), tenancy, audit, crypto, provisioning, management commands
- `accounts/` – sign-in, MFA, sessions, users, JSON API (`/api/v1`), pages
- `templates/`, `static/` – UI (no inline scripts/styles; strict CSP)
- `docs/` – architecture, security, API, phases, assumptions

## Complete edition: everything optional
- **Setup -> Settings** (admin): company name, accent colour (8 presets + custom), and every security option on/off: password length/complexity, account lockout (on/off, attempts, minutes), idle timeout, "keep me signed in" (on/off, max days). "Restore recommended values" resets them.
- **Two-step sign-in (2FA) is optional**: each user can enable it under Security; admins can require it per profile (Setup -> Permissions).
- **Theme**: top-bar button cycles System -> Light -> Dark (remembered).
- **Windows**: double-click `INSTALL_AND_RUN.bat` (first time), later `RUN.bat`. Open http://localhost:8001 (Company ID `tig`, email `admin@tiggroup.example`).

## Phase 3 - Sales
Leads (with one-click **Convert lead** -> Account + Contact + Opportunity), Products, Opportunities, Quotes (total auto-calculated: qty x price, discount, tax), and the **Sales pipeline** board (drag deals between stages, KPIs: open pipeline, weighted forecast, won, win rate). Existing installs: run `python manage.py tigmigrate` (adds the new objects; nothing is deleted).

## Report-style data grids (all tables)
Every table (records of every object, users, audit log, sign-in history, objects, fields, sharing rules, role assignment, permissions) uses one shared grid (`static/js/grid.js`): global search, per-column filters (text / dropdown / from-to ranges), click-to-sort, column chooser, compact/comfortable density, page-size selector, first/prev/numbered/next/last pagination, sticky header and first column, report footer with **Page total** and **Grand total** for number/currency columns (grand total covers the whole filtered result, computed server-side), and CSV export of the full filtered result. Your column/page-size/density choices are remembered per table in the browser.

## Phase 4 - Service
Cases (auto case number `C-000001`, priority -> SLA due date: Critical 4h, High 8h, Medium 24h, Low 72h; overridable per company in `Tenant.settings["service"]["sla_hours"]`), case comments (internal / visible to customer), Knowledge base articles, and the **Service console** (open / SLA-breached / due-in-4h KPIs, priority and status bars, SLA-ordered case queue with inline status change). On a case page: Resolve / Close / Reopen buttons and a comment thread. Existing installs: run `python manage.py tigmigrate`. The customer portal is planned for a later phase.

## Look and feel
Light premium theme is the default (light sidebar, soft gradients); the top-bar button switches light / dark. Fully responsive: sidebar becomes a drawer on tablets/phones and tables become cards on phones.

## Phase 5 - Automation (Setup -> Automation, and Approvals in the sidebar)
- **Validation rules**: block a save with your own message when all conditions are true (e.g. stage = Closed Won AND amount is empty). Message can be pinned to a field.
- **Flows**: record-triggered (on create / on edit / both) with conditions, then actions in order: update a field, send an email (queued in the outbox), change owner, create a record, start an approval. `{{field}}` merge works in values, subjects and bodies. A failing flow never blocks the user's save; every run is in the **Run log**.
- **Approval processes**: entry criteria, one approver, fields updated on approve/reject, optional record lock while pending. Users click "Submit for approval" on the record; the approver decides on the Approvals page (comment optional); requester is e-mailed.
- Every rule and process has an on/off switch. All automation tables are tenant-isolated with forced row-level security. Existing installs: run `python manage.py tigmigrate`.

## Phase 6 - Activities & email
- **Tasks** and **Events** are normal objects (lists, filters, sharing, flows all work). Pages: **Activities** (Agenda: overdue / today / upcoming / next-7-days events with a "Done" button; month **Calendar** of your events and task due dates, "Show everyone's" switch, click a day to add an event).
- Every account / contact / lead / opportunity / case page has an **Activities & email** panel: New task, New event (already linked to the record), the history, and **Write email**.
- **Email out**: written mails go to the outbox and are logged on the record. Set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` in `.env`, then `python manage.py sendoutbox` (or leave `python manage.py runworker` running; `RUN.bat` starts it). Without SMTP the mails simply stay queued. The same sender also delivers password-reset and flow mails.
- **Email in**: (a) IMAP: set `IMAP_*` in `.env` (`fetchmail`, also run by the worker); (b) a gateway / forwarding rule POSTs JSON to `/api/v1/email/inbound/<company id>` with header `X-Inbound-Token` (create the token in Setup -> Integrations -> Email). Mail is attached to the contact / lead with that sender address, and to a case when the subject contains its number (C-000012). The IMAP part was written to the standard library API but could not be tested against a live mailbox here.

## Phase 7 - Marketing & data
- **Campaigns** + campaign members. On a campaign page: add leads / contacts, change member status (Sent / Responded / Converted), and see members, response rate, conversion rate, cost and ROI.
- **Import & duplicates** (sidebar): CSV import wizard (choose object, upload/paste, map columns, **Check** without saving, then import; skip / update / create for existing records; lookup columns accept the related record's name). Imports use the normal save path so validation rules, permissions, flows and audit all apply. Max 2,000 rows per file.
- **Duplicates**: accounts (cleaned-up name), contacts and leads (email, or name + phone). **Merge** keeps the record you choose, fills its empty fields, moves every link from the duplicates to it and removes the duplicates (audited).

## Phase 8 - Analytics & integration
- **Reports**: pick an object, filters, grouping, and count / total / average / lowest / highest; show as table, single number or bar chart; CSV export. **Dashboards** pin saved reports side by side. Reports always run with the viewer's own access (sharing rules and field security apply).
- **Setup -> Integrations**: **API keys** (shown once, stored hashed, act as the chosen user, read-only or read+write): `GET/POST /api/public/v1/<object>/records`, `GET/PATCH/DELETE /api/public/v1/<object>/records/<id>` with `Authorization: Bearer <key>`. **Webhooks**: record created / updated / deleted, per object, HMAC-SHA256 signed (`X-TIG-Signature: sha256=...`), retried with back-off, https only and private / loopback addresses are refused. Run `python manage.py deliverwebhooks` or the worker.
- **AI assist** on every record page: summarize, suggest next step, draft email. With `ANTHROPIC_API_KEY` in `.env` it asks Claude (model `AI_MODEL`); without it a built-in local assistant answers. Only fields you may read are used. The live Claude call could not be tested here (no key).
- Existing installs: extract over the old folder and run `python manage.py tigmigrate`. Background jobs on Windows: `python manage.py runworker`.

## Phase 9 - TIG industry pack (sidebar: Logistics)
- Objects: **Shipments** (auto number S-000001 and a secret tracking code, status, route, cargo, cost / price / margin), **Freight quotes** (price = cost + margin, one-click **Book as shipment**), **Customs entries**, **Licences** (expiry alerts), **Shipment milestones** (a public milestone is added automatically each time the status changes).
- **Logistics console**: active, running-late, customs holds, open quotes, licences due / expired, margin this month, status bars.
- **Customer tracking page** (no sign-in): `http://<server>/track/<company id>` - customer enters the shipment number and tracking code and sees status and public milestones only (never prices). This is a tracking portal, not yet a full customer login portal.
- Existing installs: `python manage.py tigmigrate` adds the new objects.

## Phase 10 - Hardening
- `python manage.py securitycheck` - checks your install (DEBUG, secret key, hosts, cookies, database role, row-level security on every table).
- `python manage.py backupdb` - verified database backup with retention. Schedule it in Windows Task Scheduler (daily). See `docs/SECURITY_REVIEW.md` for restore steps.
- Performance indexes (migration 0007) and a 20,000-record performance test.
- Security fixes found in review: CSV formula injection in report export, unhandled oversized request, extra security headers. Full list and honest limits: `docs/SECURITY_REVIEW.md`.


## Phase 11 - Targets and role dashboards

Roles (top to bottom): **Chairman → Director → Sales / Marketing / BD Manager → Sales / BD / Marketing Executive.**
Everyone lands on **Performance**, which adapts to the person:

| Login | Dashboard |
|---|---|
| Chairman, Director (profile *Executive*) | Company-wide results vs target, departments side by side, pipeline, leads, logistics alerts |
| Sales / Marketing / BD Manager | Team results vs target, every team member's attainment (click a name to open theirs) |
| Sales, BD, Marketing Executive | Own targets, pace, forecast, pipeline, tasks and meetings |

* **Targets** page: one monthly number per person and measure; quarter/year are summed. A manager's cell left empty = total of their reports. People set targets for those below them only, never for themselves (administrators: anyone).
* Results are counted live from CRM records. Leads, new pipeline, quotes, shipments are credited to whoever **created** them; won deals, meetings, qualified leads to the current **owner**.
* `python manage.py seedteams` creates the roles, profiles, users (random one-time passwords) and sample targets. `--file team_members.csv` for real people, `--demo` for sample records, `--remove-demo` to delete them.
