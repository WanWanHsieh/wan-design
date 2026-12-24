"""真正的併發:SQLite 沒有列鎖,只在 TEST_DATABASE_URL 指向本機 PostgreSQL 時執行。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from factories import PASSWORD, item, make_admin, make_stock_product, order_payload
from fastapi import HTTPException

from app.db.session import SessionLocal, engine
from app.models.admin_user import AdminUser, RefreshToken
from app.schemas.order import OrderCreate, OrderUpdate
from app.services import auth_service, order_service

pytestmark = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="需要 PostgreSQL 的列鎖")
ROUNDS = 10


def _run_together(*jobs) -> list:
    """每個工作用自己的連線,同時起跑;HTTPException 以狀態碼回傳。"""
    barrier = Barrier(len(jobs))

    def run(job):
        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                return job(session)
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def _order(product, quantity) -> int:
    with SessionLocal() as session:
        data = OrderCreate(**order_payload(item(product, quantity)))
        return order_service.create_order(session, data).id


def _cancel(order_id):
    return lambda s: order_service.update_order(s, order_id, OrderUpdate(status="cancelled")).status


def test_same_order_cancelled_and_deleted_together_restores_once(db):
    product = make_stock_product(db, stock=10)
    for _ in range(ROUNDS):
        order_id = _order(product, 2)
        _run_together(
            _cancel(order_id), _cancel(order_id), lambda s, i=order_id: order_service.delete_order(s, i)
        )
        db.refresh(product)
        assert product.stock_quantity == 10


def test_orders_and_cancellations_together_keep_stock_exact(db):
    product = make_stock_product(db, stock=20)
    for _ in range(ROUNDS):
        cancelled = [_order(product, 2) for _ in range(3)]
        db.refresh(product)
        before = product.stock_quantity
        _run_together(*[_cancel(i) for i in cancelled], lambda _s: _order(product, 1))
        db.refresh(product)
        assert product.stock_quantity == before + 6 - 1


def test_last_item_is_sold_only_once(db):
    product = make_stock_product(db, stock=1)
    data = OrderCreate(**order_payload(item(product, 1)))
    results = _run_together(*[lambda s: order_service.create_order(s, data).order_no] * 5)
    assert results.count(400) == 4
    db.refresh(product)
    assert product.stock_quantity == 0


def _new_token(email, password=PASSWORD) -> str:
    with SessionLocal() as session:
        return auth_service.login_admin(session, email, password).refresh_token


def test_refresh_token_can_be_used_only_once(db):
    admin = make_admin(db)
    for _ in range(ROUNDS):
        token = _new_token(admin.email)
        results = _run_together(*[lambda s, t=token: auth_service.refresh_tokens(s, t, "admin_user")] * 4)
        assert results.count(401) == 3


def test_password_change_during_refresh_leaves_no_valid_token(db):
    admin = make_admin(db)
    password = PASSWORD
    for n in range(ROUNDS):
        token, new_password = _new_token(admin.email, password), f"changed-password-{n}"

        def change(session, old=password, new=new_password):
            account = session.get(AdminUser, admin.id)
            auth_service.update_admin_self(session, account, old, None, None, new)

        _run_together(change, lambda s, t=token: auth_service.refresh_tokens(s, t, "admin_user"))
        password = new_password
        db.rollback()
        assert db.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 0
