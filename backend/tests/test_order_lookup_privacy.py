"""前台查訂單不需登入,回應不可包含完整電話與地址;後台與下單結果不受影響。"""

import pytest
from factories import auth_header, item, make_admin, make_stock_product, order_payload

from app.schemas.order import mask_address, mask_phone

ORDERS = "/api/v1/storefront/orders"
ADDRESS = "台北市大安區信義路四段1號5樓"
WHO = {"real_name": "王小明", "phone": "0912345678"}


@pytest.fixture
def order(client, db):
    payload = order_payload(
        item(make_stock_product(db)),
        shipping_method="address",
        shipping_store_code=None,
        shipping_address=ADDRESS,
    )
    response = client.post(ORDERS, json=payload)
    assert response.status_code == 201
    return response.json()


def test_lookup_masks_phone_and_address(client, order):
    response = client.post(f"{ORDERS}/lookup", json=WHO)
    assert response.status_code == 200
    [found] = response.json()
    assert (found["phone"], found["shipping_address"]) == ("0912***678", "台北市大安區***")
    assert WHO["phone"] not in response.text
    assert "信義路" not in response.text
    # 其他欄位照常回傳
    assert (found["order_no"], found["total_amount"], len(found["items"])) == (
        order["order_no"],
        order["total_amount"],
        1,
    )


def test_lookup_still_needs_exact_name_and_phone(client, order):
    for wrong in ({"real_name": "王大明"}, {"phone": "0912***678"}):
        assert client.post(f"{ORDERS}/lookup", json=WHO | wrong).status_code == 404


def test_lookup_does_not_accept_personal_data_in_url(client, order):
    assert client.get(f"{ORDERS}/lookup", params=WHO).status_code == 405
    assert client.post(f"{ORDERS}/lookup", params=WHO).status_code == 422


def test_store_pickup_has_no_address(client, db):
    client.post(ORDERS, json=order_payload(item(make_stock_product(db))))
    [found] = client.post(f"{ORDERS}/lookup", json=WHO).json()
    assert (found["shipping_address"], found["shipping_store_code"]) == (None, "12345")


def test_admin_still_sees_full_details(client, db, order):
    headers = auth_header(make_admin(db, "orders.read"))
    detail = client.get(f"/api/v1/admin/orders/{order['id']}", headers=headers).json()
    [listed] = client.get("/api/v1/admin/orders", headers=headers).json()
    for shown in (order, detail, listed):
        assert (shown["phone"], shown["shipping_address"]) == (WHO["phone"], ADDRESS)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("106台北市大安區信義路1號", "106台北市大安區***"),
        ("花蓮縣花蓮市中山路1號", "花蓮縣花蓮市***"),
        ("新竹市東區光復路1號", "新竹市東區***"),
        ("板橋區文化路1號", "板橋區***"),
        ("台北市信義路1號", "台北市***"),
        ("信義路四段1號5樓", "***"),
        ("Main St. 1", "***"),
    ],
)
def test_mask_address(address, expected):
    assert mask_address(address) == expected


@pytest.mark.parametrize(
    ("phone", "expected"),
    [("0912345678", "0912***678"), ("0912-345-678", "0912***678"), ("22345678", "***78"), ("1", "***1")],
)
def test_mask_phone(phone, expected):
    assert mask_phone(phone) == expected
