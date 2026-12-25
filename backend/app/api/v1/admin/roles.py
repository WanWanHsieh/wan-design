from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import (
    ensure_within_own_permissions,
    get_current_admin_user,
    get_db,
    require_permission,
)
from app.models.admin_user import AdminUser
from app.models.rbac import SUPER_ADMIN_ROLE, Permission, Role
from app.schemas.rbac import PermissionOut, RoleCreate, RoleOut, RoleUpdate

router = APIRouter(prefix="/roles", tags=["admin-roles"])


def _get_grantable_permissions(
    db: Session, permission_ids: list[int], current_admin: AdminUser
) -> list[Permission]:
    permissions = db.query(Permission).filter(Permission.id.in_(permission_ids)).all()
    ensure_within_own_permissions(current_admin, (p.code for p in permissions))
    return permissions


def _ensure_name_available(db: Session, name: str, role_id: int | None = None) -> None:
    if name == SUPER_ADMIN_ROLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "這個角色名稱保留給最高權限使用")
    existing = db.query(Role).filter(Role.name == name).first()
    if existing is not None and existing.id != role_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "角色名稱已存在")


@router.get("", response_model=list[RoleOut], dependencies=[Depends(require_permission("roles.read"))])
def list_roles(db: Session = Depends(get_db)) -> list[Role]:
    return db.query(Role).options(selectinload(Role.permissions)).order_by(Role.id).all()


@router.get(
    "/permissions",
    response_model=list[PermissionOut],
    dependencies=[Depends(require_permission("roles.read"))],
)
def list_permissions(db: Session = Depends(get_db)) -> list[Permission]:
    return db.query(Permission).order_by(Permission.code).all()


@router.post(
    "", response_model=RoleOut, status_code=201, dependencies=[Depends(require_permission("roles.write"))]
)
def create_role(
    payload: RoleCreate,
    db: Session = Depends(get_db),
    current_admin: AdminUser = Depends(get_current_admin_user),
) -> Role:
    _ensure_name_available(db, payload.name)
    role = Role(name=payload.name, description=payload.description)
    if payload.permission_ids:
        role.permissions = _get_grantable_permissions(db, payload.permission_ids, current_admin)
    db.add(role)
    db.commit()
    db.refresh(role)
    return role


@router.put(
    "/{role_id}", response_model=RoleOut, dependencies=[Depends(require_permission("roles.write"))]
)
def update_role(
    role_id: int,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    current_admin: AdminUser = Depends(get_current_admin_user),
) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    ensure_within_own_permissions(current_admin, (p.code for p in role.permissions))
    new_permissions = (
        _get_grantable_permissions(db, payload.permission_ids, current_admin)
        if payload.permission_ids is not None
        else None
    )
    if role.name == SUPER_ADMIN_ROLE:
        # 沒有人能授予自己沒有的權限,縮減最高權限後就加不回來
        renamed = payload.name is not None and payload.name != role.name
        shrunk = new_permissions is not None and not set(role.permissions) <= set(new_permissions)
        if renamed or shrunk:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "最高權限角色不能改名或減少權限")
    elif payload.name is not None:
        _ensure_name_available(db, payload.name, role.id)
    if payload.name is not None:
        role.name = payload.name
    if payload.description is not None:
        role.description = payload.description
    if new_permissions is not None:
        role.permissions = new_permissions
    db.commit()
    return role


@router.delete(
    "/{role_id}", status_code=204, dependencies=[Depends(require_permission("roles.write"))]
)
def delete_role(
    role_id: int,
    db: Session = Depends(get_db),
    current_admin: AdminUser = Depends(get_current_admin_user),
) -> None:
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    ensure_within_own_permissions(current_admin, (p.code for p in role.permissions))
    if role.name == SUPER_ADMIN_ROLE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "最高權限角色不能刪除")
    db.delete(role)
    db.commit()
