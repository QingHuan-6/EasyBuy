"""交易保护回归。MySQL 用例仅使用显式启用的隔离商城。"""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from app.agent import cart_guard
from app.agent.policy import authorized
from app.agent.tools.registry import execute
from app.conversation.sessions import start
from app.core.errors import ShopError
from app.store import receipts
from app.store.mysql import DB, db

ITEMS = [dict(cartItemId="a", name="天然食盐"), dict(cartItemId="b", name="智能晾衣机")]


@pytest.mark.parametrize(
    "q",
    [
        "先不要，取消勾选",
        "不要把我购物车里刚刚看中的食盐删掉。",
        "别将购物车中第二个商品删除",
    ],
)
def test_negation(q):
    assert not authorized("update_cart_item" if "勾选" in q else "delete_cart_item", q)


@pytest.mark.parametrize(
    "query,action,args",
    [
        ("食盐改成2件", "update", {"quantity": 8}),
        ("只勾选食盐", "select", {"selected": True, "quantity": 2}),
        ("只勾选食盐", "select", {"selected": False}),
        ("取消勾选食盐", "deselect", {"selected": True}),
        ("食盐改成2件", "update", {"selected": True}),
        ("把食盐改成2件或3件", "update", {"quantity": 2}),
        ("把食盐改成2件", "update", {"cart_item_id": "b", "quantity": 2}),
    ],
)
def test_field_scope(query, action, args):
    with pytest.raises(ValueError):
        cart_guard.check(
            query, action, "update_cart_item", {"cart_item_id": "a", **args}, ITEMS
        )


def test_ambiguous_cart_request_requires_clarification():
    # 购物车两件商品、原话没提任何商品线索 → 先澄清，不替用户选
    with pytest.raises(ValueError, match="请说明要操作哪件商品"):
        cart_guard.check(
            "帮我取消勾选", "deselect", "update_cart_item",
            dict(cart_item_id="a", selected=False), ITEMS,
        )
    with pytest.raises(ValueError, match="请说明要操作哪件商品"):
        cart_guard.check(
            "把购物车里的东西删掉", "remove", "delete_cart_item",
            dict(cart_item_id="a"), ITEMS,
        )
    # 只有一件商品时不存在歧义
    cart_guard.check(
        "帮我取消勾选", "deselect", "update_cart_item",
        dict(cart_item_id="a", selected=False), ITEMS[:1],
    )
    # 有商品线索（即使措辞超出边界词表）仍信任模型快照选择
    cart_guard.check(
        "把晾衣架移出购物车", "remove", "delete_cart_item",
        dict(cart_item_id="b"), ITEMS,
    )


def test_target_scope():
    def check(q, items):
        cart_guard.check(q, "remove", "delete_cart_item", dict(cart_item_id="a"), items)

    check("请删除购物车里的食盐", ITEMS)
    check("移除第一件", ITEMS)
    # 原话措辞超出词表时信任模型从本轮快照里选的条目（大厂做法：后端只校验结构化约束）。
    check("删除食盐罐", ITEMS)
    check("把购物车里的晾衣架从车里删掉", ITEMS)
    for q, items in [
        ("移除第二件", ITEMS),
        ("删除食盐", []),
        ("删除食盐", ITEMS + [dict(cartItemId="x", name="另一款食盐")]),
        ("删除晾衣机", ITEMS),
    ]:
        with pytest.raises(ValueError):
            check(q, items)


def test_fallback_keeps_field_checks():
    # 措辞无法解析时不拦正确条目，但数量、字段校验仍然生效。
    cart_guard.check(
        "食盐先别删，数量改成2件。", "update", "update_cart_item",
        dict(cart_item_id="a", quantity=2), ITEMS,
    )
    with pytest.raises(ValueError):
        cart_guard.check(
            "食盐先别删，数量改成2件。", "update", "update_cart_item",
            dict(cart_item_id="a", quantity=8), ITEMS,
        )
    cart_guard.check(
        "晾衣机暂时不要了，取消勾选即可。", "deselect", "update_cart_item",
        dict(cart_item_id="b", selected=False), ITEMS,
    )
    with pytest.raises(ValueError):
        cart_guard.check(
            "晾衣机暂时不要了，取消勾选即可。", "deselect", "update_cart_item",
            dict(cart_item_id="b", selected=False, quantity=2), ITEMS,
        )


