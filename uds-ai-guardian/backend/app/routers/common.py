from __future__ import annotations

from ..models import User
from ..schemas import MeOut, ServiceAccessOut, UserOut
from ..security import now


def user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id, email=u.email, name=u.name, role=u.role.name, role_label=u.role.label, is_active=u.is_active,
        must_change_password=u.must_change_password,
        locked=bool(u.locked_until and u.locked_until > now()),
        last_login_at=u.last_login_at, created_at=u.created_at,
        service_access=[ServiceAccessOut.model_validate(a) for a in u.service_access],
    )


def me_out(u: User) -> MeOut:
    return MeOut(**user_out(u).model_dump(), permissions=sorted(p.code for p in u.role.permissions),
                 all_services=u.role.all_services)
