"""後台編輯商品不可覆蓋庫存。"""

import pytest
from factories import (
    auth_header,
    item,
    make_admin,
    make_stock_product,
    make_variant,
    order_payload,
)

PRODUCTS = "/api/v1/admin/products"


@pytest.fixture()
def headers(db):
    return auth_header(make_admin(db, "products.read", "products.write"))


@pytest.mark.parametrize(
    "body",
    [{"name": "新名稱"}, {"name": "新名稱", "stock_quantity": None, "track_stock": None}],
    ids=["omitted", "explicit-null"],
)
def test_editing_product_keeps_stock_decremented_by_orders(client, db, headers, body):
    product = make_stock_product(db, stock=10)
    client.post("/api/v1/storefront/orders", json=order_payload(item(product, 4)))

    response = client.put(f"{PRODUCTS}/{product.id}", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["stock_quantity"] == 6
    assert response.json()["track_stock"] is True


def test_editing_variant_without_stock_keeps_it(client, db, headers):
    product = make_stock_product(db)
    variant = make_variant(db, product, stock=5)
    client.post("/api/v1/storefront/orders", json=order_payload(item(product, 2, variant_id=variant.id)))

    response = client.put(
        f"{PRODUCTS}/{product.id}",
        json={"variants": [{"id": variant.id, "name": "改名", "price": 175}]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    saved = response.json()["variants"][0]
    assert (saved["id"], saved["stock_quantity"], saved["track_stock"]) == (variant.id, 3, True)


def test_explicit_stock_value_is_applied(client, db, headers):
    product = make_stock_product(db, stock=10)
    response = client.put(f"{PRODUCTS}/{product.id}", json={"stock_quantity": 25}, headers=headers)
    assert response.json()["stock_quantity"] == 25
