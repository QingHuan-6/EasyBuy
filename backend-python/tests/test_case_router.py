"""案例路由只提供语义线索。回归覆盖上下文边界、快捷写入、回退和直答。"""

import asyncio
import json
from collections import Counter
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent.case_router import index
from app.agent.case_router import planner as router
from app.agent.intent import case_plan
from app.agent.orchestrator import ShopAgent
from app.agent.prompts.routing import GUIDE, SERVICES
from app.conversation.sessions import history
from app.core.settings import defaults

P = {
    k.removeprefix("agent.prompt."): v["content"]
    for k, v in defaults["prompts"].items()
}
H = [
    dict(
        user_query="看看两款雨具",
        final_answer="伞",
        product_ids=["p_a", "p_b"],
        record_id="r2",
    ),
    dict(
        user_query="给我看看茶具",
        final_answer="茶壶",
        product_ids=["p_old"],
        record_id="r1",
    ),
]


@pytest.fixture
def lookup(monkeypatch):
    monkeypatch.setenv("SHOP_ROUTING", "cases")
    monkeypatch.setenv("SHOP_NEED_SUMMARY", "0")
    fn = Mock(return_value=[(i, 0.7) for i in range(4)])
    monkeypatch.setattr(router, "lookup", fn)
    return fn


def agent(q, history=H):
    a = ShopAgent(AsyncMock(), P, {}, q, [], history, AsyncMock(), AsyncMock())
    a.model.model_for = Mock(return_value="test")
    a.fast = AsyncMock()
    return a


def test_examples():
    labels = Counter(c.intent for c in router.CASES)
    assert set(labels) == set(GUIDE) | SERVICES and min(labels.values()) >= 5
    assert len(set(index.TEXTS)) == len(router.CASES)
    for c in router.CASES:
        router.Slots.model_validate(c.slots)
        assert 0 <= c.keep <= len(c.history) and not c.answer


def test_index(monkeypatch, tmp_path):
    path = tmp_path / "index.json"
    monkeypatch.setattr(index, "INDEX", path)
    v = [1.0] + [0.0] * 1023
    with pytest.raises(ValueError):
        index.save([v])
    index.save([v] * len(index.TEXTS))
    try:
        assert index.nearest(v, index.load())[0] == (0, 1)
        path.write_text('{"version":"old"}')
        index.load.cache_clear()
        with pytest.raises(ValueError):
            index.load()
    finally:
        index.load.cache_clear()


def test_two_queries(monkeypatch):
    def unit(n):
        v = [0.0] * 1024
        v[n] = 1.0
        return v

    monkeypatch.setattr(router, "load", lambda: [unit(i) for i in range(5)])
    post = Mock()
    post.return_value.raise_for_status.return_value.json.return_value = {
        "data": [dict(index=i, embedding=unit(j)) for i, j in enumerate([1, 4])]
    }
    monkeypatch.setattr(router.vectors.client, "post", post)
    hits = router.lookup(["外套", "再看看"], "第二件")
    assert post.call_args.kwargs["json"]["input"] == ["外套。再看看。第二件", "第二件"]
    assert [i for i, _ in hits[:2]] == [1, 4] and len(hits) == 4


@pytest.mark.parametrize("q", ["你能做什么？", "怎么以图搜商品"])
def test_direct(lookup, q):
    a = agent(q)
    asyncio.run(a.run())
    assert a.direct_answer and a.output.visible_text
    lookup.assert_not_called()
    a.model.structured.assert_not_called()
    a.fast.assert_not_called()
    assert router.direct(q + "顺便给我下单") is None


@pytest.mark.parametrize(
    "result",
    [
        {},
        {"intent": "wrong", "slots": {}, "keep": 0},
        {"intent": "cart_service", "slots": {"product_id": "p_bad"}, "keep": 0},
        {"intent": "cart_service", "slots": {"quantity": True}, "keep": 0},
        {"intent": "cart_service", "slots": {}, "keep": 3},
    ],
)
def test_invalid(lookup, result):
    m = AsyncMock()
    m.structured.return_value = result
    assert asyncio.run(case_plan(m, P, "看看", H, [])) is None


def test_missing_index(lookup):
    lookup.side_effect = FileNotFoundError()
    a = agent("把 p_x 加入购物车", [])
    a.model.structured.side_effect = [
        dict(route="non_guide"),
        dict(intent="cart_service"),
    ]
    asyncio.run(a.run())
    assert [c.args[-1] for c in a.model.structured.await_args_list] == [
        "planner_route",
        "planner_non_guide_intent",
    ]
    a.fast.assert_awaited_once_with("add_cart_item", dict(product_id="p_x", quantity=1))


