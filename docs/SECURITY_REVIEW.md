# Phase 10 - security review and hardening

This is a **self-review by the developer plus automated tests**, not an independent penetration test. Before a public launch, have an outside tester attack a staging copy.

## What was checked and the result
| Area | Result |
|---|---|
| Tenant isolation | Forced row-level security on every company table, same-tenant composite foreign keys, app DB role is not superuser and cannot bypass RLS. `python manage.py securitycheck` verifies this on your live database. Tests try cross-company reads of every Phase 6-8 table. |
| Authentication | Argon2id, optional TOTP, lockout, rate limits, uniform login errors (tests existing since Phase 1). |
| CSRF | Double-submit token required on every browser API call (test added). Public API / inbound mail / tracking endpoints are token-based and CSRF-exempt by design. |
| XSS | Strict CSP (no inline script or style). A test fails the build if any JS file uses `innerHTML`, `document.write` or `eval`. Stored `<script>` text stays plain text. |
| CSV injection | FOUND: the Reports page CSV export did not neutralise cells starting with `= + - @`. FIXED (grid exports already did). |
| Oversized requests | FOUND: a body over the limit raised an unhandled error. FIXED: JSON `413 too_large`; limit set to 4 MB (CSV import is 3 MB). |
| Clickjacking / headers | Added `X-Frame-Options: DENY`, COOP, CORP, cross-domain policy on top of CSP `frame-ancestors 'none'`, nosniff, referrer policy, HSTS in production. Tested on app, API and public pages. |
| API keys | Stored as SHA-256 only, shown once, act as a normal user (never more rights), read-only scope enforced, never accepted in the URL, do not work on the browser API. |
| Webhooks (SSRF) | https only, private / loopback / link-local addresses refused at creation and again at delivery, no redirects followed, 5 s timeout, signed payloads. **Residual risk:** DNS rebinding between the check and the connection is not pinned; run the app on a network that cannot reach internal services, or put webhooks behind an egress proxy. |
| Public tracking | Needs shipment number AND an 8-character secret code, same error for "not found" and "wrong code", rate-limited, returns no prices, costs or other customers' data. |
| Inbound email | Per-company secret token (hashed), constant-time compare, rate-limited. |

## Known limits (honest list)
- Rate limiting is in-process (one server). Behind several servers use Redis (not built).
- The IMAP reader and SMTP sender are standard-library code, untested against a live mailbox here.
- AI assist sends record text to Anthropic only when `ANTHROPIC_API_KEY` is set.

## Performance (20,000 contacts, test machine, numbers from `tests/test_hardening.py -s`)
List page 8 ms, search 44 ms, filter 18 ms, deep page sort 26 ms, report 65 ms, duplicate scan of 20,000 records 310 ms. Indexes added in migration `0007_performance_indexes` (GIN on record data, live-record listing, case-insensitive name). Reports read at most 5,000 records, duplicate scans at most 20,000, imports at most 2,000 rows - raise these only after measuring.

## Backups
`python manage.py backupdb` writes a verified `pg_dump` (custom format) into `backups/` and keeps the newest 14 (`--keep N`, `--dir`). Needs PostgreSQL's `bin` folder on PATH (or `PG_DUMP` / `PG_RESTORE` in `.env`). Restore into an empty database:
`pg_restore -h localhost -U postgres -d tigcrm_new --no-owner backups\tigcrm-YYYYMMDD-HHMMSS.dump` then `python manage.py tigmigrate`. Copy backups off the machine; a backup on the same disk is not a backup. Test a restore at least once.
