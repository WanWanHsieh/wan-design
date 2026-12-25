"""後台登入、refresh token、未登入與權限不足。"""

import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from factories import PASSWORD, auth_header, make_admin
from sqlalchemy import event
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models.admin_user import RefreshToken
from app.models.customer import Customer

AUTH = "/api/v1/admin/auth"
PUBLIC_ADMIN_PATHS = {f"{AUTH}/login", f"{AUTH}/refresh"}
ADMIN_OPERATIONS = sorted(
    (method.upper(), path)
    for path, operations in app.openapi()["paths"].items()
    if path.startswith("/api/v1/admin/") and path not in PUBLIC_ADMIN_PATHS
    for method in operations
)


def _login(client, email, password=PASSWORD):
    return client.post(f"{AUTH}/login", json={"email": email, "password": password})


def _refresh(client, token):
    return client.post(f"{AUTH}/refresh", json={"refresh_token": token})


def test_login_success_returns_usable_tokens(client, db):
    admin = make_admin(db, "orders.read")
    response = _login(client, admin.email)
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["permissions"] == ["orders.read"]


@pytest.mark.parametrize(
    ("overrides", "email", "password", "expected"),
    [
        ({}, None, "wrong-password", 401),
        ({}, "nobody@example.com", PASSWORD, 401),
        ({"deleted_at": datetime(2020, 1, 1, tzinfo=UTC)}, None, PASSWORD, 401),
        ({"is_active": False}, None, PASSWORD, 403),
    ],
    ids=["wrong-password", "unknown-email", "deleted", "disabled"],
)
def test_login_failures(client, db, overrides, email, password, expected):
    admin = make_admin(db, **overrides)
    response = _login(client, email or admin.email, password)
    assert response.status_code == expected
    assert "access_token" not in response.json()
    assert db.query(RefreshToken).count() == 0


def test_login_is_rate_limited_on_the_real_app(client, db):
    admin = make_admin(db)
    for _ in range(10):
        assert _login(client, admin.email, "wrong-password").status_code == 401
    assert _login(client, admin.email).status_code == 429


def test_refresh_rotates_token_and_rejects_reuse(client, db):
    admin = make_admin(db)
    first = _login(client, admin.email).json()["refresh_token"]
    response = _refresh(client, first)
    assert response.status_code == 200
    second = response.json()["refresh_token"]
    assert second != first
    assert _refresh(client, first).status_code == 401
    assert _refresh(client, second).status_code == 200


def test_expired_or_unknown_refresh_token_is_rejected(client, db):
    admin = make_admin(db)
    token = _login(client, admin.email).json()["refresh_token"]
    db.query(RefreshToken).update({"expires_at": datetime.now(UTC) - timedelta(seconds=1)})
    db.commit()
    assert _refresh(client, token).status_code == 401
    assert _refresh(client, "not-a-real-token").status_code == 401


def test_admin_refresh_token_cannot_be_used_on_storefront(client, db):
    token = _login(client, make_admin(db).email).json()["refresh_token"]
    response = client.post("/api/v1/storefront/auth/refresh", json={"refresh_token": token})
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
def test_every_admin_endpoint_requires_login(client, method, path):
    response = client.request(method, re.sub(r"\{[^}]+\}", "1", path))
    assert response.status_code == 401


def _forged(admin_id, secret=None, **claims):
    payload = {
        "sub": str(admin_id),
        "subject_type": "admin_user",
        "type": "access",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    } | claims
    return jwt.encode(payload, secret or settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _unsigned(admin_id):
    """宣稱不需要簽章(alg=none)的憑證。"""
    claims = jwt.decode(_forged(admin_id), options={"verify_signature": False})
    return jwt.encode(claims, None, algorithm="none")


@pytest.mark.parametrize(
    "make_token",
    [
        lambda i: _forged(i, secret="attacker-secret"),
        lambda i: _forged(i, exp=datetime.now(UTC) - timedelta(seconds=5)),
        lambda i: _forged(i, type="refresh"),
        lambda i: create_access_token("customer", i),
        lambda i: "garbage",
        _unsigned,
        lambda i: _forged(i, sub="not-a-number"),
    ],
    ids=[
        "wrong-signature",
        "expired",
        "wrong-type",
        "customer-token",
        "garbage",
        "unsigned",
        "bad-subject",
    ],
)
def test_bad_access_tokens_are_rejected(client, db, make_token):
    admin = make_admin(db, "orders.read")
    headers = {"Authorization": f"Bearer {make_token(admin.id)}"}
    assert client.get("/api/v1/admin/orders", headers=headers).status_code == 401


def test_disabled_admin_access_token_stops_working(client, db):
    admin = make_admin(db, "orders.read", is_active=False)
    assert client.get("/api/v1/admin/orders", headers=auth_header(admin)).status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/v1/admin/orders", None),
        ("PUT", "/api/v1/admin/orders/1", {}),
        ("DELETE", "/api/v1/admin/orders/1", None),
        ("GET", "/api/v1/admin/products", None),
        ("PUT", "/api/v1/admin/products/1", {}),
        ("GET", "/api/v1/admin/users", None),
        ("GET", "/api/v1/admin/roles", None),
    ],
)
def test_missing_permission_is_forbidden(client, db, method, path, body):
    headers = auth_header(make_admin(db, "materials.read"))
    response = client.request(method, path, json=body, headers=headers)
    assert response.status_code == 403


