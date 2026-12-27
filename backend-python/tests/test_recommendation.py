"""回归选品阶段的提示词边界及商品卡指代。"""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent import orchestrator
from app.agent.memory import resolve_ids
from app.agent.model import convert
from app.agent.prompts.recommendation import CARD_RULE
from app.core.settings import defaults


@pytest.mark.parametrize(
    "tool,ok,status,items,expected",
    [
        ("search_products", True, "ok", [{}], True),
        ("search_products", True, "weak", [{}], False),
        ("search_products", True, "ok", [], False),
        ("search_products", False, "ok", [{}], False),
        ("search_knowledge", True, "ok", [{}], False),
    ],
)
def test_observation(tool, ok, status, items, expected):
    messages = [
        dict(
            role="tool",
            content=dict(
                tool=tool, ok=ok, result=dict(relevance_status=status, items=items)
            ),
        )
    ]
    assert CARD_RULE not in convert(messages)[0]["content"]
    assert (CARD_RULE in convert(messages, recommend=True)[0]["content"]) == expected


@pytest.mark.parametrize(
    "cases,intent,expected",
    [
        (True, "category_shop_no_brand", True),
        (False, "category_shop_no_brand", False),
        (True, "category_shop_complex", False),
    ],
)
def test_card_delivery(monkeypatch, cases, intent, expected):
    monkeypatch.setenv("SHOP_NEED_SUMMARY", "0")
    p = {
        k.removeprefix("agent.prompt."): v["content"]
        for k, v in defaults["prompts"].items()
    }
    plan = dict(route="guide", intent=intent, level="P4", secondary_level="P4B")
    monkeypatch.setattr(orchestrator, "classify", AsyncMock(return_value=plan))
    monkeypatch.setattr(
        orchestrator,
        "case_plan",
        AsyncMock(
            return_value=dict(plan, slots={}, keep=0, direct_answer="")
            if cases
            else None
        ),
    )
    products = [{"productId": pid} for pid in ("p_a", "p_b")]
    monkeypatch.setattr(
        orchestrator,
        "execute",
        Mock(return_value=dict(items=products, relevance_status="ok")),
    )
    send = AsyncMock()
    agent = orchestrator.ShopAgent(
        Mock(enabled=True), p, {}, "推荐几款", [], [], send, AsyncMock()
    )

    async def stream(messages, *args):
        if len(messages) == 2:
            assert CARD_RULE not in str(messages)
            yield dict(tool="search_products", arguments={"query": "家纺"})
        else:
            assert (CARD_RULE in messages[-1]["content"]) == expected
            yield "第一款<it"
            yield "em>p_b</item>第二款<item>p_a</item>"

    agent.traced_stream = stream
    asyncio.run(agent.run())
    ids = [
        c.kwargs["part"]["product"]["productId"]
        for c in send.await_args_list
        if c.kwargs.get("part", {}).get("type") == "product_card"
    ]
    assert ids == ["p_b", "p_a"]
    assert resolve_ids("就要排第一的，放购物车。", [dict(product_ids=ids)]) == ["p_b"]
