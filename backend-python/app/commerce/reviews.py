"""Transactional shopping operations shared by HTTP handlers and agent tools."""

from app.commerce.orders import orders
from app.core.errors import fail
from app.core.values import js, public, uid


def reviews(d, pid=None, mid=None):
    where, args = ["1=1"], []
    if pid is not None:
        where.append("r.product_id=%s and r.status='visible'")
        args.append(pid)
    if mid is not None:
        where.append("p.merchant_id=%s")
        args.append(mid)
    return list(
        map(
            public,
            d.all(
                "select r.*,a.username from product_reviews r join accounts a using(account_id) join products p using(product_id) where "
                + " and ".join(where)
                + " order by r.created_at desc",
                *args,
            ),
        )
    )


def review(d, aid, oid, item, b):
    o = orders(d, aid, oid=oid)
    r = next((i for i in o["items"] if i["order_item_id"] == item), None)
    if not r or o["status"] != "completed" or not 1 <= int(b.get("rating", 0)) <= 5:
        fail("review_failed", "评价失败", 409)
    key = uid("rev")
    d.insert(
        "product_reviews",
        review_id=key,
        order_id=oid,
        order_item_id=item,
        account_id=aid,
        product_id=r["product_id"],
        sku_id=r["sku_id"],
        rating=b["rating"],
        content=b.get("content", ""),
        tags_json=js(b.get("tags", [])),
    )
    return next(x for x in reviews(d, r["product_id"]) if x["review_id"] == key)
