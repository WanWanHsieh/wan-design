"""庫存扣減、不足、取消/恢復/刪除時的還原。"""

import pytest
from factories import (
    auth_header,
    item,
    make_admin,
    make_custom_product,
    make_material,
    make_stock_product,
    make_variant,
    order_payload,
)
from sqlalchemy import event
from sqlalchemy.dialects import postgresql

from app.db.session import SessionLocal, engine
from app.models.order import Order
from app.models.product_variant import ProductVariant
from app.schemas.order import OrderUpdate
from app.services import order_service

ORDERS = "/api/v1/storefront/orders"
ADMIN_ORDERS = "/api/v1/admin/orders"


def _stock(db, obj) -> int:
    db.refresh(obj)
    return obj.stock_quantity


def _create(client, *items) -> dict:
    response = client.post(ORDERS, json=order_payload(*items))
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def headers(db):
    return auth_header(make_admin(db, "orders.read", "orders.write"))


def _set_status(client, headers, order, status):
    return client.put(f"{ADMIN_ORDERS}/{order['id']}", json={"status": status}, headers=headers)


def test_order_decrements_product_stock_down_to_zero(client, db):
    product = make_stock_product(db, stock=3)
    _create(client, item(product, 3))
    assert _stock(db, product) == 0


def test_order_decrements_variant_stock_only(client, db):
    product = make_stock_product(db, stock=10)
    variant = make_variant(db, product, stock=5)
    _create(client, item(product, 2, variant_id=variant.id))
    assert _stock(db, variant) == 3
    assert _stock(db, product) == 10


@pytest.mark.parametrize("quantities", [(3,), (2, 1)], ids=["single-line", "split-lines"])
def test_insufficient_stock_is_rejected_and_nothing_is_saved(client, db, quantities):
    product = make_stock_product(db, stock=2)
    response = client.post(ORDERS, json=order_payload(*[item(product, q) for q in quantities]))
    assert response.status_code == 400
    assert "庫存不足" in response.json()["detail"]
    assert _stock(db, product) == 2
    assert db.query(Order).count() == 0


def test_failure_on_second_item_rolls_back_first(client, db):
    enough = make_stock_product(db, stock=5)
    short = make_stock_product(db, stock=0)
    response = client.post(ORDERS, json=order_payload(item(enough, 2), item(short, 1)))
    assert response.status_code == 400
    assert _stock(db, enough) == 5


def test_material_rules(client, db):
    stock = make_stock_product(db)
    custom = make_custom_product(db)
    material = make_material(db)
    missing = client.post(ORDERS, json=order_payload(item(custom)))
    bypass = client.post(ORDERS, json=order_payload(item(stock, material_id=material.id)))
    assert missing.status_code == 400
    assert bypass.status_code == 400
    assert _stock(db, stock) == 10


@pytest.mark.parametrize("use_variant", [False, True], ids=["product", "variant"])
def test_cancel_restores_once_and_uncancel_reserves_again(client, db, headers, use_variant):
    product = make_stock_product(db, stock=5)
    target, extra = product, {}
    if use_variant:
        target = make_variant(db, product, stock=5)
        extra = {"variant_id": target.id}
    order = _create(client, item(product, 2, **extra))

    for _ in range(2):  # 重複送出取消不可重複退庫存
        assert _set_status(client, headers, order, "cancelled").status_code == 200
        assert _stock(db, target) == 5

    assert _set_status(client, headers, order, "pending").status_code == 200
    assert _stock(db, target) == 3


@pytest.mark.parametrize("status", ["shipped", "completed"])
def test_other_status_changes_keep_stock(client, db, headers, status):
    product = make_stock_product(db, stock=5)
    order = _create(client, item(product, 2))
    assert _set_status(client, headers, order, status).status_code == 200
    assert _stock(db, product) == 3


def test_uncancel_without_enough_stock_is_rejected(client, db, headers):
    product = make_stock_product(db, stock=2)
    order = _create(client, item(product, 2))
    _set_status(client, headers, order, "cancelled")
    _create(client, item(product, 1))  # 別的客人買走一個

    response = _set_status(client, headers, order, "pending")
    assert response.status_code == 400
    assert _stock(db, product) == 1
    assert client.get(f"{ADMIN_ORDERS}/{order['id']}", headers=headers).json()["status"] == "cancelled"


@pytest.mark.parametrize("cancel_first", [False, True], ids=["active", "cancelled"])
def test_delete_order_restores_stock_exactly_once(client, db, headers, cancel_first):
    product = make_stock_product(db, stock=5)
    order = _create(client, item(product, 2))
    if cancel_first:
        _set_status(client, headers, order, "cancelled")
    assert client.delete(f"{ADMIN_ORDERS}/{order['id']}", headers=headers).status_code == 204
    assert _stock(db, product) == 5


def test_admin_changing_items_adjusts_only_the_difference(client, db, headers):
    kept = make_stock_product(db, stock=10)
    changed = make_stock_product(db, stock=10)
    order = _create(client, item(kept, 2), item(changed, 3))

    response = client.put(
        f"{ADMIN_ORDERS}/{order['id']}",
        json={"items": [item(kept, 2), item(changed, 5)]},
        headers=headers,
    )
    assert response.status_code == 200
    assert _stock(db, kept) == 8
    assert _stock(db, changed) == 5


