"""单次意图识别的业务边界和回退路径。"""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.agent.intent import classify
from app.agent.prompts.routing import GUIDE, SERVICES
from app.core.settings import defaults

PROMPTS = {
    k.removeprefix("agent.prompt."): v["content"]
    for k, v in defaults["prompts"].items()
}


@pytest.mark.parametrize("intent", sorted(set(GUIDE) | SERVICES))
def test_single_pass(monkeypatch, intent):
    monkeypatch.setenv("SHOP_ROUTING", "single")
    model = AsyncMock()
    model.structured.return_value = {"intent": intent}
    plan = asyncio.run(classify(model, PROMPTS, "测试"))
    assert plan["intent"] == intent and intent in json.loads(
        PROMPTS["intent_tool_policy"]
    )
    assert plan["route"] == ("guide" if intent in GUIDE else "non_guide")
    if intent == "category_shop_complex":
        assert (plan["level"], plan["secondary_level"]) == ("P4", "P4C")
    assert model.structured.await_count == 1
    assert model.structured.await_args.args[-1] == "planner_single"


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        {},
        ValueError("格式错误"),
        {"intent": "fallback"},
        {"intent": "non_guide"},
        {"intent": "unknown"},
    ],
)
def test_fallback(monkeypatch, invalid):
    monkeypatch.setenv("SHOP_ROUTING", "single")
    model = AsyncMock()
    model.structured.side_effect = [
        invalid,
        {"route": "guide"},
        {"intent": "open_explore"},
    ]
    plan = asyncio.run(classify(model, PROMPTS, "有啥新鲜的"))
    assert plan["intent"] == "open_explore"
    assert [c.args[-1] for c in model.structured.await_args_list] == [
        "planner_single",
        "planner_route",
        "planner_guide_intent",
    ]


@pytest.mark.parametrize(
    "query", ["结算第一件", "提交订单", "付款", "确认收货", "退款"]
)
def test_sensitive_route(monkeypatch, query):
    monkeypatch.setenv("SHOP_ROUTING", "single")
    model = AsyncMock()
    model.structured.side_effect = [{"route": "non_guide"}, {"intent": "order_service"}]
    asyncio.run(classify(model, PROMPTS, query))
    assert [c.args[-1] for c in model.structured.await_args_list] == [
        "planner_route",
        "planner_non_guide_intent",
    ]
