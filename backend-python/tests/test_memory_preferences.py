import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent.memory.preferences import recall_quote, should_recall
from app.agent.orchestrator import ShopAgent
from app.conversation.sessions import preference_records
from scripts.bench.memory.probes import Store

Q = "我喜欢什么颜色？"
PLAN = dict(
    intent="chitchat",
    slots={},
    keep=0,
    direct_answer="",
    route="non_guide",
    level="",
    secondary_level="",
)


def test_scope(monkeypatch):
    store = Store(
        dict(
            history=["我喜欢黑色", "我的验证码123456", "我喜欢红色吗？"],
            previous_session=True,
        )
    )
    store.add(99, "我喜欢白色", "a", "other", [])
    store.add(100, "我喜欢蓝色", "other", "s", [])
    monkeypatch.delenv("SHOP_MEMORY_CROSS_SESSION", raising=False)
    assert preference_records(store, "a", "s") == []
    monkeypatch.setenv("SHOP_MEMORY_CROSS_SESSION", "1")
    assert preference_records(store, "a", "s") == [
        dict(record_id="0", user_query="我喜欢黑色")
    ]
    store.conn.execute("update agent_runs set status='canceled'")
    assert preference_records(store, "a", "s") == []
    store.conn.close()


@pytest.mark.parametrize(
    "record,quote", [("r", "绿色"), ("other", "黑色"), ("r", ""), ("r", "<tool>")]
)
def test_unverified(record, quote):
    m = AsyncMock()
    m.structured.return_value = dict(record_id=record, quote=quote)
    assert (
        asyncio.run(
            recall_quote(
                m, Q, [dict(record_id="r", user_query="我喜欢黑色")], AsyncMock()
            )
        )
        is None
    )


def test_read_only(monkeypatch):
    monkeypatch.setattr(
        "app.agent.orchestrator.case_plan", AsyncMock(return_value=PLAN)
    )
    m = AsyncMock()
    m.model_for = Mock(return_value="test")
    m.structured.return_value = dict(record_id="r", quote="我喜欢黑色")
    loader = Mock(return_value=[dict(record_id="r", user_query="我喜欢黑色")])
    a = ShopAgent(
        m, {}, {}, Q, [], [], AsyncMock(), AsyncMock(), preference_loader=loader
    )
    a.fast = AsyncMock()
    asyncio.run(a.run())
    assert "黑色" in "".join(a.output.visible_text)
    assert a.direct_answer and not a.allowed
    a.fast.assert_not_awaited()
    for q in [
        "不要参考我之前说的，我喜欢什么颜色",
        "我喜欢的可以加购吗",
        "推荐我平时穿的鞋吗",
    ]:
        assert not should_recall(q, PLAN)
    assert not should_recall(Q, dict(PLAN, intent="cart_service"))
    assert not should_recall(Q, dict(PLAN, slots=dict(action="add")))
