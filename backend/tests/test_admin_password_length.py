"""後台新設密碼至少 12 個字;既有的短密碼仍可登入。"""

import pytest
from factories import PASSWORD, auth_header, make_admin

from app.core.security import hash_password
from app.models.admin_user import AdminUser

USERS = "/api/v1/admin/users"
AUTH = "/api/v1/admin/auth"
SHORT, OK = "a" * 11, "a" * 12


@pytest.mark.parametrize(("password", "expected"), [("", 422), (SHORT, 422), (OK, 201), ("密" * 12, 201)])
def test_create_user_password_length(client, db, password, expected):
    body = {"email": "new@example.com", "password": password, "full_name": "新人員"}
    response = client.post(USERS, json=body, headers=auth_header(make_admin(db, "users.write")))
    assert response.status_code == expected
    created = db.query(AdminUser).filter(AdminUser.email == "new@example.com").count()
    assert created == (1 if expected == 201 else 0)


@pytest.mark.parametrize(("password", "expected"), [("", 422), (SHORT, 422), (OK, 200), (None, 200)])
def test_change_password_length(client, db, password, expected):
    manager, target = make_admin(db, "users.write"), make_admin(db)
    before = target.password_hash
    reset = client.put(f"{USERS}/{target.id}", json={"password": password}, headers=auth_header(manager))
    own = client.put(
        f"{AUTH}/me",
        json={"current_password": PASSWORD, "new_password": password},
        headers=auth_header(manager),
    )
    assert (reset.status_code, own.status_code) == (expected, expected)
    db.expire_all()
    assert (target.password_hash != before) is (password == OK)


def test_existing_short_password_still_works(client, db):
    admin = make_admin(db, password_hash=hash_password("short"))
    login = client.post(f"{AUTH}/login", json={"email": admin.email, "password": "short"})
    assert login.status_code == 200
    # 用短的目前密碼可以換成新密碼
    changed = client.put(
        f"{AUTH}/me", json={"current_password": "short", "new_password": OK}, headers=auth_header(admin)
    )
    assert changed.status_code == 200
