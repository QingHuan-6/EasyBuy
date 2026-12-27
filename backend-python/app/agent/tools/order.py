"""处理订单查询、状态变更与商品评价。"""

from pydantic import BaseModel, Field

from app import commerce

from .base import Definition, FilteredList, Identifier, Limited


class OrderKey(BaseModel):
    order_id: Identifier


class PayOrder(OrderKey):
    method: str | None = None


class CancelOrder(OrderKey):
    reason: str | None = None


class ListReviews(Limited):
    product_id: Identifier


class CreateReview(OrderKey):
    order_item_id: Identifier
    rating: int = Field(ge=1, le=5)
    content: str | None = None
    tags: list[str] | None = None


def transition(action):
    """由注册表固定支付、取消或确认收货动作，业务层校验订单归属及当前状态。"""

    def handle(d, aid, args):
        return commerce.transition(
            d,
            aid,
            args["order_id"],
            action,
            method=args.get("method", ""),
            reason=args.get("reason", ""),
        )

    return handle


def list_orders(d, aid, args):
    """先按状态筛选当前账号的订单，再截取最多十条供模型使用。"""
    status = args.get("status")
    return dict(
        items=[
            o for o in commerce.orders(d, aid) if not status or o["status"] == status
        ][: min(10, args["limit"])]
    )


TOOLS = {
    "list_orders": Definition(FilteredList, list_orders),
    "get_order": Definition(
        OrderKey, lambda d, aid, args: commerce.orders(d, aid, oid=args["order_id"])
    ),
    "pay_order": Definition(PayOrder, transition("pay")),
    "cancel_order": Definition(CancelOrder, transition("cancel")),
    "confirm_receipt": Definition(OrderKey, transition("confirm-receipt")),
    "list_product_reviews": Definition(
        ListReviews,
        lambda d, aid, args: dict(
            items=commerce.reviews(d, args["product_id"])[: args["limit"]]
        ),
    ),
    "create_product_review": Definition(
        CreateReview,
        lambda d, aid, args: commerce.review(
            d, aid, args["order_id"], args["order_item_id"], args
        ),
    ),
}
