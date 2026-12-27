"""交易回归用例。只验证业务授权与指代，不依赖模型或数据库。"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.agent.memory import recall_memory, resolve_ids
from app.agent.policy import ToolPolicy, authorized

HISTORY = [
    dict(
        record_id="r",
        product_ids=["p_1", "p_2", "p_3"],
        user_query="推荐手链",
        final_answer="",
    )
]
QUERY = "把第二条加入购物车，第一条先不买。"
CANCEL = "购物车的电动车坐垫先不买了，取消勾选就行，不要删除。"


@pytest.mark.parametrize(
    "q,expected",
    [
        (QUERY, ["p_2"]),
        ("第一款不买，加入购物车第二款", ["p_2"]),
        ("第一款和第二款加购，第三款暂时不买", ["p_1", "p_2"]),
        ("第一款和第二款加购", ["p_1", "p_2"]),
        ("第二款加购，第二款先不买", []),
        ("第一条先不买第二条加入购物车", []),
        ("第一款先不买，加购第四款", []),
        ("第二款加入购物车，第一款和第三款不买", ["p_2"]),
        ("第二条加入购物车，先不结算", ["p_2"]),
        ("第二款不买，帮我加购", []),
    ],
)
def test_add_scope(q, expected):
    assert resolve_ids(q, HISTORY) == expected


def test_memory_cannot_restore_excluded_products():
    model = AsyncMock()
    model.structured.return_value = dict(referenced_product_ids=["p_1", "p_2"])
    _, allowed = asyncio.run(
        recall_memory(
            QUERY, HISTORY, [], model, {"memory_retrieval": "test"}, AsyncMock()
        )
    )
    assert allowed == ["p_2"]
    policy = ToolPolicy(QUERY)
    with pytest.raises(ValueError):
        policy.check("add_cart_item", {"product_id": "p_1"}, allowed)
    policy.check("add_cart_item", {"product_id": "p_2"}, allowed)


def test_deselect_only():
    assert not authorized("cancel_order", "取消勾选第二款")
    assert not authorized("delete_cart_item", "去掉勾选")
    assert authorized("update_cart_item", CANCEL)
    assert not authorized("delete_cart_item", CANCEL)
    args = {"cart_item_id": "ci_1", "selected": False}
    policy = ToolPolicy(CANCEL)
    policy.check("update_cart_item", args, [])
    with pytest.raises(ValueError, match="重复"):
        policy.check("update_cart_item", args, [])


@pytest.mark.parametrize(
    "extra", [{"selected": True}, {"quantity": 2}, {"selected": False, "quantity": 2}]
)
def test_deselect_does_not_allow_other_changes(extra):
    with pytest.raises(ValueError):
        ToolPolicy("取消勾选第二款").check(
            "update_cart_item", {"cart_item_id": "ci_1", **extra}, []
        )


@pytest.mark.parametrize(
    "q",
    [
        "不要取消勾选",
        "别取消勾选",
        "能否取消勾选",
        "先不买了，取消勾选吗？",
        "先不要，取消勾选",
        "不要改数量，也不要取消勾选",
        "不要把购物车里面的第一件商品取消勾选",
    ],
)
def test_no_deselect_authority(q):
    assert not authorized("update_cart_item", q)


@pytest.mark.parametrize(
    "q",
    [
        "食盐先别删，数量改成2件。",
        "不要删食盐，把它改成3件。",
        "购物车里被子暂时用不上，取消勾选即可。",
    ],
)
def test_negated_delete_does_not_block_update(q):
    assert authorized("update_cart_item", q)
    assert not authorized("delete_cart_item", q)


def test_deselect_after_want_negation():
    from app.agent import cart_guard

    q = "晾衣机暂时不要了，取消勾选即可。"
    items = [
        dict(cartItemId="a", name="天然食盐"),
        dict(cartItemId="b", name="智能晾衣机"),
    ]
    assert authorized("update_cart_item", q)
    cart_guard.check(
        q, "deselect", "update_cart_item", dict(cart_item_id="b", selected=False), items
    )
    with pytest.raises(ValueError):
        cart_guard.check(q, "remove", "delete_cart_item", dict(cart_item_id="b"), items)


@pytest.mark.parametrize(
    "q",
    ["把晾衣机删掉，不要了。", "把购物车里的晾衣架从车里删掉。"],
)
def test_delete_authority(q):
    assert authorized("delete_cart_item", q)


def test_vague_action_asks_clarification():
    # 含糊动词且没有明确写关键词：不猜动作，转为澄清提问
    with pytest.raises(ValueError, match="请问您具体想怎么操作"):
        ToolPolicy("把车里的东西都处理一下").check("checkout", {}, [])
    # 明确只读/否定仍按授权拒绝，不追问
    with pytest.raises(ValueError, match="缺少当前操作授权"):
        ToolPolicy("只看一下购物车，不要删除。").check(
            "delete_cart_item", {"cart_item_id": "a"}, []
        )
    # 正常明确请求不受影响
    ToolPolicy("帮我结算购物车。").check("checkout", {}, [])
