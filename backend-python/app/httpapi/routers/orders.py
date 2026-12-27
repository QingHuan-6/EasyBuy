from fastapi import APIRouter

from app import commerce as biz
from app.core.errors import fail
from app.core.values import page
from app.domain import Order
from app.httpapi.dependencies import Context
from app.httpapi.schemas import OrderAction, Page, Review
from app.store.mysql import db

router = APIRouter(tags=["orders"])


@router.get("/orders", response_model=Page[Order], response_model_exclude_none=True)
def orders(ctx: Context):
    with db() as d:
        return page(biz.orders(d, ctx.account_id), ctx.query)


@router.post("/orders:checkout")
def checkout(ctx: Context):
    with db() as d:
        return biz.checkout(d, ctx.account_id)


@router.get("/orders/{rest:path}")
@router.post("/orders/{rest:path}")
def order(ctx: Context):
    with db() as d:
        key, _, action = ctx.path[7:].partition(":")
        if ctx.method == "GET":
            return biz.orders(d, ctx.account_id, oid=key)
        if action == "review":
            return biz.review(
                d,
                ctx.account_id,
                *key.split("/items/"),
                Review.model_validate(ctx.body).data(),
            )
        if action not in ("pay", "cancel", "confirm-receipt"):
            fail("not_found", "接口不存在", 404)
        body = OrderAction.model_validate(ctx.body)
        return biz.transition(
            d,
            ctx.account_id,
            key,
            action,
            method=body.method or "",
            reason=body.reason or "",
        )
