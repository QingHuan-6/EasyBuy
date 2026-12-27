import asyncio

import pytest
from pydantic import BaseModel

from app.agent.memory import resolve_ids
from app.agent.model import react_stream
from app.agent.policy import authorized
from app.agent.runtime import Agent, Tool


class Input(BaseModel):
    n: int


def test_order_and_hooks():
    async def check():
        running = peak = 0

        async def invoke(args):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            return args["n"]

        async def stream(messages):
            if not messages:
                for n in range(2):
                    yield dict(tool="read", arguments=dict(n=n))
            elif messages[-1]["role"] == "tool":
                assert [x["content"] for x in messages[-2:]] == [1, 2]
                yield "first"
            else:
                yield messages[-1]["content"]

        agent = Agent(
            stream,
            [Tool("read", invoke, Input), Tool("write", invoke, Input, True)],
            before=lambda name, a: a["n"] >= 0,
            after=lambda name, x: x + 1,
        )
        events = []
        unsubscribe = agent.subscribe(events.append)
        agent.follow_up("next")
        assert await agent.run([]) == "next"
        assert peak == 2 and events[-1]["type"] == "agent_end"
        unsubscribe()
        peak = 0
        await agent.batch([dict(tool="write", arguments=dict(n=1))] * 2)
        assert peak == 1
        for args in ({}, {"n": -1}):
            assert not (await agent.execute(dict(tool="read", arguments=args)))[
                "content"
            ]["ok"]

    asyncio.run(check())


def test_steer_and_cancel():
    async def check():
        invoked = []

        async def stream(messages):
            if not messages:
                a.steer("暂停")
                yield dict(tool="write", arguments=dict(n=1))
            else:
                assert messages[-1]["content"] == "暂停"
                waiting.set()
                await asyncio.Event().wait()

        waiting = asyncio.Event()
        a = Agent(stream, [Tool("write", invoked.append, Input, True)])
        task = asyncio.create_task(a.run([]))
        await asyncio.wait_for(waiting.wait(), 1)
        a.abort()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not a.state.running and not invoked

    asyncio.run(check())


def test_stream_boundaries():
    async def collect(s):
        async def parts():
            for x in s:
                yield x

        return [x async for x in react_stream(parts())]

    assert (
        "".join(asyncio.run(collect("<final>试试<item>p_1</item></final>")))
        == "试试<item>p_1</item>"
    )
    assert (
        asyncio.run(collect('{"type":"tool_call","tool":"get_cart"}'))[0]["tool"]
        == "get_cart"
    )
    assert asyncio.run(collect("broken"))[0]["tool"] == "invalid_protocol"


def test_context():
    history = [dict(product_ids=["p_1", "p_2"], user_query="推荐耳机", final_answer="")]
    assert resolve_ids("把第二款加入购物车", history) == ["p_2"]
    assert resolve_ids("第三款", history) == []
    assert not authorized("checkout", "先不要下单")
    assert not authorized("pay_order", "怎么付款")
    assert not authorized("checkout", "下单了吗？")
    assert not authorized("add_cart_item", "加入购物车需要登录吗")
    assert authorized("checkout", "帮我结算")


def test_go_route_inventory():
    import re

    from app.main import app

    routes = [
        (method.upper(), path.removeprefix("/api/v1/").removesuffix("{rest}"))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    ]
    from app.core.settings import ROOT

    source = (ROOT / "backend/src/httpapi/server.go").read_text("utf8")
    expected = re.findall(r'mux[.]Handle(?:Func)?\("([A-Z]+) /api/v1/([^"]+)"', source)
    assert expected and sorted(expected) == sorted(map(tuple, routes))
