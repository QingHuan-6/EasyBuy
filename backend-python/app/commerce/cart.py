"""Transactional shopping operations shared by HTTP handlers and agent tools."""

from collections import defaultdict
from decimal import Decimal

from app.core.errors import fail, require
from app.core.values import camel, uid
from app.domain import Cart


def cart(d, aid, lock=False):
    rows = d.all(
        """select c.cart_item_id,c.product_id,c.sku_id,p.name,p.image_url,coalesce(s.price,p.price) price,
        c.quantity,c.selected,coalesce(s.stock_status,p.stock_status) stock_status,m.merchant_id,m.name merchant_name
        from cart_items c join products p using(product_id) join merchants m using(merchant_id)
        left join product_skus s on c.sku_id=s.sku_id where c.account_id=%s
        order by c.created_at,c.cart_item_id"""
        + (" for update" if lock else ""),
        aid,
    )
    selected = [x for x in rows if x["selected"]]
    amount = "%.2f" % sum(x["quantity"] * x["price"] for x in selected)
    return Cart(
        items=list(map(camel, rows)),
        summary=dict(
            selectedCount=sum(x["quantity"] for x in selected),
            totalAmount=amount,
            payAmount=amount,
            discountAmount="0.00",
        ),
    ).wire()


def change_cart(d, aid, method, b, item=""):
    if method == "POST":
        pid = require(b.get("product_id"), "empty_product_id", "商品 ID 不能为空", 400)
        sku = b.get("sku_id", "")
        row = d.one(
            """select s.sku_id from products p join merchants m using(merchant_id) join product_skus s using(product_id)
            where p.product_id=%s and p.status='active' and m.status='active' and (%s='' or s.sku_id=%s)
            order by s.sku_id limit 1""",
            pid,
            sku,
            sku,
        )
        require(row, "product_not_found", "商品或规格不存在")
        d.run(
            """insert into cart_items(cart_item_id,account_id,product_id,sku_id,quantity,selected,created_at,updated_at)
         values(%s,%s,%s,%s,%s,1,now(),now()) on duplicate key update quantity=quantity+values(quantity),selected=1,updated_at=now()""",
            uid("cart"),
            aid,
            pid,
            row["sku_id"],
            max(1, int(b.get("quantity", 1))),
        )
    else:
        where = "account_id=%s and cart_item_id=%s"
        require(
            d.one(
                "select cart_item_id from cart_items where " + where + " for update",
                aid,
                item,
            ),
            "cart_item_not_found",
            "购物车项不存在",
        )
        if method == "DELETE":
            d.run("delete from cart_items where " + where, aid, item)
        else:
            fields = {k: b[k] for k in ("quantity", "selected") if b.get(k) is not None}
            if int(fields.get("quantity", 1)) < 1:
                fields.pop("quantity", None)
            if not fields:
                return cart(d, aid)
            if "selected" in fields and not isinstance(fields["selected"], bool):
                fail()
            d.update("cart_items", where, [aid, item], fields)
    return cart(d, aid)


def discounts(d, aid):
    c = cart(d, aid)
    total = Decimal(c["summary"]["totalAmount"])
    subtotals = defaultdict(Decimal)
    for i in c["items"]:
        if i["selected"]:
            subtotals[i["merchantId"]] += Decimal(i["price"]) * i["quantity"]
    lines = []
    discount = Decimal(0)
    for kind, rows in [
        (
            "promotion",
            d.all(
                "select * from promotion_rules where status='active' and now() between start_at and end_at"
            ),
        ),
        (
            "coupon",
            d.all(
                "select c.*,u.user_coupon_id from coupons c join user_coupons u using(coupon_id) where u.account_id=%s and u.status='unused' and c.status='active' and now() between start_at and end_at",
                aid,
            ),
        ),
    ]:
        for r in rows:
            base = subtotals[r["merchant_id"]] if r["scope"] == "merchant" else total
            if base < r["threshold_amount"]:
                continue
            if r["type"] == "percentage" and not 0 < (r.get("discount_rate") or 0) < 1:
                continue
            n = (
                base * r.get("discount_rate", 0)
                if r["type"] == "percentage"
                else min(base, r["discount_amount"])
            )
            if n > 0:
                lines.append(
                    dict(
                        type=kind,
                        id=r["user_coupon_id" if kind == "coupon" else "promotion_id"],
                        name=r["name"],
                        amount=f"{n:.2f}",
                    )
                )
                discount += n
    discount = min(total, discount)
    return dict(
        total_amount=f"{total:.2f}",
        pay_amount=f"{total - discount:.2f}",
        discount_amount=f"{discount:.2f}",
        lines=lines,
    )