def test_read_permission_does_not_grant_write(client, db):
    headers = auth_header(make_admin(db, "orders.read"))
    assert client.get("/api/v1/admin/orders", headers=headers).status_code == 200
    assert client.delete("/api/v1/admin/orders/1", headers=headers).status_code == 403


def test_password_change_revokes_only_own_refresh_tokens(client, db):
    admin, other = make_admin(db), make_admin(db)
    tokens = _login(client, admin.email).json()
    second_device = _login(client, admin.email).json()["refresh_token"]
    other_token = _login(client, other.email).json()["refresh_token"]
    changed = client.put(
        f"{AUTH}/me",
        json={"current_password": PASSWORD, "new_password": "another-password"},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert changed.status_code == 200
    assert _refresh(client, tokens["refresh_token"]).status_code == 401
    assert _refresh(client, second_device).status_code == 401
    assert _refresh(client, other_token).status_code == 200
    fresh = _login(client, admin.email, "another-password").json()["refresh_token"]
    assert _refresh(client, fresh).status_code == 200


def test_profile_change_without_password_keeps_refresh_token(client, db):
    admin = make_admin(db)
    tokens = _login(client, admin.email).json()
    client.put(
        f"{AUTH}/me",
        json={"current_password": PASSWORD, "full_name": "新名字"},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert _refresh(client, tokens["refresh_token"]).status_code == 200


@pytest.mark.parametrize("change", [{"is_active": False}, {"deleted_at": datetime(2020, 1, 1, tzinfo=UTC)}])
def test_disabled_or_deleted_admin_cannot_refresh(client, db, change):
    admin = make_admin(db)
    token = _login(client, admin.email).json()["refresh_token"]
    for field, value in change.items():
        setattr(admin, field, value)
    db.commit()
    assert _refresh(client, token).status_code == 401


@pytest.mark.parametrize(
    ("body", "expected"),
    [({"password": "reset-password"}, 401), ({"is_active": False}, 401), ({"full_name": "新名字"}, 200)],
    ids=["reset-password", "disable", "rename"],
)
def test_managing_another_admin_revokes_when_needed(client, db, body, expected):
    manager, target = make_admin(db, "users.read", "users.write"), make_admin(db)
    token = _login(client, target.email).json()["refresh_token"]
    url = f"/api/v1/admin/users/{target.id}"
    assert client.put(url, json=body, headers=auth_header(manager)).status_code == 200
    # 重新啟用後,停用前的 token 也不可復活
    assert client.put(url, json={"is_active": True}, headers=auth_header(manager)).status_code == 200
    assert _refresh(client, token).status_code == expected


def test_deleting_admin_revokes_refresh_tokens(client, db):
    manager, target = make_admin(db, "users.write"), make_admin(db)
    token = _login(client, target.email).json()["refresh_token"]
    response = client.delete(f"/api/v1/admin/users/{target.id}", headers=auth_header(manager))
    assert response.status_code == 204
    stored = db.query(RefreshToken).filter(RefreshToken.subject_id == target.id).one()
    assert stored.revoked_at is not None
    assert _refresh(client, token).status_code == 401


def test_refresh_locks_account_then_rereads_token(client, db):
    """查到 token 之後、鎖住帳號之前被撤銷(例如另一台裝置剛改密碼),不可換發。"""
    admin = make_admin(db)
    token = _login(client, admin.email).json()["refresh_token"]
    locks = []

    def revoke_before_lock(state):
        sql = str(state.statement.compile(dialect=postgresql.dialect())) if state.is_select else ""
        if "FROM admin_users" in sql and not locks:
            locks.append(sql)
            with SessionLocal() as other:
                other.query(RefreshToken).update({"revoked_at": datetime.now(UTC)})
                other.commit()

    event.listen(SessionLocal, "do_orm_execute", revoke_before_lock)
    try:
        assert _refresh(client, token).status_code == 401
    finally:
        event.remove(SessionLocal, "do_orm_execute", revoke_before_lock)
    assert locks[0].rstrip().endswith("FOR UPDATE")


@pytest.mark.parametrize(
    ("change", "expected"),
    [({}, 200), ({"is_active": False}, 401), ({"deleted_at": datetime(2020, 1, 1, tzinfo=UTC)}, 401)],
    ids=["active", "disabled", "deleted"],
)
def test_customer_refresh_checks_customer_account(client, db, change, expected):
    base = "/api/v1/storefront/auth"
    credentials = {"email": "customer@example.com", "password": PASSWORD}
    assert client.post(f"{base}/register", json=credentials).status_code < 300
    token = client.post(f"{base}/login", json=credentials).json()["refresh_token"]
    customer = db.query(Customer).one()
    for field, value in change.items():
        setattr(customer, field, value)
    db.commit()
    assert client.post(f"{base}/refresh", json={"refresh_token": token}).status_code == expected