@pytest.fixture
def user():
    if os.getenv("SHOP_TOOL_MYSQL_TEST") != "1":
        pytest.skip("requires isolated MySQL")
    if (
        os.getenv("SHOP_DB") != "xzxg_bench_v1"
        or os.getenv("SHOP_PORT_DB", "13306") != "13306"
    ):
        pytest.fail("仅允许隔离评测库")
    from scripts.bench.tool_diagnosis import create

    return create()


def test_concurrent_add_and_conflict(user):
    from scripts.bench.tool_diagnosis import SALT

    aid, sid, _ = user
    b = dict(content="把食盐加入购物车", client_message_id="fixed", attachments=[])
    r, _ = start(aid, sid, b)
    account = dict(account_id=aid, _run_id=r["run_id"])

    def add(n):
        return execute("add_cart_item", dict(product_id=SALT, quantity=n), account, [])

    with ThreadPoolExecutor(2) as pool:
        a, both = pool.map(add, [1, 1])
    assert a == both
    with pytest.raises(ValueError):
        add(3)
    with db() as d:
        assert (
            d.one(
                "select quantity from cart_items where account_id=%s and product_id=%s",
                aid,
                SALT,
            )["quantity"]
            == 2
        )
        assert (
            d.one(
                "select count(*) n from agent_write_receipts where run_id=%s",
                r["run_id"],
            )["n"]
            == 1
        )
    for diff in [dict(content="改为3件"), dict(attachments=[{"file": "other"}])]:
        with pytest.raises(ShopError) as err:
            start(aid, sid, {**b, **diff})
        assert err.value.status_code == 409


def test_receipt_insert_rollback(user, monkeypatch):
    aid, sid, ids = user
    rid = start(aid, sid, dict(content="删除食盐"))[0]["run_id"]
    old = DB.insert

    def fail(self, table, **kw):
        if table == "agent_write_receipts":
            raise TimeoutError()
        return old(self, table, **kw)

    monkeypatch.setattr(DB, "insert", fail)
    account = dict(account_id=aid, _run_id=rid)
    args = dict(cart_item_id=ids[0])
    with pytest.raises(TimeoutError):
        execute("delete_cart_item", args, account, [])
    assert receipts.recover(account, "delete_cart_item", args) is None
    with db() as d:
        assert d.one("select * from cart_items where cart_item_id=%s", ids[0])


def test_reply_lost_without_confirmation(user):
    from scripts.bench.tool_diagnosis import QUERY, final, run, tool

    with patch.object(receipts, "recover", side_effect=TimeoutError()):
        data = asyncio.run(
            run(
                user,
                QUERY,
                "remove",
                [
                    tool("get_cart"),
                    tool("delete_cart_item", cart_item_id=user[2][0]),
                    final("已删除"),
                ],
                drop=True,
                client="timeout",
            )
        )
    assert "暂不能确认" in data["answer"] and "已删除" not in data["answer"]
    replay = asyncio.run(run(user, QUERY, "remove", [], client="timeout"))
    assert replay["duplicate"] and replay["run"] == data["run"]
    assert "已核实" in replay["answer"] and replay["cart"] == data["cart"]


def test_read_only_fake_success(user):
    from scripts.bench.tool_diagnosis import final, run

    data = asyncio.run(run(user, "看看购物车", "view", [final("食盐已删除。")]))
    assert "未执行" in data["answer"] and len(data["cart"]) == 2


def test_multi_stops_early(user):
    from scripts.bench.tool_diagnosis import final, run, tool

    data = asyncio.run(
        run(
            user,
            "把食盐和晾衣机都删掉。",
            "remove",
            [
                tool("get_cart"),
                tool("delete_cart_item", cart_item_id=user[2][0]),
                final("都删了"),
            ],
        )
    )
    assert (
        "其余商品未删除" in data["answer"]
        and "晾衣机" in data["answer"]
        and len(data["cart"]) == 1
    )
