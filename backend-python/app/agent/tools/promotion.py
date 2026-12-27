"""提供促销查询、领券和个人优惠券查询。"""

from pydantic import BaseModel

from app import commerce
from app.store.catalog import active_promotions

from .base import Definition, FilteredList, Identifier, NoArgs


class ClaimCoupon(BaseModel):
    coupon_id: Identifier


def mine(d, aid, args):
    """先按状态过滤当前账号的优惠券，再按请求数量返回，最多十条。"""
    status = args.get("status")
    return dict(
        items=[
            c
            for c in commerce.coupons(d, aid, True)
            if not status or c["status"] == status
        ][: min(10, args["limit"])]
    )


TOOLS = {
    "list_promotions": Definition(
        NoArgs, lambda d, aid, args: dict(items=active_promotions(d))
    ),
    "list_coupons": Definition(
        NoArgs, lambda d, aid, args: dict(items=commerce.coupons(d, aid))
    ),
    "list_user_coupons": Definition(FilteredList, mine),
    "claim_coupon": Definition(
        ClaimCoupon,
        lambda d, aid, args: commerce.coupons(d, aid, claim=args["coupon_id"]),
    ),
}
