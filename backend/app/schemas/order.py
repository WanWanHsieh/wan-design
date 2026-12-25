import re
from datetime import date, datetime

from pydantic import BaseModel, Field, field_serializer, model_validator

SHIPPING_METHODS = {"family_mart", "seven_eleven", "address"}
ORDER_STATUSES = {"pending", "shipped", "completed", "cancelled"}
CONTACT_SOURCES = {"ig", "line", "fb"}


class OrderItemIn(BaseModel):
    product_id: int
    variant_id: int | None = None
    material_id: int | None = None
    quantity: int = Field(gt=0)


class CheckoutItemIn(OrderItemIn):
    """前台任何人都能送單,所以另設上限;後台編輯不受此限。"""

    quantity: int = Field(gt=0, le=999)


class AdminOrderItemIn(OrderItemIn):
    custom_note: str | None = None
    extra_charge: float = 0


class OrderItemOut(BaseModel):
    id: int
    product_id: int | None
    product_name_snapshot: str
    product_thumbnail: str | None = None
    product_image: str | None = None
    variant_id: int | None = None
    variant_name_snapshot: str | None = None
    material_id: int | None
    material_name_snapshot: str | None
    material_thumbnail: str | None = None
    material_image: str | None = None
    unit_price: float
    quantity: int
    subtotal: float
    is_completed: bool
    custom_note: str | None = None
    extra_charge: float = 0

    class Config:
        from_attributes = True


class OrderItemCompletionUpdate(BaseModel):
    is_completed: bool


class OrderLookupIn(BaseModel):
    real_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=50)


class OrderMergeIn(BaseModel):
    secondary_order_id: int


def check_shipping_fields(
    shipping_method: str, shipping_store_code: str | None, shipping_address: str | None
) -> None:
    if shipping_method not in SHIPPING_METHODS:
        raise ValueError("Invalid shipping_method")
    if shipping_method in {"family_mart", "seven_eleven"}:
        if not shipping_store_code:
            raise ValueError("shipping_store_code is required for this shipping method")
    elif shipping_method == "address":
        if not shipping_address:
            raise ValueError("shipping_address is required for address shipping")


class OrderCreate(BaseModel):
    real_name: str = Field(min_length=1, max_length=100)
    contact_source: str
    customer_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=20)
    shipping_method: str
    shipping_store_code: str | None = Field(default=None, max_length=50)
    shipping_address: str | None = Field(default=None, max_length=255)
    expected_delivery_date: date
    notes: str | None = Field(default=None, max_length=1000)
    items: list[CheckoutItemIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_shipping_fields(self) -> "OrderCreate":
        check_shipping_fields(self.shipping_method, self.shipping_store_code, self.shipping_address)
        if self.contact_source not in CONTACT_SOURCES:
            raise ValueError("Invalid contact_source")
        return self


class OrderUpdate(BaseModel):
    real_name: str | None = Field(default=None, min_length=1, max_length=100)
    contact_source: str | None = None
    customer_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=1, max_length=20)
    shipping_method: str | None = None
    shipping_store_code: str | None = None
    shipping_address: str | None = None
    expected_delivery_date: date | None = None
    status: str | None = None
    notes: str | None = None
    adjustment_amount: float | None = None
    adjustment_note: str | None = None
    items: list[AdminOrderItemIn] | None = Field(default=None, min_length=1)


class OrderOut(BaseModel):
    id: int
    order_no: str
    real_name: str | None = None
    contact_source: str | None = None
    customer_name: str
    phone: str
    shipping_method: str
    shipping_store_code: str | None
    shipping_address: str | None
    expected_delivery_date: date
    total_amount: float
    status: str
    notes: str | None
    adjustment_amount: float = 0
    adjustment_note: str | None = None
    created_at: datetime
    items: list[OrderItemOut] = []

    class Config:
        from_attributes = True


# 開頭的郵遞區號、縣市、鄉鎮市區(都可省略)
_ADDRESS_AREA = re.compile(r"^\s*\d*\s*(?:.{2}[縣市])?(?:.{1,3}?[區鄉鎮市])?")
_MASK = "***"


def mask_phone(phone: str) -> str:
    """0912345678 -> 0912***678;太短的號碼只留末兩碼。"""
    phone = phone.strip()
    return f"{phone[:4]}{_MASK}{phone[-3:]}" if len(phone) >= 9 else f"{_MASK}{phone[-2:]}"


def mask_address(address: str) -> str:
    """只留縣市與鄉鎮市區;看不出地區時全部遮住。"""
    return f"{_ADDRESS_AREA.match(address).group().strip()}{_MASK}"


class OrderLookupOut(OrderOut):
    """前台查訂單不需登入,知道姓名與電話就能查,所以地址與電話只回傳一部分。"""

    @field_serializer("phone")
    def _mask_phone(self, value: str) -> str:
        return mask_phone(value)

    @field_serializer("shipping_address")
    def _mask_address(self, value: str | None) -> str | None:
        return mask_address(value) if value else value


class OrderListItemOut(BaseModel):
    id: int
    order_no: str
    real_name: str | None = None
    contact_source: str | None = None
    customer_name: str
    phone: str
    shipping_method: str
    shipping_store_code: str | None
    shipping_address: str | None
    expected_delivery_date: date
    total_amount: float
    status: str
    notes: str | None
    adjustment_amount: float = 0
    adjustment_note: str | None = None
    created_at: datetime
    items: list[OrderItemOut] = []

    class Config:
        from_attributes = True
