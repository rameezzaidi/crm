from django.urls import path

from . import views_api as a
from . import views_pages as p

from django.urls import include

urlpatterns = [
    path("", include("crm.urls")),
    path("api/v1/health", a.health),
    path("api/v1/auth/login", a.login),
    path("api/v1/auth/logout", a.logout),
    path("api/v1/me", a.me),
    path("api/v1/auth/mfa/verify", a.mfa_verify),
    path("api/v1/auth/mfa/enroll", a.mfa_enroll),
    path("api/v1/auth/mfa/enroll/confirm", a.mfa_enroll_confirm),
    path("api/v1/auth/password/forgot", a.password_forgot),
    path("api/v1/auth/password/reset", a.password_reset),
    path("api/v1/auth/password/change", a.password_change),
    path("api/v1/auth/sessions", a.sessions_list),
    path("api/v1/auth/sessions/<uuid:session_id>", a.session_revoke),
    path("api/v1/users", a.users_collection),
    path("api/v1/users/<uuid:user_id>", a.user_item),
    path("api/v1/users/<uuid:user_id>/reset-mfa", a.user_reset_mfa),
    path("api/v1/dashboard", a.dashboard),
    path("api/v1/settings", a.settings_view),
    path("api/v1/profiles", a.profiles),
    path("api/v1/audit", a.audit_list),
    path("api/v1/login-history", a.login_history),
    path("", p.home),
    path("login", p.login_page),
    path("forgot-password", p.forgot_page),
    path("reset-password", p.reset_page),
    path("workspace", p.workspace),
    path("workspace/brand.css", p.brand_css),
    path("workspace/setup/users", p.users_page),
    path("workspace/setup/settings", p.settings_page),
    path("workspace/setup/audit", p.audit_page),
    path("workspace/security", p.security_page),
]
