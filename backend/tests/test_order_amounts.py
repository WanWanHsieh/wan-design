"""下單金額:規格、布料加價、特價、客製加價。"""

from datetime import date, timedelta

import pytest
from factories import (
    item,
    make_custom_product,
    make_material,
    make_stock_product,
    make_variant,
    order_payload,
)

ORDERS = "/api/v1/storefront/orders"
TODAY = date.today()


def _create(client, *items):
    response = client.post(ORDERS, json=order_payload(*items))
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    ("sale", "expected_unit"),
    [
        ({}, 100),
        ({"sale_price": 80}, 80),
        ({"sale_price": 80, "sale_starts_at": TODAY - timedelta(days=3)}, 80),
        ({"sale_price": 80, "sale_starts_at": TODAY + timedelta(days=3)}, 100),
        ({"sale_price": 80, "sale_ends_at": TODAY - timedelta(days=3)}, 100),
    ],
    ids=["no-sale", "open-sale", "running-sale", "future-sale", "expired-sale"],
)
def test_sale_price_applies_only_within_period(client, db, sale, expected_unit):
    product = make_stock_product(db, price=100, **sale)
    order = _create(client, item(product, 3))
    assert order["items"][0]["unit_price"] == expected_unit
    assert order["total_amount"] == expected_unit * 3


def test_material_addon_is_added_to_sale_price(client, db):
    product = make_custom_product(db, price=200, sale_price=180)
    material = make_material(db, addon=30)
    order = _create(client, item(product, 2, material_id=material.id))
    assert order["items"][0]["unit_price"] == 210
    assert order["total_amount"] == 420


def test_variant_price_replaces_product_price(client, db):
    product = make_stock_product(db, price=100, sale_price=10)
    variant = make_variant(db, product, price=150)
    order = _create(client, item(product, 2, variant_id=variant.id))
    assert order["items"][0]["variant_name_snapshot"] == variant.name
    assert order["total_amount"] == 300


def test_variant_with_material_and_multiple_lines_are_summed(client, db):
    custom = make_custom_product(db, price=200)
    variant = make_variant(db, custom, price=250, track_stock=False)
    material = make_material(db, addon=12.5)
    stock = make_stock_product(db, price=99.9)
    order = _create(client, item(custom, 2, variant_id=variant.id, material_id=material.id), item(stock, 3))
    assert [line["subtotal"] for line in order["items"]] == [525, 299.7]
    assert order["total_amount"] == 824.7


def test_customer_cannot_override_price_or_extra_charge(client, db):
    product = make_stock_product(db, price=100)
    response = client.post(
        ORDERS,
        json=order_payload(item(product, 2, unit_price=1, extra_charge=-99), total_amount=1),
    )
    assert response.status_code == 201
    assert response.json()["total_amount"] == 200
    assert response.json()["items"][0]["extra_charge"] == 0


def test_notifications_go_to_fakes(client, db, external_calls):
    order = _create(client, item(make_stock_product(db)))
    assert external_calls["email"] == [order["order_no"]]
    assert len(external_calls["line"]) == 1