def test_admin_adding_too_many_is_rejected_without_side_effects(client, db, headers):
    product = make_stock_product(db, stock=5)
    order = _create(client, item(product, 2))
    response = client.put(
        f"{ADMIN_ORDERS}/{order['id']}", json={"items": [item(product, 6)]}, headers=headers
    )
    assert response.status_code == 400
    assert _stock(db, product) == 3


def _sell_elsewhere_before(monkeypatch, function_name, target, quantity):
    """在指定的服務函式執行前(訂單已載入、尚未鎖庫存列),模擬另一筆交易賣掉幾個。"""
    original = getattr(order_service, function_name)
    model, target_id = type(target), target.id

    def wrapper(session, *args, **kwargs):
        with SessionLocal() as other:
            other.get(model, target_id).stock_quantity -= quantity
            other.commit()
        return original(session, *args, **kwargs)

    monkeypatch.setattr(order_service, function_name, wrapper)


@pytest.fixture(params=["product", "variant"])
def stock_line(request, db):
    """(庫存所在的物件, 下單 2 個的品項);初始庫存 10。"""
    product = make_stock_product(db, stock=10)
    if request.param == "product":
        return product, item(product, 2)
    variant = make_variant(db, product, stock=10)
    return variant, item(product, 2, variant_id=variant.id)


@pytest.mark.parametrize("action", ["delete", "cancel"])
def test_restore_keeps_concurrent_stock_change(client, db, headers, monkeypatch, stock_line, action):
    target, line = stock_line
    order = _create(client, line)  # 庫存 8
    _sell_elsewhere_before(monkeypatch, "_lock_stock_rows", target, 3)
    if action == "delete":
        assert client.delete(f"{ADMIN_ORDERS}/{order['id']}", headers=headers).status_code == 204
    else:
        assert _set_status(client, headers, order, "cancelled").status_code == 200
    assert _stock(db, target) == 7  # 8 - 3 + 2


def test_uncancel_sees_concurrent_stock_change(client, db, headers, monkeypatch, stock_line):
    target, line = stock_line
    order = _create(client, line)
    _set_status(client, headers, order, "cancelled")  # 庫存 10
    _sell_elsewhere_before(monkeypatch, "_lock_stock_rows", target, 9)
    assert _set_status(client, headers, order, "pending").status_code == 400  # 只剩 1,不夠 2
    assert _stock(db, target) == 1


def test_adding_item_sees_concurrent_stock_change(client, db, headers, monkeypatch):
    product = make_stock_product(db, stock=10)
    order = _create(client, item(product, 2))  # 庫存 8
    _sell_elsewhere_before(monkeypatch, "_lock_stock_rows", product, 3)
    body = {"items": [item(product, 2), item(product, 1)]}
    assert client.put(f"{ADMIN_ORDERS}/{order['id']}", json=body, headers=headers).status_code == 200
    assert _stock(db, product) == 4  # 8 - 3 - 1


@pytest.mark.skipif(engine.dialect.name == "postgresql", reason="有列鎖時別人改不到,會一直等待")
def test_ordering_variant_sees_concurrent_stock_change(client, db, monkeypatch):
    product = make_stock_product(db, stock=0)
    variant = make_variant(db, product, stock=5)
    original = order_service._resolve_variant

    def resolve(session, loaded_product, variant_id):
        assert loaded_product.has_variants  # 規格先被載入 session,才輪到別人扣庫存
        with SessionLocal() as other:
            other.get(ProductVariant, variant_id).stock_quantity -= 4
            other.commit()
        return original(session, loaded_product, variant_id)

    monkeypatch.setattr(order_service, "_resolve_variant", resolve)
    response = client.post(ORDERS, json=order_payload(item(product, 2, variant_id=variant.id)))
    assert response.status_code == 400
    assert _stock(db, variant) == 1


def test_split_lines_of_same_stock_are_all_counted(client, db, headers, stock_line):
    """autoflush=False:重讀庫存不可洗掉同一交易稍早的異動。"""
    target, line = stock_line
    order = _create(client, line, line | {"quantity": 3})
    assert _stock(db, target) == 5
    _set_status(client, headers, order, "cancelled")
    assert _stock(db, target) == 10
    _set_status(client, headers, order, "pending")
    assert _stock(db, target) == 5


def test_order_rows_are_locked_before_loading(client, db, headers):
    """SQLite 沒有列鎖,只能確認有發出鎖定查詢,且先於載入訂單。"""
    product = make_stock_product(db, stock=10)
    first, second = _create(client, item(product, 1)), _create(client, item(product, 1))
    calls = []

    def record(state):
        if state.is_select:
            calls.append(state.statement)

    event.listen(SessionLocal, "do_orm_execute", record)
    try:
        for run in (
            lambda s: order_service.merge_orders(s, second["id"], first["id"]),
            lambda s: order_service.update_order(s, second["id"], OrderUpdate(status="cancelled")),
            lambda s: order_service.delete_order(s, second["id"]),
        ):
            calls.clear()
            with SessionLocal() as session:
                run(session)
            sql = str(calls[0].compile(dialect=postgresql.dialect()))
            assert "FROM orders" in sql and sql.rstrip().endswith("FOR UPDATE")
    finally:
        event.remove(SessionLocal, "do_orm_execute", record)
    assert _stock(db, product) == 10