@pytest.mark.parametrize(
    "query,keep,slots,expected",
    [
        ("第二款加入购物车，两件", 1, dict(index=2, quantity=2, action="add"), 2),
        ("第二个加入购物车", 1, dict(index=2, action="add"), 1),
        ("第二款加入购物车", 0, dict(index=2, action="add"), None),
        ("第二款加入购物车", 1, dict(index=1, action="add"), None),
        ("第二款加入购物车", 1, dict(index=2, quantity=2, action="add"), None),
        ("第二款加入购物车三件", 1, dict(index=2, quantity=2, action="add"), None),
        ("第二款加入购物车", 1, dict(index=2, action="none"), None),
        ("第12款加入购物车", 1, dict(index=12, action="add"), None),
    ],
)
def test_scope(lookup, query, keep, slots, expected):
    a = agent(query)
    a.model.structured.side_effect = [
        dict(intent="cart_service", keep=keep, slots=slots),
        {},
    ]
    asyncio.run(a.run())
    lookup.assert_called_once_with(["给我看看茶具", "看看两款雨具"], query)
    prompt, payload, role = a.model.structured.await_args_list[0].args
    assert role == "planner_cases" and json.loads(payload)["query"] == query
    assert len(json.loads(prompt.removeprefix(router.PROMPT))) == 4
    assert len(a.history) == keep and len(H) == 2
    if expected:
        a.fast.assert_awaited_once_with(
            "add_cart_item", dict(product_id="p_b", quantity=expected)
        )
    else:
        a.fast.assert_not_awaited()


def test_task_boundary(lookup):
    db = Mock()
    db.all.return_value = [dict(row, blocks_json="[]") for row in H]
    db.one.return_value = dict(metadata_json='{"keep":0}')
    assert [r["record_id"] for r in history(db, "a", "s")] == ["r2"]
    assert db.one.call_args.args[1:] == ("a", "r2")


def test_image_bypass(lookup):
    assert asyncio.run(case_plan(AsyncMock(), P, "你能做什么", H, ["img"])) is None
    lookup.assert_not_called()


@pytest.mark.parametrize("action", ["view", "none", "track"])
def test_read_only_can_only_reduce_authority(lookup, action):
    a = agent("第二款加入购物车")
    a.model.structured.side_effect = [
        dict(intent="cart_service", keep=1, slots=dict(action=action)),
        {},
    ]
    asyncio.run(a.run())
    a.fast.assert_not_called()
    a.policy.check("get_cart", {}, [])
    with pytest.raises(ValueError, match="本轮仅允许查询"):
        a.policy.check("add_cart_item", {"product_id": "p_b"}, ["p_b"])


def test_route_report_includes_retrieval():
    from scripts.bench.route_report import compare

    rows = [
        dict(
            id="search-01",
            mode=m,
            passed=True,
            turns=[
                dict(run_id=m, error="", usage=[], roles=[], first_product_card_ms=200)
            ],
        )
        for m in ("two", "cases")
    ]
    events = [
        dict(run=m, event_type="llm_call", stage="planner.route", duration_ms=50)
        for m in ("two", "cases")
    ]
    events.append(
        dict(run="cases", stage="planner.cases", event_type="retrieved", duration_ms=12)
    )
    result = compare(rows, events)
    assert result["cases"]["paired_routing_ms"] == 62
    assert result["two"]["paired_routing_ms"] == 50


@pytest.mark.parametrize(
    "value", [[], [""], ["x", 1], [{"a": "b"}], ["a"] * 9, ["a" * 40, "b" * 40]]
)
def test_reject_invalid_constraints(value):
    with pytest.raises(ValueError):
        router.Slots.model_validate({"constraints": value})


def test_normalize_price_cap_and_constraints():
    raw = dict(
        intent="category_shop_brand",
        slots=dict(brand="露华", max_price=100, constraints=[" 通勤 ", "轻便"]),
        keep=0,
    )
    policy = json.loads(P["intent_tool_policy"])
    decision = router.validate_decision(raw, policy, 0)
    assert decision.intent == "category_shop_complex"
    assert decision.slots.constraints == "通勤、轻便"
    assert (
        router.validate_decision(dict(raw, intent="cart_service"), policy, 0).intent
        == "cart_service"
    )
    policy.pop("category_shop_complex")
    with pytest.raises(ValueError):
        router.validate_decision(raw, policy, 0)
    with pytest.raises(ValueError):
        router.validate_decision(raw, {"category_shop_complex": {}}, 0)
