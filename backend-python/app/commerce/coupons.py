"""Transactional shopping operations shared by HTTP handlers and agent tools."""

from datetime import datetime

from app.core.errors import fail, require
from app.core.values import public, uid


def coupons(d, aid, mine=False, claim=None):
    if claim:
        c = require(
            d.one(
                "select * from coupons where coupon_id=%s and status='active' and now() between start_at and end_at for update",
                claim,
            )
        )
        count = d.one(
            "select count(*) n from user_coupons where account_id=%s and coupon_id=%s",
            aid,
            claim,
        )["n"]
        if count >= c["per_user_limit"] or (
            c["total_count"] and c["claimed_count"] >= c["total_count"]
        ):
            fail("claim_failed", "无法领取", 409)
        key = uid("uc")
        d.insert(
            "user_coupons",
            user_coupon_id=key,
            coupon_id=claim,
            account_id=aid,
            claimed_at=datetime.now(),
        )
        d.run(
            "update coupons set claimed_count=claimed_count+1 where coupon_id=%s", claim
        )
        return next(x for x in coupons(d, aid, True) if x["user_coupon_id"] == key)
    if not mine:
        return list(
            map(
                public,
                d.all(
                    "select * from coupons where status='active' and now() between start_at and end_at order by created_at desc,coupon_id desc"
                ),
            )
        )
    out = []
    for u in d.all(
        "select * from user_coupons where account_id=%s order by claimed_at desc,user_coupon_id desc",
        aid,
    ):
        out.append(
            dict(
                public(u),
                coupon=public(
                    d.one("select * from coupons where coupon_id=%s", u["coupon_id"])
                ),
            )
        )
    return out
