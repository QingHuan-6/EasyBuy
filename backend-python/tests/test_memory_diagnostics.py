import asyncio
from unittest.mock import AsyncMock

import pytest

from app.agent.memory import recall_memory
from app.agent.memory.references import ordinal_target
from scripts.bench.memory.probes import cases, probe


@pytest.mark.parametrize(
    "q", ["第12款", "第十款", "第十一款", "第二十款", "第0款", "第1款和第13款"]
)
def test_invalid_ordinal(q):
    m = AsyncMock()
    m.structured.return_value = {
        "has_relevant_memory": True,
        "referenced_product_ids": ["p_a"],
    }
    history = [
        dict(
            record_id="r",
            product_ids=["p_a", "p_b"],
            user_query="推荐",
            final_answer="",
        )
    ]
    _, allowed = asyncio.run(
        recall_memory(
            q + "加入购物车", history, [], m, {"memory_retrieval": "test"}, AsyncMock()
        )
    )
    assert not allowed


def test_probes(monkeypatch):
    monkeypatch.setenv("SHOP_ROUTING", "cases")
    data = list(cases())
    assert len(data) == 30
    for c in data:
        result = probe(c)
        if c["kind"] == "reference":
            assert result["passed"]
        elif c["kind"] == "distance":
            assert result["visible"] == (len(c["history"]) <= 5)
        elif c["kind"] == "cross_session":
            assert not result["visible"]
        else:
            assert result["visible"]


def test_only_consistent_single_list():
    h = [
        dict(
            record_id="r",
            product_ids=["p_a", "p_b"],
            user_query="推荐",
            final_answer="",
        )
    ]
    plan = dict(intent="cart_service", slots=dict(action="add", index=2))
    q = "第二款加入购物车"
    assert ordinal_target(q, h, plan) == "p_b"
    assert not ordinal_target(q, h + h, plan)
    for other in [
        "第一款加购",
        "第二款加入购物车吗",
        "不要加购第二款",
        "第一款和第二款加购",
        "第二款或者第一款加入购物车",
        "加购第12款",
        "换个话题，加购第二款",
    ]:
        assert not ordinal_target(other, h, plan)
    for action in ["view", "none", "checkout"]:
        assert not ordinal_target(q, h, dict(plan, slots=dict(action=action, index=2)))


def test_memory_trace():
    m = AsyncMock()
    t = AsyncMock()
    h = [
        dict(
            record_id="r",
            product_ids=["p_a", "p_b"],
            user_query="推荐",
            final_answer="",
        )
    ]
    q = "第二款加入购物车"
    plan = dict(intent="cart_service", slots=dict(action="add", index=2))
    _, allowed = asyncio.run(recall_memory(q, h, [], m, {}, t, plan=plan))
    assert allowed == ["p_b"]
    m.structured.assert_not_awaited()
    assert t.await_args_list[0].args[2]["mode"] == "ordinal"
    assert t.await_args_list[-1].args[2]["referenced_product_ids"] == allowed
