"""Phase 1 tables. Every table except `tenants` carries tenant_id and is protected by forced row-level security
(see migrations/0002_rls.py). Source of truth for the SQL is the migrations."""
import uuid

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.CharField(max_length=41, unique=True)
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=20, default="active")
    corporate_currency = models.CharField(max_length=3, default="USD")
    time_zone = models.CharField(max_length=64, default="UTC")
    locale = models.CharField(max_length=10, default="en")
    brand_primary = models.CharField(max_length=7, default="#1d4ed8")
    brand_logo_url = models.CharField(max_length=500, null=True, blank=True)
    settings = models.JSONField(default=dict, blank=True)  # tenant options: security policy etc. (see core/policy.py)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenants"
        constraints = [
            models.CheckConstraint(condition=Q(slug__regex=r"^[a-z0-9][a-z0-9-]{1,40}$"), name="tenants_slug_format"),
            models.CheckConstraint(condition=Q(status__in=["active", "suspended"]), name="tenants_status_valid"),
            models.CheckConstraint(condition=Q(brand_primary__regex=r"^#[0-9a-fA-F]{6}$"), name="tenants_brand_format"),
        ]


class TenantModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


class Profile(TenantModel):
    name = models.CharField(max_length=120)
    description = models.TextField(null=True, blank=True)
    is_system = models.BooleanField(default=False)
    # e.g. {"manage_users": true, "manage_setup": true, "view_audit": true}
    system_permissions = models.JSONField(default=dict)
    require_mfa = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "profiles"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="profiles_tenant_id_uq"),
            models.UniqueConstraint(fields=["tenant", "name"], name="profiles_tenant_name_uq"),
        ]


class Role(TenantModel):
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "roles"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="roles_tenant_id_uq"),
            models.UniqueConstraint(fields=["tenant", "name"], name="roles_tenant_name_uq"),
        ]


class User(TenantModel):
    STATUSES = ["invited", "active", "frozen", "deactivated"]
    email = models.CharField(max_length=255)
    full_name = models.CharField(max_length=200)
    password_hash = models.CharField(max_length=300, null=True, blank=True)
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="+")
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=20, default="active")
    mfa_enabled = models.BooleanField(default=False)
    mfa_secret_enc = models.TextField(null=True, blank=True)
    failed_attempts = models.IntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    time_zone = models.CharField(max_length=64, null=True, blank=True)
    locale = models.CharField(max_length=10, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "id"], name="users_tenant_id_uq"),
            models.UniqueConstraint(Lower("email"), "tenant", name="users_tenant_email_uq"),
            models.CheckConstraint(condition=Q(status__in=["invited", "active", "frozen", "deactivated"]), name="users_status_valid"),
        ]


class Session(TenantModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True)
    mfa_verified = models.BooleanField(default=False)
    ip = models.CharField(max_length=64, null=True, blank=True)
    user_agent = models.CharField(max_length=300, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now_add=True)
    idle_expires_at = models.DateTimeField()
    absolute_expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "sessions"


class PasswordResetToken(TenantModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "password_reset_tokens"


class LoginHistory(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="+")
    user_id = models.UUIDField(null=True, blank=True)
    email = models.CharField(max_length=255)
    outcome = models.CharField(max_length=20)
    ip = models.CharField(max_length=64, null=True, blank=True)
    user_agent = models.CharField(max_length=300, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "login_history"
        indexes = [models.Index(fields=["tenant", "-created_at"], name="login_history_tenant_time")]


class AuditLog(models.Model):
    """Append-only (database triggers block UPDATE / DELETE / TRUNCATE)."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="+")
    actor_user_id = models.UUIDField(null=True, blank=True)
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=30, null=True, blank=True)
    record_id = models.CharField(max_length=64, null=True, blank=True)
    detail = models.JSONField(default=dict)
    ip = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_log"
        indexes = [
            models.Index(fields=["tenant", "-created_at"], name="audit_tenant_time"),
            models.Index(fields=["tenant", "action"], name="audit_tenant_action"),
        ]


class OutboxEmail(models.Model):
    """Outgoing email queue. The real sender (provider API / SMTP) is built in Phase 6."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="+")
    to_address = models.CharField(max_length=255)
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    status = models.CharField(max_length=20, default="queued")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "outbox_emails"
