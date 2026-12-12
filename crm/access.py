"""Who can see / change which records.

Layers (all enforced here, on top of tenant isolation done by PostgreSQL):
 1. Profile object permissions (read / create / edit / delete / view all / modify all). System Administrators
    (permission manage_setup) have everything.
 2. Org-wide default on the object: private, public_read, public_rw.
 3. For private data: owner, owner's managers (role hierarchy), manual shares, sharing rules.
 4. Field-level security per profile.
"""
from dataclasses import dataclass

from django.db.models import Q

from accounts.sessions import AuthContext
from core.models import Role, User

from .models import FieldDef, FieldPermission, ObjectDef, ObjectPermission, RecordShare, SharingRule


@dataclass
class Perm:
    read: bool = False
    create: bool = False
    edit: bool = False
    delete: bool = False
    view_all: bool = False
    modify_all: bool = False


FULL = Perm(True, True, True, True, True, True)


def object_perm(ctx: AuthContext, obj: ObjectDef) -> Perm:
    if ctx.can("manage_setup"):
        return FULL
    p = ObjectPermission.objects.filter(profile_id=ctx.profile_id, object_def_id=obj.id).first()
    if not p:
        return Perm()
    return Perm(p.can_read or p.view_all or p.modify_all, p.can_create, p.can_edit or p.modify_all, p.can_delete or p.modify_all,
                p.view_all or p.modify_all, p.modify_all)


def descendants(role_id) -> set[str]:
    """Role ids below `role_id` in the hierarchy (not including it)."""
    if not role_id:
        return set()
    children: dict[str, list[str]] = {}
    for rid, pid in Role.objects.values_list("id", "parent_id"):
        if pid:
            children.setdefault(str(pid), []).append(str(rid))
    out, stack = set(), [str(role_id)]
    while stack:
        for c in children.get(stack.pop(), []):
            if c not in out:
                out.add(c)
                stack.append(c)
    return out


def _rule_q(rule: SharingRule) -> Q:
    q = Q(**{f"data__{rule.criteria_field}": rule.criteria_value})
    return ~q if rule.criteria_op == "neq" else q


def visible_q(ctx: AuthContext, obj: ObjectDef, level: str = "read") -> Q | None:
    """Q filter for records of `obj` the user can access at `level` ('read' or 'edit'); None = no access at all."""
    p = object_perm(ctx, obj)
    if level == "read":
        if not p.read:
            return None
        if p.view_all or obj.sharing_model in ("public_read", "public_rw"):
            return Q()
    else:
        if not p.edit:
            return None
        if p.modify_all or obj.sharing_model == "public_rw":
            return Q()
    me = ctx.user_id
    subs = descendants(ctx.role_id)
    sub_users = [str(x) for x in User.objects.filter(role_id__in=subs).values_list("id", flat=True)] if subs else []
    q = Q(owner_id=me) | Q(owner_id__in=sub_users)
    levels = ["edit"] if level == "edit" else ["read", "edit"]
    my_roles = ([ctx.role_id] if ctx.role_id else []) + list(subs)
    share_ids = list(RecordShare.objects.filter(access__in=levels).filter(
        Q(user_id=me) | Q(role_id__in=my_roles)).values_list("record_id", flat=True))
    if share_ids:
        q |= Q(id__in=share_ids)
    for rule in SharingRule.objects.filter(object_def_id=obj.id, access__in=levels, share_with_role_id__in=my_roles):
        q |= _rule_q(rule)
    return q


def field_access(ctx: AuthContext, fields: list[FieldDef]) -> dict[str, tuple[bool, bool]]:
    """api_name -> (can_read, can_edit)."""
    if ctx.can("manage_setup"):
        return {f.api_name: (True, True) for f in fields}
    rows = {fp.field_id: fp for fp in FieldPermission.objects.filter(profile_id=ctx.profile_id)}
    out = {}
    for f in fields:
        fp = rows.get(f.id)
        out[f.api_name] = (fp.can_read, fp.can_read and fp.can_edit) if fp else (True, True)
    return out
