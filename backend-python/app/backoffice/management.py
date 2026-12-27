from datetime import datetime

from app import commerce as biz
from app.accounts.service import profile
from app.backoffice.documents import document
from app.conversation.sessions import trace_rows
from app.core.errors import fail, require
from app.core.values import camel, page, public, uid
from app.store.catalog import products


def runs(d, key, q):
    if key == "runs":
        runs = d.all(
            "select r.*,left(u.content,48) query_title from agent_runs r join user_messages u using(message_id) order by r.created_at desc"
        )
        return page(list(map(public, runs)), q)
    return trace_rows(d, None, key.split("/")[1])


def documents(d, mid, method, b, q, parse):
    clause, args = (" where merchant_id=%s", [mid]) if mid is not None else ("", [])
    if method == "POST":
        return document(d, mid or b.get("merchant_id", ""), b, parse)
    return page(
        list(
            map(
                public,
                d.all(
                    "select document_id,merchant_id,title,doc_type,status,chunk_count,source_url,content_hash,created_at from knowledge_documents"
                    + clause
                    + " order by created_at desc",
                    *args,
                ),
            )
        ),
        q,
    )


def orders(d, mid, key, method, b, q):
    if method == "GET":
        return page(biz.orders(d, mid=mid), q)
    if b.get("status") not in (
        "pending_ship",
        "shipped",
        "completed",
        "canceled",
        "refund_requested",
        "refunded",
    ):
        fail("bad_status", "订单状态不合法")
    return biz.transition(d, None, key, b.get("status"), mid=mid)


def reviews(d, mid, key, method, b, q):
    if method == "GET":
        return page(biz.reviews(d, mid=mid), q)
    if mid:
        if not key.endswith(":reply"):
            fail()
        key = key[:-6]
        require(
            d.run(
                "update product_reviews r join products p using(product_id) set merchant_reply=%s,merchant_replied_at=now() where review_id=%s and p.merchant_id=%s",
                b.get("reply", ""),
                key,
                mid,
            )
        )
    else:
        if b.get("status") not in ("visible", "hidden", "deleted"):
            fail()
        d.run(
            "update product_reviews set status=%s where review_id=%s",
            b["status"],
            key,
        )
    return require(
        next((x for x in biz.reviews(d, mid=mid) if x["review_id"] == key), None)
    )


def create_promotion(d, mid, b):
    key = uid("promo")
    fields = {
        k: b[k]
        for k in [
            "name",
            "scope",
            "merchant_id",
            "product_id",
            "category_id",
            "type",
            "threshold_amount",
            "discount_amount",
            "discount_rate",
            "stackable",
            "start_at",
            "end_at",
            "status",
        ]
        if k in b
    }
    for k in ["start_at", "end_at"]:
        fields[k] = (
            datetime.fromisoformat(b[k].replace("Z", "+00:00"))
            .astimezone()
            .replace(tzinfo=None)
        )
    if mid:
        fields.update(merchant_id=mid, scope="merchant")
    if fields["start_at"] >= fields["end_at"] or not fields.get("name"):
        fail()
    d.insert("promotion_rules", promotion_id=key, **fields)
    return public(d.one("select * from promotion_rules where promotion_id=%s", key))


def resources(d, table, mid, key, method, b, q):
    clause, args = (" where merchant_id=%s", [mid]) if mid is not None else ("", [])
    sqltable, pk, formats = {
        "accounts": ("accounts", "account_id", profile),
        "merchants": ("merchants", "merchant_id", camel),
        "products": ("products", "product_id", camel),
        "promotions": ("promotion_rules", "promotion_id", public),
    }[table]
    if method == "PATCH":
        status = b.get("status")
        valid = (
            {"active", "inactive"}
            | ({"risk"} if table != "promotions" else set())
            | ({"deleted"} if table == "products" else set())
        )
        if status not in valid:
            fail()
        cond = pk + "=%s" + (" and merchant_id=%s" if mid else "")
        require(d.one(f"select {pk} from {sqltable} where " + cond, key, *args))
        d.run(f"update {sqltable} set status=%s where " + cond, status, key, *args)
        if table == "accounts" and status != "active":
            d.run("delete from auth_tokens where account_id=%s", key)
        if table == "products":
            return products(d, key, all_status=True)
        return formats(d.one(f"select * from {sqltable} where " + cond, key, *args))
    if table == "merchants":
        return page(
            [
                camel(r)
                for r in d.all(
                    "select merchant_id,name,logo_url,description,service_phone,status from merchants order by merchant_id"
                )
            ],
            q,
        )
    if table == "products":
        return page(products(d, all_status=True), q)
    return page(
        [
            formats(r)
            for r in d.all(
                f"select * from {sqltable}"
                + clause
                + f" order by created_at desc,{pk} desc",
                *args,
            )
        ],
        q,
    )
