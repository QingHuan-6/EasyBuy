from fastapi import APIRouter

from app import commerce as biz
from app.core.errors import fail
from app.core.values import page
from app.domain import Cart
from app.httpapi.dependencies import Context
from app.httpapi.schemas import AddItem, UpdateItem
from app.store.mysql import db

router = APIRouter(tags=["cart"])


@router.get("/coupons/available")
@router.get("/coupons/mine")
def coupons(ctx: Context):
    with db() as d:
        return page(
            biz.coupons(d, ctx.account_id, ctx.path.endswith("mine")), ctx.query
        )


@router.post("/coupons/{rest:path}")
def claim(ctx: Context):
    with db() as d:
        if ctx.path.startswith("coupons/") and ctx.path.endswith(":claim"):
            return biz.coupons(d, ctx.account_id, claim=ctx.path[8:-6])
        fail("not_found", "接口不存在", 404)


@router.get("/cart", response_model=Cart, response_model_exclude_none=True)
def cart(ctx: Context):
    with db() as d:
        return biz.cart(d, ctx.account_id)


@router.get("/cart/discount-preview")
def discount_preview(ctx: Context):
    with db() as d:
        return biz.discounts(d, ctx.account_id)


@router.post("/cart/items", response_model=Cart, response_model_exclude_none=True)
def add_item(ctx: Context, body: AddItem):
    with db() as d:
        return biz.change_cart(d, ctx.account_id, "POST", body.data())


@router.patch(
    "/cart/items/{rest:path}", response_model=Cart, response_model_exclude_none=True
)
def update_item(ctx: Context, rest: str, body: UpdateItem):
    with db() as d:
        return biz.change_cart(
            d, ctx.account_id, "PATCH", body.data(), rest.split("/")[-1]
        )


@router.delete("/cart/items/{rest:path}")
def change_cart(ctx: Context):
    with db() as d:
        return biz.change_cart(
            d, ctx.account_id, ctx.method, ctx.body, ctx.path.split("/")[-1]
        )
