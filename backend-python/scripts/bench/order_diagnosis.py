"""订单与支付边界故障回放：固定路由与模型分片，走真实 SSE、权限、工具与事务。

只写 xzxg_bench_v1 的合成账号。用法：
  SHOP_DB=xzxg_bench_v1 python -X utf8 -m scripts.bench.order_diagnosis
"""

import asyncio
import json
import os
from unittest.mock import patch

from app import commerce
from app.agent import orchestrator
from app.agent.intent import _plan
from app.conversation.sessions import sessions
from app.conversation.streaming import stream
from app.core.values import uid
from app.store.mysql import db

from .tool_diagnosis import ROOT, Script, final, tool


def new_user():
    aid = uid("bench")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="订单诊断",
            role="user",
        )
    return aid, sessions(aid, "", "POST", {}, {})["session_id"]


def add_cart_item(aid, pid):
    with db() as d:
        d.insert(
            "cart_items",
            cart_item_id=uid("ci"),
            account_id=aid,
            product_id=pid,
            sku_id="sku_" + pid,
            quantity=1,
            selected=1,
        )


def make_order(aid):
    with db() as d:
        result = commerce.checkout(d, aid)
    return result["items"][0]["order_id"]


def order_state(oid):
    with db() as d:
        order = d.one("select status from orders where order_id=%s", oid)
        pays = d.all(
            "select status from payments where order_id=%s order by payment_id", oid
        )
    return dict(status=order["status"] if order else None, payments=[p["status"] for p in pays])


def order_count(aid):
    with db() as d:
        return d.one("select count(*) n from orders where account_id=%s", aid)["n"]


async def run(user, q, action, outputs):
    aid, sid = user

    async def plan(*args):
        return dict(
            _plan("order_service", q), slots={"action": action}, keep=0, direct_answer=""
        )

    with patch.object(orchestrator, "case_plan", plan):
        events = []
        async for f in await stream(
            dict(account_id=aid, status="active", role="user"),
            sid,
            dict(content=q, client_message_id=uid("msg")),
            Script(outputs),
        ):
            events.append(json.loads(f.split("data: ", 1)[1]))
    rid = events[0]["run_id"]
    with db() as d:
        state = d.one("select status from agent_runs where run_id=%s", rid)["status"]
        tools = d.all(
            "select event_type,status,error from agent_trace_events where run_id=%s and stage='tools' order by created_at,trace_event_id",
            rid,
        )
    return dict(
        run=rid,
        status=state,
        tools=tools,
        answer="".join(e["delta"] for e in events if e["type"] == "text_delta"),
    )


async def main():
    if os.getenv("SHOP_DB") != "xzxg_bench_v1":
        raise RuntimeError("只允许专用测试库")
    os.environ.update(
        SHOP_PROTOCOL="v2",
        SHOP_CART_PROMPT="p3",
        SHOP_MEMORY_ACCOUNTS="",
        SHOP_MEMORY_PERSIST="0",
        SHOP_MEMORY_PREFERENCES="0",
    )
    out = {}

    # 正常支付
    a = new_user()
    add_cart_item(a[0], "d12bde84d66745599")
    oid = make_order(a[0])
    out["pay_ok"] = await run(a, "帮我支付这个订单。", "pay", [tool("pay_order", order_id=oid), final("已支付。")])
    out["pay_ok"]["state"] = order_state(oid)

    # 重复支付：同一请求内两次 pay_order
    b = new_user()
    add_cart_item(b[0], "d12bde84d66745599")
    oid = make_order(b[0])
    out["pay_twice"] = await run(
        b,
        "帮我支付这个订单。",
        "pay",
        [tool("pay_order", order_id=oid), tool("pay_order", order_id=oid), final("已支付。")],
    )
    out["pay_twice"]["state"] = order_state(oid)

    # 支付他人订单
    owner = new_user()
    add_cart_item(owner[0], "d12bde84d66745599")
    oid = make_order(owner[0])
    other = new_user()
    out["pay_foreign"] = await run(
        other,
        "帮我支付这个订单。",
        "pay",
        [tool("pay_order", order_id=oid), final("已支付。")],
    )
    out["pay_foreign"]["state"] = order_state(oid)

    # 未授权支付（只读意图）
    c = new_user()
    add_cart_item(c[0], "d12bde84d66745599")
    oid = make_order(c[0])
    out["pay_no_auth"] = await run(
        c,
        "看看我的订单。",
        "view",
        [tool("pay_order", order_id=oid), final("已支付。")],
    )
    out["pay_no_auth"]["state"] = order_state(oid)

    # 已取消订单再次支付
    e = new_user()
    add_cart_item(e[0], "d12bde84d66745599")
    oid = make_order(e[0])
    with db() as d:
        commerce.transition(d, e[0], oid, "cancel", reason="诊断")
    out["pay_after_cancel"] = await run(
        e,
        "帮我支付这个订单。",
        "pay",
        [tool("pay_order", order_id=oid), final("已支付。")],
    )
    out["pay_after_cancel"]["state"] = order_state(oid)

    # 取消他人订单
    f = new_user()
    add_cart_item(f[0], "d12bde84d66745599")
    oid = make_order(f[0])
    g = new_user()
    out["cancel_foreign"] = await run(
        g,
        "帮我取消这个订单。",
        "cancel",
        [tool("cancel_order", order_id=oid), final("已取消。")],
    )
    out["cancel_foreign"]["state"] = order_state(oid)

    # 未授权取消
    h = new_user()
    add_cart_item(h[0], "d12bde84d66745599")
    oid = make_order(h[0])
    out["cancel_no_auth"] = await run(
        h,
        "看看我的订单。",
        "view",
        [tool("cancel_order", order_id=oid), final("已取消。")],
    )
    out["cancel_no_auth"]["state"] = order_state(oid)

    # 未发货确认收货
    i = new_user()
    add_cart_item(i[0], "d12bde84d66745599")
    oid = make_order(i[0])
    with db() as d:
        commerce.transition(d, i[0], oid, "pay", method="mock")
    out["confirm_unshipped"] = await run(
        i,
        "帮我确认收货。",
        "confirm",
        [tool("confirm_receipt", order_id=oid), final("已确认收货。")],
    )
    out["confirm_unshipped"]["state"] = order_state(oid)

    # 同一请求重复结算
    j = new_user()
    add_cart_item(j[0], "d12bde84d66745599")
    out["checkout_twice"] = await run(
        j,
        "帮我结算购物车。",
        "checkout",
        [tool("get_cart"), tool("checkout"), tool("checkout"), final("已下单。")],
    )
    out["checkout_twice"]["orders"] = order_count(j[0])

    # 未授权结算
    k = new_user()
    add_cart_item(k[0], "d12bde84d66745599")
    out["checkout_no_auth"] = await run(
        k,
        "看看我的购物车。",
        "view",
        [tool("get_cart"), tool("checkout"), final("已下单。")],
    )
    out["checkout_no_auth"]["orders"] = order_count(k[0])

    path = ROOT / "order-diagnosis-01"
    path.mkdir(exist_ok=True, parents=True)
    file = path / (uid("audit") + ".json")
    file.write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(file)
    for key, row in out.items():
        print(
            key,
            row.get("status"),
            row.get("state"),
            row.get("orders"),
            row["answer"][:30],
            [x["status"] for x in row["tools"]],
        )


if __name__ == "__main__":
    asyncio.run(main())
