"""Transactional shopping operations shared by HTTP handlers and agent tools."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from app.commerce.cart import cart
from app.core.errors import fail, require
from app.core.values import public, uid
from app.domain import Order


def expire(d):
    d.run(
        "update orders set status='closed_timeout',closed_at=now(),cancel_reason='支付超时自动关闭',updated_at=now() where status='pending_payment' and payment_deadline_at<now()"
    )
    d.run(
        "update payments p join orders o using(order_id) set p.status='expired',p.updated_at=now() where p.status='pending' and o.status='closed_timeout'"
    )


def orders(d, aid=None, mid=None, oid=None):
    expire(d)
    sql = "select o.*,m.name merchant_name from orders o join merchants m using(merchant_id) where 1=1"
    args = []
    for col, val in [("account_id", aid), ("merchant_id", mid), ("order_id", oid)]:
        if val is not None:
            sql += " and o." + col + "=%s"
            args.append(val)
    out = []
    for row in d.all(sql + " order by o.created_at desc,o.order_id desc", *args):
        items = d.all(
            "select order_item_id,product_id,sku_id,name,image_url,price,quantity,merchant_id,merchant_name from order_items where order_id=%s order by order_item_id",
            row["order_id"],
        )
        out.append(
            Order.model_validate(
                dict(public(row), items=list(map(public, items)))
            ).wire()
        )
    if oid is not None:
        return require(out, "order_not_found", "订单不存在")[0]
    return out


def stock(d, pid, sku, qty):
    for table, col, key in [
        ("products", "product_id", pid),
        ("product_skus", "sku_id", sku),
    ]:
        if not key:
            continue
        pred = " and status='active'" if table == "products" and qty > 0 else ""
        if not d.run(
            f"""update {table} set stock_status=if(stock_quantity-%s>0,'in_stock','out_of_stock'),
            stock_quantity=stock_quantity-%s where {col}=%s and stock_quantity>=%s"""
            + pred,
            qty,
            qty,
            key,
            qty,
        ):
            fail("out_of_stock", "库存不足", 409)


def checkout(d, aid):
    groups = defaultdict(list)
    for i in cart(d, aid, True)["items"]:
        if i["selected"]:
            stock(d, i["productId"], i["skuId"], i["quantity"])
            groups[i["merchantId"]].append(i)
    require(groups, "empty_cart", "请选择购物车商品后再下单", 400)
    result = []
    for mid, items in groups.items():
        amount = sum(Decimal(x["price"]) * x["quantity"] for x in items)
        now = datetime.now()
        deadline = now + timedelta(minutes=30)
        oid = uid("ord")
        d.insert(
            "orders",
            order_id=oid,
            order_no=uid("O"),
            account_id=aid,
            merchant_id=mid,
            status="pending_payment",
            total_amount=amount,
            discount_amount=0,
            pay_amount=amount,
            payment_deadline_at=deadline,
            created_at=now,
            updated_at=now,
        )
        d.insert(
            "payments",
            payment_id=uid("pay"),
            order_id=oid,
            account_id=aid,
            amount=amount,
            status="pending",
            method="mock",
            expires_at=deadline,
            created_at=now,
            updated_at=now,
        )
        for x in items:
            d.insert(
                "order_items",
                order_item_id=uid("oi"),
                order_id=oid,
                product_id=x["productId"],
                sku_id=x["skuId"],
                name=x["name"],
                image_url=x["imageUrl"],
                price=x["price"],
                quantity=x["quantity"],
                merchant_id=mid,
                merchant_name=x["merchantName"],
            )
            d.run(
                "delete from cart_items where account_id=%s and cart_item_id=%s",
                aid,
                x["cartItemId"],
            )
        result.append(orders(d, aid, oid=oid))
    return {"items": result}


def transition(d, aid, oid, action, mid=None, method="", reason=""):
    expire(d)
    row = require(d.one("select * from orders where order_id=%s for update", oid))
    if (aid is not None and row["account_id"] != aid) or (
        mid is not None and row["merchant_id"] != mid
    ):
        fail("not_found", "订单不存在", 404)
    status = row["status"]
    now = datetime.now()
    updates = {}
    if (
        action == "pay"
        and status == "pending_payment"
        and row["payment_deadline_at"] > now
    ):
        updates = dict(status="pending_ship", paid_at=now)
        require(
            d.run(
                "update payments set status='success',method=%s,transaction_no=%s,paid_at=now(),updated_at=now() where order_id=%s and status='pending'",
                method.strip() or "mock_balance",
                uid("txn"),
                oid,
            )
        )
    elif action == "cancel" and status == "pending_payment":
        updates = dict(
            status="canceled",
            closed_at=now,
            cancel_reason=reason.strip()[:256] or "用户取消",
        )
        d.run(
            "update payments set status='failed',updated_at=now() where order_id=%s and status='pending'",
            oid,
        )
        # Match Go CancelOrder: reservations remain deducted on cancellation.
    elif action == "confirm-receipt" and status == "shipped":
        updates = dict(status="completed", completed_at=now)
    elif (
        aid is None
        and status in ("pending_ship", "shipped")
        and action
        in (
            "pending_ship",
            "shipped",
            "completed",
            "canceled",
            "refund_requested",
            "refunded",
        )
    ):
        updates = dict(status=action)
        if action == "completed":
            updates["completed_at"] = now
    else:
        if aid is None:
            fail("order_not_found", "订单不存在或不属于当前商家", 404)
        code, msg = {
            "pay": ("pay_failed", "订单不可支付，可能已支付、取消或超时关闭"),
            "cancel": ("cancel_failed", "订单不可取消，只有待支付订单可以取消"),
            "confirm-receipt": (
                "confirm_failed",
                "订单不可确认收货，只有已发货订单可以确认",
            ),
        }.get(action, ("order_conflict", "订单状态不允许该操作"))
        fail(code, msg, 409)
    updates["updated_at"] = now
    d.update("orders", "order_id=%s", [oid], updates)
    result = orders(d, aid, oid=oid)
    if action == "pay":
        return dict(
            order=result,
            payment=public(d.one("select * from payments where order_id=%s", oid)),
        )
    return result
