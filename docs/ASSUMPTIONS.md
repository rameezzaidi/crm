# Assumptions
- Stack changed from Next.js to **Django + PostgreSQL** at the owner's request (all-Python, no Docker/Node).
- Invite and reset emails are stored in `outbox_emails`; real sending arrives in Phase 6.
- Tenant is chosen by "Company ID" (slug) at login; custom domains come later.
- Only the TOTP second factor is in Phase 1 (SSO/SAML/OIDC planned for later phases).
