"""測試資料建立工具(只能在 conftest 完成隔離設定後匯入)。"""

from itertools import count

from app.core.security import create_access_token, hash_password
from app.models.admin_user import AdminUser
from app.models.material import Material
from app.models.product import Product
from app.models.product_variant import ProductVariant
from app.models.rbac import Permission, Role

_seq = count(1)
PASSWORD = "correct-password"


def _save(db, obj):
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def make_admin(db, *permissions: str, **overrides) -> AdminUser:
    n = next(_seq)
    fields = {
        "email": f"admin{n}@example.com",
        "password_hash": hash_password(PASSWORD),
        "full_name": f"Admin {n}",
    } | overrides
    admin = AdminUser(**fields)
    if permissions:
        existing = {p.code: p for p in db.query(Permission).all()}
        admin.roles = [
            Role(
                name=f"role{n}",
                permissions=[existing.get(code) or Permission(code=code) for code in permissions],
            )
        ]
    return _save(db, admin)


def auth_header(admin: AdminUser) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token('admin_user', admin.id)}"}


def make_stock_product(db, stock: int = 10, price: float = 100, **overrides) -> Product:
    """現貨商品:追蹤庫存、不選布料。"""
    n = next(_seq)
    fields = {
        "sku": f"SKU{n}",
        "name": f"商品{n}",
        "slug": f"product-{n}",
        "base_price": price,
        "status": "active",
        "track_stock": True,
        "stock_quantity": stock,
        "requires_material": False,
    } | overrides
    return _save(db, Product(**fields))


def make_custom_product(db, price: float = 200, **overrides) -> Product:
    """訂製商品:不追蹤庫存、必須選布料。"""
    fields = {"track_stock": False, "requires_material": True} | overrides
    return make_stock_product(db, stock=0, price=price, **fields)


def make_variant(db, product: Product, price: float = 150, stock: int = 5, **overrides) -> ProductVariant:
    fields = {
        "product_id": product.id,
        "name": f"規格{next(_seq)}",
        "price": price,
        "track_stock": True,
        "stock_quantity": stock,
    } | overrides
    return _save(db, ProductVariant(**fields))


def make_material(db, addon: float = 30, **overrides) -> Material:
    fields = {"name": f"布料{next(_seq)}", "unit_cost": 1, "price_addon": addon} | overrides
    return _save(db, Material(**fields))


def item(product: Product, quantity: int = 1, **extra) -> dict:
    return {"product_id": product.id, "quantity": quantity, **extra}


def order_payload(*items: dict, **overrides) -> dict:
    return {
        "real_name": "王小明",
        "contact_source": "line",
        "customer_name": "小明",
        "phone": "0912345678",
        "shipping_method": "family_mart",
        "shipping_store_code": "12345",
        "expected_delivery_date": "2030-01-01",
        "items": list(items),
    } | overrides
