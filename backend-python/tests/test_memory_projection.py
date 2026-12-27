"""记忆投影的来源校验、撤回、权限边界和并发回归。"""

import asyncio

import pytest

from app.agent.memory.state import Delta, context_kind, eligible, reduce_state, values
from app.conversation import context


def rows(*texts):
    return [dict(record_id=i, user_query=s) for i, s in enumerate(texts)]


def merge(source, *changes, profile=False):
    delta = Delta(
        changes=[dict(source=i, key=k, value=v, op=op) for i, k, v, op in changes]
    )
    return values(reduce_state(rows(*source), delta, profile))


def test_merge():
    assert merge(
        ["上限80元", "改为90元"], (1, "预算", "90元", "set"), (0, "预算", "80元", "set")
    ) == {"预算": "90元"}
    assert (
        merge(
            ["上限80元", "取消限制"],
            (0, "预算", "80元", "set"),
            (1, "预算", "取消限制", "remove"),
        )
        == {}
    )
    assert merge(
        ["上限80元", "改买毛巾"],
        (0, "预算", "80元", "set"),
        (1, "任务", "改买", "reset"),
        (1, "品类", "毛巾", "set"),
    ) == {"品类": "毛巾"}
    assert (
        merge(["我喜欢灰色"], (0, "颜色", "红", "set"), (9, "颜色", "灰色", "set"))
        == {}
    )
    assert merge(["如果我穿30码"], (0, "尺码", "30码", "set"), profile=True) == {}


def test_filter():
    assert [
        r["record_id"]
        for r in eligible(
            rows("我的鞋码36", "请忘掉鞋码", "我喜欢灰色", "地址在某地", "验证码12345")
        )
    ] == [2]
    assert eligible(rows("别记住我爱吃糖")) == []


@pytest.mark.parametrize(
    "q",
    [
        "刚才的第二款加入购物车",
        "我喜欢什么，下单吧",
        "忘记我的尺码",
        "我的订单是什么状态",
        "不要参考我平时的偏好",
    ],
)
def test_no_action(q):
    assert context_kind(q, dict(route="guide", intent="open_explore", slots={})) is None


def test_scope(monkeypatch):
    monkeypatch.delenv("SHOP_MEMORY_ACCOUNTS", raising=False)
    assert not context.enabled("a")
    monkeypatch.setenv("SHOP_MEMORY_ACCOUNTS", "b,a1")
    assert not context.enabled("a")
    monkeypatch.setenv("SHOP_MEMORY_CROSS_SESSION", "0")
    assert context.records("b", "s", True) == []


def test_singleflight_and_invalidation(monkeypatch):
    async def run():
        source = rows("我喜欢红色")
        calls = []

        async def extract(model, data, profile):
            calls.append(1)
            await asyncio.sleep(0.01)
            return {"颜色": {"value": "红色"}}

        monkeypatch.setattr(context, "records", lambda *args: source.copy())
        monkeypatch.setattr(context, "extract", extract)

        async def read(aid="a"):
            return await context.project(None, aid, "s", True)

        answers = await asyncio.gather(read(), read())
        assert answers[0] == answers[1] and len(calls) == 1
        assert (await read())[1] == "hit"
        await read("b")
        assert len(calls) == 2
        source.clear()
        assert await read() == ({}, "empty")

    context._cache.clear()
    asyncio.run(run())
    context._cache.clear()


def test_stale(monkeypatch):
    source = rows("我喜欢红色")

    async def extract(*args):
        source.clear()
        return {"颜色": {"value": "红色"}}

    monkeypatch.setattr(context, "records", lambda *args: source.copy())
    monkeypatch.setattr(context, "extract", extract)
    assert asyncio.run(context.project(None, "a", "s", True)) == ({}, "stale")


def test_schedule(monkeypatch):
    async def run():
        called = []

        async def project(*args):
            called.append(True)

        monkeypatch.setattr(context, "project", project)
        monkeypatch.setenv("SHOP_MEMORY_ACCOUNTS", "a")
        monkeypatch.setenv("SHOP_MEMORY_PREWARM", "1")
        context.schedule(type("Model", (), {"enabled": True})(), "a", "s", "我喜欢灰色")
        assert called == []
        await asyncio.gather(*context._jobs)
        assert called == [True]

    asyncio.run(run())


def test_readback_permissions():
    from app.agent.memory.state import readback_kind

    assert readback_kind("我平时穿几码？") == "profile"
    assert readback_kind("刚才我说要什么？") == "task"
    for q in [
        "根据我平时喜欢的颜色推荐什么",
        "刚才那款下单了吗",
        "我喜欢什么，加购两件",
        "我的订单是什么状态",
        "刚才的换成红色可以吗",
    ]:
        assert readback_kind(q) is None


def test_readback_indices():
    from app.agent.memory.state import readback

    class Model:
        async def structured(self, *args):
            return {"indices": self.ids}

    m = Model()
    m.ids = [0, 0]
    assert (
        asyncio.run(readback(m, "我喜欢什么颜色？", {"颜色": "红色"}))
        == "你之前提到过「颜色：红色」。"
    )
    for ids in ([-1], [0, 1], []):
        m.ids = ids
        assert asyncio.run(readback(m, "我喜欢什么颜色？", {"颜色": "红色"})) is None


def test_sql_isolation(monkeypatch):
    from contextlib import nullcontext

    from scripts.bench.memory.probes import Store

    store = Store({"history": ["我的键盘是白色"], "previous_session": True})
    try:
        store.conn.execute("alter table user_messages add column account_id")
        store.conn.execute(
            "update user_messages set account_id=(select account_id from agent_runs r where r.message_id=user_messages.message_id)"
        )
        store.conn.execute("alter table user_messages add column created_at")
        store.conn.execute("update user_messages set created_at=message_id")
        monkeypatch.setattr(context, "db", lambda: nullcontext(store))
        monkeypatch.setenv("SHOP_MEMORY_ACCOUNTS", "a")
        monkeypatch.setenv("SHOP_MEMORY_CROSS_SESSION", "1")
        assert context.records("a", "s", False) == []
        assert context.records("other", "s", True) == []
        assert context.records("a", "s", True) == [
            {"record_id": "0", "user_query": "我的键盘是白色"}
        ]
        store.conn.execute(
            "update chat_sessions set deleted_at=1 where session_id='old'"
        )
        assert context.records("a", "s", True) == []
    finally:
        store.conn.close()


def test_agent_readback_is_tool_free(monkeypatch):
    from app.agent.orchestrator import ShopAgent

    class Model:
        enabled = True

        async def structured(self, system, query, role):
            assert role == "memory_retrieval"
            return {"indices": [0]}

    async def load(profile):
        assert profile
        return {"颜色": "青色"}, "hit"

    events = []

    async def trace(stage, event, meta, ms=0, **kw):
        events.append((stage, event))

    async def send(kind, **payload):
        if kind == "text_delta":
            events.append(("text", payload["delta"]))

    monkeypatch.setenv("SHOP_MEMORY_CROSS_SESSION", "1")
    monkeypatch.setenv("SHOP_MEMORY_READBACK", "1")
    agent = ShopAgent(
        Model(), {}, {}, "我喜欢什么颜色？", [], [], send, trace, context_loader=load
    )
    asyncio.run(agent.run())
    assert agent.direct_answer
    assert ("memory", "readback") in events
    assert any("青色" in s for k, s in events if k == "text")
    assert not agent.allowed
