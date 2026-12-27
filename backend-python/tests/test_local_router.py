"""离线验证分组、近邻打分和回退。无需加载本机权重或请求云端。"""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.agent import local_router as router
from app.agent.intent import classify
from scripts.bench.router_data import corpus, partition


def test_split():
    rows = partition(corpus())
    for key in ("query", "family", "group"):
        assert len({(r[key], r["split"]) for r in rows}) == len({r[key] for r in rows})
    assert len({r["label"] for r in rows if r["split"] == "train"}) == 17


UNIT = [1.0] + [0.0] * 1023
DATA = dict(
    labels=["cart_service", "open_explore"],
    samples=[UNIT] * 5,
    targets=[0] * 5,
    temperature=1,
    threshold=0.7,
    margin=0.5,
)
PROMPTS = {
    "intent_tool_policy": json.dumps({"cart_service": {}, "open_explore": {}}),
    "route": "route",
    "guide_intent": "guide",
}


def test_prediction():
    intent, p, g = router.predict(DATA, UNIT)
    assert intent == "cart_service" and p > 0.99 and g > 0.99
    assert (
        router.decision(dict(DATA, targets=[0, 0, 0, 1, 1]), "购物车", UNIT)["reason"]
        == "low_confidence"
    )
    assert router.decision(DATA, "购物车怎么删除", UNIT)["reason"] == "ambiguous_cart"
    with pytest.raises(ValueError):
        router.predict(DATA, [float("nan")] * 1024)


@pytest.mark.parametrize(
    "q,context,should_embed,local",
    [
        ("购物车的食盐去掉吧", False, True, True),
        ("刚才那个加购", False, False, False),
        ("购物车结算", False, False, False),
        ("把购物车清空吗？", False, True, False),
        ("查购物车", True, False, False),
        ("先不买了，取消勾选", False, True, False),
    ],
)
def test_route(monkeypatch, q, context, should_embed, local):
    monkeypatch.setenv("SHOP_ROUTING", "hybrid")
    monkeypatch.setattr(router, "load_router", lambda: DATA)
    queries = []

    def embed(text):
        queries.append(text)
        return UNIT

    monkeypatch.setattr(router.vectors, "embed", embed)
    model = AsyncMock()
    model.structured.side_effect = [{"route": "guide"}, {"intent": "open_explore"}]
    result = asyncio.run(classify(model, PROMPTS, q, has_context=context))
    assert bool(queries) == should_embed
    assert (result["intent"] == "cart_service") == local
    assert model.structured.await_count == (0 if local else 2)


def test_missing_model(monkeypatch):
    def missing():
        raise FileNotFoundError()

    monkeypatch.setattr(router, "load_router", missing)
    assert asyncio.run(router.local_intent("查看购物车", {"cart_service": {}})) is None
