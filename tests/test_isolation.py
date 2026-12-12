"""Tenant isolation is enforced by PostgreSQL itself, not just by application code."""
import uuid

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction

from core.models import AuditLog, Profile, User
from core.tenancy import tenant_tx

STRONG = "Correct-Horse-42x"


@pytest.fixture
def two(make_tenant):
    a, aa = make_tenant("alpha", "a@alpha.test")
    b, bb = make_tenant("beta", "b@beta.test")
    return a, b


def test_queries_only_see_own_tenant(two):
    a, b = two
    with tenant_tx(a.id):
        assert [u.email for u in User.objects.all()] == ["a@alpha.test"]
    with tenant_tx(b.id):
        assert [u.email for u in User.objects.all()] == ["b@beta.test"]


def test_no_tenant_set_sees_nothing(two):
    with transaction.atomic():
        assert User.objects.count() == 0
        assert Profile.objects.count() == 0


def test_cannot_insert_into_other_tenant(two):
    a, b = two
    with tenant_tx(a.id):
        p = Profile.objects.first()
        with pytest.raises(Exception):
            with transaction.atomic():
                User.objects.create(tenant_id=b.id, email="x@x.test", full_name="X", profile_id=p.id)


def test_cannot_update_or_delete_other_tenant(two):
    a, b = two
    with tenant_tx(a.id):
        assert User.objects.filter(tenant_id=b.id).update(full_name="hacked") == 0
        assert User.objects.filter(tenant_id=b.id).delete()[0] == 0
    with tenant_tx(b.id):
        assert User.objects.get().full_name == "Administrator"


def test_composite_fk_blocks_cross_tenant_reference(two):
    a, b = two
    with tenant_tx(b.id):
        foreign_profile = Profile.objects.first().id
    with tenant_tx(a.id):
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                User.objects.create(tenant_id=a.id, email="y@alpha.test", full_name="Y", profile_id=foreign_profile)


def test_app_role_cannot_bypass_rls():
    with connection.cursor() as c:
        c.execute("select rolsuper, rolbypassrls from pg_roles where rolname = current_user")
        assert c.fetchone() == (False, False)


def test_audit_log_is_append_only(two):
    a, _ = two
    with tenant_tx(a.id):
        assert AuditLog.objects.count() >= 1
        with pytest.raises(Exception):
            with transaction.atomic():
                AuditLog.objects.all().update(action="tampered")
    with tenant_tx(a.id):
        with pytest.raises(Exception):
            with transaction.atomic():
                AuditLog.objects.all().delete()


def test_invalid_tenant_id_rejected():
    with pytest.raises(ValueError):
        with tenant_tx("not-a-uuid"):
            pass
