from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.rate_limit import order_create_rate_limit, order_lookup_rate_limit
from app.schemas.order import OrderCreate, OrderLookupIn, OrderLookupOut, OrderOut
from app.services import order_service

router = APIRouter(prefix="/orders", tags=["storefront-orders"])


@router.post(
    "", response_model=OrderOut, status_code=201, dependencies=[Depends(order_create_rate_limit)]
)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)):
    return order_service.create_order(db, payload)


# 用 POST 是為了讓姓名與電話放在內容裡,不會留在網址與伺服器紀錄
@router.post(
    "/lookup", response_model=list[OrderLookupOut], dependencies=[Depends(order_lookup_rate_limit)]
)
def lookup_orders(payload: OrderLookupIn, db: Session = Depends(get_db)):
    return order_service.lookup_orders(db, payload.phone, payload.real_name)
