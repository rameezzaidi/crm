import os

# Test configuration must be in place BEFORE Django settings are imported.
_HOST = os.getenv("TEST_PG_HOST", "127.0.0.1:54329")
_NAME = os.getenv("TEST_DB_NAME", "tigcrm_test")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.update({
    "TIG_ENV": "test",
    "SECRET_KEY": "test-secret-key-test-secret-key-test-secret-key-0123456789",
    "APP_DB_PASSWORD": "app_pw_for_tests",
    "DATABASE_URL": f"postgresql://tig_app:app_pw_for_tests@{_HOST}/{_NAME}",
    "MIGRATION_DATABASE_URL": os.getenv("TEST_OWNER_URL", f"postgresql://postgres@{_HOST}/{_NAME}"),
    "ALLOWED_HOSTS": "testserver,localhost,127.0.0.1",
})

import django  # noqa: E402

django.setup()

import pytest  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connections  # noqa: E402

from core.ratelimit import reset_rate_limits  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _migrated():
    call_command("tigmigrate", verbosity=0)
    yield
    connections.close_all()


@pytest.fixture(autouse=True)
def _clean():
    """Empty every table through the owner connection before each test, and reset in-memory limits."""
    reset_rate_limits()
    with connections["owner"].cursor() as c:
        c.execute("alter table audit_log disable trigger user")
        c.execute("truncate tenants cascade")
        c.execute("alter table audit_log enable trigger user")
    yield


STRONG = "Correct-Horse-42x"


@pytest.fixture
def make_tenant():
    from core.provisioning import create_tenant

    def make(slug="acme", email="admin@acme.test", password=STRONG):
        return create_tenant(slug=slug, name=slug.title(), admin_email=email, admin_password=password)
    return make


@pytest.fixture
def world(make_tenant):
    """A tenant with an admin ctx and a helper to add logged-in users."""
    from accounts import service, users
    from accounts.sessions import load_session
    from core.models import OutboxEmail
    from core.tenancy import tenant_tx

    class W:
        pass

    w = W()
    w.tenant, _ = make_tenant()
    w.admin = load_session(service.login(tenant_slug="acme", email="admin@acme.test", password=STRONG)["token"])

    def add_user(email, profile="Standard User", role_id=None):
        prof = [p for p in users.list_profiles(w.admin) if p["name"] == profile][0]
        users.create_user(w.admin, email=email, full_name=email.split("@")[0].title(), profile_id=prof["id"])
        with tenant_tx(w.admin.tenant_id):
            token = OutboxEmail.objects.get(to_address=email).body_text.split("token=")[1].split()[0]
        service.reset_password(token=token, new_password="User-Pass-123456")
        ctx = load_session(service.login(tenant_slug="acme", email=email, password="User-Pass-123456")["token"])
        if role_id:
            from crm import service as crm
            crm.assign_user_role(w.admin, ctx.user_id, role_id)
            ctx = load_session(service.login(tenant_slug="acme", email=email, password="User-Pass-123456")["token"])
        return ctx

    w.add_user = add_user
    return w


@pytest.fixture
def enforce_mfa():
    """Turn on 'require two-step sign-in' for a profile (it is optional / off by default)."""
    from core.models import Profile
    from core.tenancy import tenant_tx

    def go(tenant_id, profile_name="System Administrator"):
        with tenant_tx(tenant_id, using="owner"):
            Profile.objects.using("owner").filter(name=profile_name).update(require_mfa=True)
    return go


@pytest.fixture
def settings():
    """Change Django settings for one test and restore them afterwards (pytest-django is not used)."""
    from django.conf import settings as dj

    saved = {}

    class S:
        def __setattr__(self, k, v):
            saved.setdefault(k, getattr(dj, k, None))
            setattr(dj, k, v)

        def __getattr__(self, k):
            return getattr(dj, k)
    yield S()
    for k, v in saved.items():
        setattr(dj, k, v)
