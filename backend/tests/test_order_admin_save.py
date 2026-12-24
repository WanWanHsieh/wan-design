"""後台儲存訂單時,既有品項金額不可依目前商品價格重算。"""

import pytest
from factories import (
    auth_header,
    item,
    make_admin,
    make_custom_product,
    make_material,
    make_stock_product,
    order_payload,
)

ADMIN_ORDERS = "/api/v1/admin/orders"


@pytest.fixture()
def scenario(client, db):
    product = make_custom_product(db, price=200)
    material = make_material(db, addon=30)
    line = item(product, 2, material_id=material.id)
    order = client.post("/api/v1/storefront/orders", json=order_payload(line)).json()
    assert order["total_amount"] == 460

    product.base_price = 999
    material.price_addon = 99
    db.commit()
    headers = auth_header(make_admin(db, "orders.read", "orders.write"))
    return {
        "url": f"{ADMIN_ORDERS}/{order['id']}",
        "line": line,
        "headers": headers,
        "product": product,
        "material": material,
        "item_id": order["items"][0]["id"],
    }


@pytest.mark.parametrize("send_items", [False, True], ids=["without-items", "with-same-items"])
def test_saving_order_keeps_original_amount(client, scenario, send_items):
    body = {"notes": "改備註", "status": "shipped"}
    if send_items:
        body["items"] = [scenario["line"]]
    response = client.put(scenario["url"], json=body, headers=scenario["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["total_amount"] == 460
    assert response.json()["items"][0]["unit_price"] == 230
    assert response.json()["items"][0]["id"] == scenario["item_id"]


def test_saving_keeps_items_of_discontinued_product(client, db, scenario):
    scenario["product"].status = "draft"
    scenario["material"].status = "discontinued"
    db.commit()
    response = client.put(scenario["url"], json={"items": [scenario["line"]]}, headers=scenario["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["total_amount"] == 460


def test_adjustment_is_added_to_original_items(client, scenario):
    response = client.put(scenario["url"], json={"adjustment_amount": -60}, headers=scenario["headers"])
    assert response.json()["total_amount"] == 400


def test_only_newly_added_item_uses_current_price(client, db, scenario):
    added = make_stock_product(db, price=50)
    response = client.put(
        scenario["url"],
        json={"items": [scenario["line"], item(added, 1, extra_charge=20)]},
        headers=scenario["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["total_amount"] == 530


@pytest.mark.parametrize(
    "field",
    ["adjustment_amount", "status", "customer_name", "phone", "shipping_method", "expected_delivery_date"],
)
def test_explicit_null_keeps_required_field_unchanged(client, scenario, field):
    client.put(scenario["url"], json={"adjustment_amount": -60}, headers=scenario["headers"])
    before = client.get(scenario["url"], headers=scenario["headers"]).json()
    response = client.put(scenario["url"], json={field: None}, headers=scenario["headers"])
    assert response.status_code == 200, response.text
    assert response.json()[field] == before[field]
    assert response.json()["total_amount"] == 400
