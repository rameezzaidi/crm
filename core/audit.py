from .models import AuditLog


def audit(tenant_id, action, *, actor=None, object_type=None, record_id=None, detail=None, ip=None, using="default"):
    """Append one audit row. Call inside the caller's tenant_tx so it commits / rolls back with the change."""
    AuditLog.objects.using(using).create(
        tenant_id=tenant_id, actor_user_id=actor, action=action, object_type=object_type,
        record_id=str(record_id) if record_id else None, detail=detail or {}, ip=ip,
    )
