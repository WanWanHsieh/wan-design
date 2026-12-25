"""資安補強:正式環境設定檢查、權限不可自我提升、前台訂單上限、安全標頭。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from factories import auth_header, item, make_admin, make_stock_product, order_payload

from app.core.config import Settings
from app.db import init_db
from app.models.admin_user import AdminUser
from app.models.order import Order
from app.models.rbac import Permission, Role

USERS = "/api/v1/admin/users"
ROLES = "/api/v1/admin/roles"
ORDERS = "/api/v1/storefront/orders"
REMOTE_DB = "postgresql+psycopg://u:p@db.example.com:5432/shop"
LOCAL_DB = "postgresql+psycopg://u:p@localhost:5432/shop"


def _settings(**values) -> Settings:
    return Settings(_env_file=None, **({"RENDER": False, "DATABASE_URL": LOCAL_DB} | values))


@pytest.mark.parametrize("env", [{"RENDER": True}, {"DATABASE_URL": REMOTE_DB}], ids=["render", "remote-db"])
@pytest.mark.parametrize(
    "secret", ["", "  ", "dev-only-secret", "change-me-to-a-long-random-string-in-production"]
)
def test_production_refuses_public_jwt_secret(env, secret):
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        _settings(JWT_SECRET_KEY=secret, **env).check_jwt_secret()


def test_jwt_check_allows_custom_secret_and_local_development():
    _settings(RENDER=True, JWT_SECRET_KEY="x" * 40).check_jwt_secret()
    _settings(RENDER=True, JWT_SECRET_KEY="short-but-custom").check_jwt_secret()
    _settings(JWT_SECRET_KEY="dev-only-secret").check_jwt_secret()


@pytest.mark.parametrize(("secret", "starts"), [("dev-only-secret", False), ("x" * 40, True)])
def test_app_startup_runs_the_jwt_check(tmp_path, secret, starts):
    # 工作目錄用空的暫存目錄,不會讀到 backend/.env;資料庫沿用測試用設定且不會連線
    env = os.environ | {
        "RENDER": "true",
        "JWT_SECRET_KEY": secret,
        "PYTHONPATH": str(Path(__file__).parents[1]),
        "PYTHONIOENCODING": "utf-8",
    }
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"], cwd=tmp_path, env=env, capture_output=True, timeout=60, check=False
    )
    assert (result.returncode == 0) is starts
    assert starts or b"JWT_SECRET_KEY" in result.stderr


def test_seed_refuses_default_admin_password_in_production(db, monkeypatch):
    unsafe = _settings(
        RENDER=True, BOOTSTRAP_ADMIN_EMAIL="new@example.com", BOOTSTRAP_ADMIN_PASSWORD="ChangeMe123!"
    )
    monkeypatch.setattr(init_db, "settings", unsafe)
    roles = init_db.seed_roles(db, init_db.seed_permissions(db))
    with pytest.raises(RuntimeError, match="BOOTSTRAP_ADMIN_PASSWORD"):
        init_db.seed_bootstrap_admin(db, roles)
    assert db.query(AdminUser).count() == 0


@pytest.fixture
def owner(db):
    return make_admin(db, "users.read", "users.write", "roles.read", "roles.write", "orders.read")


@pytest.fixture
def manager(db, owner):
    return make_admin(db, "users.read", "users.write", "roles.read", "roles.write")


def test_cannot_grant_role_beyond_own_permissions(client, db, owner, manager):
    owner_role = owner.roles[0].id
    headers = auth_header(manager)
    promote = client.put(f"{USERS}/{manager.id}", json={"role_ids": [owner_role]}, headers=headers)
    create = client.post(
        USERS,
        json={"email": "x@example.com", "password": "long-enough-pw", "full_name": "x", "role_ids": [owner_role]},
        headers=headers,
    )
    assert (promote.status_code, create.status_code) == (403, 403)
    db.expire_all()
    assert owner_role not in [r.id for r in manager.roles]
    assert db.query(AdminUser).filter(AdminUser.email == "x@example.com").first() is None


@pytest.mark.parametrize("body", [{"password": "stolen-password"}, {"email": "a@example.com"}, {"is_active": False}, {"role_ids": []}])
def test_cannot_change_more_privileged_account(client, db, owner, manager, body):
    before = (owner.password_hash, owner.email)
    assert client.put(f"{USERS}/{owner.id}", json=body, headers=auth_header(manager)).status_code == 403
    assert client.delete(f"{USERS}/{owner.id}", headers=auth_header(manager)).status_code == 403
    db.expire_all()
    assert (owner.password_hash, owner.email) == before
    assert owner.is_active and owner.deleted_at is None and owner.roles


def test_cannot_escalate_through_roles(client, db, owner, manager):
    extra = db.query(Permission).filter(Permission.code == "orders.read").one().id
    headers = auth_header(manager)
    own_role, owner_role = manager.roles[0].id, owner.roles[0].id
    responses = [
        client.put(f"{ROLES}/{own_role}", json={"permission_ids": [extra]}, headers=headers),
        client.post(ROLES, json={"name": "new", "permission_ids": [extra]}, headers=headers),
        client.put(f"{ROLES}/{owner_role}", json={"permission_ids": []}, headers=headers),
        client.delete(f"{ROLES}/{owner_role}", headers=headers),
    ]
    assert [r.status_code for r in responses] == [403] * 4
    db.expire_all()
    assert "orders.read" not in [p.code for p in manager.roles[0].permissions]
    assert "orders.read" in [p.code for p in db.get(Role, owner_role).permissions]


def test_owner_can_still_manage_accounts_and_roles(client, owner, manager):
    headers = auth_header(owner)
    role_ids = [owner.roles[0].id]
    assert client.put(f"{USERS}/{manager.id}", json={"role_ids": role_ids}, headers=headers).status_code == 200
    assert client.put(f"{USERS}/{owner.id}", json={"role_ids": role_ids}, headers=headers).status_code == 200
    created = client.post(ROLES, json={"name": "new", "permission_ids": []}, headers=headers)
    assert created.status_code == 201
    assert client.delete(f"{ROLES}/{created.json()['id']}", headers=headers).status_code == 204
    assert client.delete(f"{USERS}/{manager.id}", headers=headers).status_code == 204


def test_super_admin_role_is_protected(client, db):
    roles = init_db.seed_roles(db, init_db.seed_permissions(db))
    boss = make_admin(db)
    boss.roles = [roles["SuperAdmin"]]
    db.commit()
    headers, role = auth_header(boss), roles["SuperAdmin"]
    url, everything = f"{ROLES}/{role.id}", [p.id for p in role.permissions]
    blocked = [
        client.put(url, json={"name": "Other"}, headers=headers),
        client.put(url, json={"permission_ids": everything[1:]}, headers=headers),
        client.delete(url, headers=headers),
    ]
    assert [r.status_code for r in blocked] == [400] * 3
    # 後台表單會送出完整欄位,只改說明仍可儲存
    same = {"name": "SuperAdmin", "description": "店主", "permission_ids": everything}
    assert client.put(url, json=same, headers=headers).status_code == 200
    db.expire_all()
    assert (role.name, len(role.permissions)) == ("SuperAdmin", len(everything))


def test_role_name_cannot_be_reserved_or_duplicated(client, db, owner, manager):
    headers, url = auth_header(manager), f"{ROLES}/{manager.roles[0].id}"
    for name in ("SuperAdmin", owner.roles[0].name):
        assert client.put(url, json={"name": name}, headers=headers).status_code == 409
        assert client.post(ROLES, json={"name": name}, headers=headers).status_code == 409
    assert client.put(url, json={"name": manager.roles[0].name}, headers=headers).status_code == 200


def test_storefront_order_limits(client, db):
    product = make_stock_product(db, stock=5000)
    good = order_payload(item(product, 999)) | {"notes": "字" * 1000}
    bad = [
        order_payload(item(product, 1000)),
        order_payload(*[item(product)] * 101),
        order_payload(item(product)) | {"notes": "字" * 1001},
        order_payload(item(product)) | {"shipping_address": "字" * 256},
        order_payload(item(product)) | {"shipping_store_code": "1" * 51},
    ]
    assert client.post(ORDERS, json=good).status_code == 201
    assert [client.post(ORDERS, json=body).status_code for body in bad] == [422] * 5
    assert db.query(Order).count() == 1


@pytest.mark.parametrize("path", ["/health", "/api/v1/admin/orders", "/missing"])
def test_security_headers_on_responses(client, path):
    headers = client.get(path, headers={"Origin": "http://localhost:5173"}).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert headers["access-control-allow-origin"] == "http://localhost:5173"
