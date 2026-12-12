# Security notes (Phase 1)
- Passwords: Argon2id (m=19 MiB, t=2, p=1); ≥12 chars, upper+lower+digit, must not contain your email name.
- Login: uniform error message, dummy hash verify for unknown users, 5 failures → 15-min lock, rate limits per IP/email.
- Sessions: random token in an HttpOnly, SameSite=Lax (Secure in production) cookie; only SHA-256 stored; idle 1 h, absolute 12 h; revoked on password reset/change/freeze.
- MFA: TOTP, secrets encrypted with AES-256-GCM (key derived from SECRET_KEY). Optional per user; admins can require it for a whole profile (Setup → Permissions). Off by default.
- CSRF: Django double-submit token on all state-changing requests.
- CSP: scripts/styles only from our own origin; HSTS and proxy headers in production.
- No default credentials: `seedtig` uses SEED_ADMIN_PASSWORD or generates a random one printed once.
- Known limits: rate limiter is in-process (single instance) – Redis arrives in a later phase; emails are queued in `outbox_emails` (sender comes with Phase 6, so invite/reset links are read from that table for now).
