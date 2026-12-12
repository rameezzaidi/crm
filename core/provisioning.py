from django.utils import timezone

from accounts.passwords import hash_password, password_problems
from core.audit import audit
from core.models import Profile, Tenant, User
from core.tenancy import tenant_tx


def create_tenant(*, slug, name, admin_email, admin_password, admin_name="Administrator", brand_primary="#1d4ed8",
                  corporate_currency="USD", time_zone="UTC", using="owner"):
    """Create a tenant with its two default profiles and first administrator.
    Runs on the OWNER connection: creating a tenant is a platform operation, not a tenant one."""
    problems = password_problems(admin_password, admin_email)
    if problems:
        raise ValueError("Admin password rejected: " + " ".join(problems))
    tenant = Tenant.objects.using(using).create(slug=slug.lower(), name=name, brand_primary=brand_primary,
                                                corporate_currency=corporate_currency, time_zone=time_zone)
    pw_hash = hash_password(admin_password)
    with tenant_tx(tenant.id, using=using):
        admin_profile = Profile.objects.using(using).create(
            tenant_id=tenant.id, name="System Administrator", is_system=True, require_mfa=False,
            description="Full access to setup, users and the audit log.",
            system_permissions={"manage_users": True, "manage_setup": True, "view_audit": True})
        Profile.objects.using(using).create(
            tenant_id=tenant.id, name="Standard User", is_system=True,
            description="Everyday CRM user. Object permissions arrive in Phase 2.", system_permissions={})
        admin = User.objects.using(using).create(
            tenant_id=tenant.id, email=admin_email.strip().lower(), full_name=admin_name, profile_id=admin_profile.id,
            status="active", password_hash=pw_hash, password_changed_at=timezone.now())
        audit(tenant.id, "tenant.create", object_type="tenant", record_id=tenant.id, detail={"slug": tenant.slug}, using=using)
    from crm.seed import seed_standard_objects
    seed_standard_objects(tenant.id, using=using)
    return tenant, admin
