# JSON API (`/api/v1`)
Errors: `{"error": {"code", "message", "fields"?}}`. State-changing calls need header `X-CSRFToken` (cookie `csrftoken`).

| Method | Path | Notes |
|---|---|---|
| GET | /health | |
| POST | /auth/login | `{tenant,email,password}` → `{mfa_required, mfa_enrolment_required}` |
| POST | /auth/logout | |
| GET | /me | |
| POST | /auth/mfa/verify | `{code}` |
| POST | /auth/mfa/enroll, /auth/mfa/enroll/confirm | |
| POST | /auth/password/forgot, /reset, /change | |
| GET/DELETE | /auth/sessions, /auth/sessions/{id} | |
| GET/POST | /users | needs `manage_users` |
| PATCH | /users/{id} | name, profile_id, status (active/frozen/deactivated) |
| POST | /users/{id}/reset-mfa | |
| GET | /profiles | |
| GET | /audit, /login-history | needs `view_audit` |
