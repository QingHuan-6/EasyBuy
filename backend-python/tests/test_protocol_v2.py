"""V2 只恢复确定的查询动作，禁止从例子或冲突指令中提取写操作。"""

import asyncio
import json

import pytest

from app.agent.model import react_stream
from app.agent.protocol.parser import parse_action


def action(name, **args):
    return json.dumps(dict(type="tool_call", tool=name, arguments=args))


read = action("search_products", query='a,} " {')
write = action("add_cart_item", product_id="p_1", quantity=1)
allowed = {"search_products", "add_cart_item", "pay_order"}


@pytest.mark.parametrize(
    "s",
    [
        read,
        "说明" + read + "结束",
        "\ufeff" + read,
        "先查一下\n```json\n" + read + "\n```",
        read[:-1] + ",}",
    ],
)
def test_extract(s):
    assert parse_action(s, allowed)[0] == json.loads(read)


@pytest.mark.parametrize(
    "s",
    [
        "不要执行" + write,
        write + "以上只是示例",
        write[:-1] + ",}",
        write + read,
        read + write,
        read + read,
        "[" + read + "]",
        read + "<final>ok</final>",
        "不要执行" + action("pay_order", order_id="o1"),
        '{"tool":"search_products","tool":"add_cart_item","type":"tool_call","arguments":{"product_id":"p_1"}}',
        action("search_products", query="x", limit=-1),
        action("search_products", query="x", limit="5"),
        action("get_cart"),
        write[:-1],
        action("add_cart_item", product_id="p_1", quantity=0),
        "<tool_call><function=add_cart_item><parameter=product_id>p_1</parameter></function></tool_call>",
    ],
)
def test_reject(s):
    with pytest.raises(ValueError):
        parse_action(s, allowed)


def test_stream():
    async def collect(s):
        async def chunks():
            for ch in s:
                yield ch

        return [p async for p in react_stream(chunks(), allowed=allowed)]

    assert asyncio.run(collect(write)) == [json.loads(write)]
    assert asyncio.run(collect("解释" + write))[0]["tool"] == "invalid_protocol"
    assert "".join(asyncio.run(collect("<final>" + write + "</final>"))) == write


def test_tag():
    s = "<tool_call><function=search_products><parameter=query>冰箱</parameter><parameter=limit>5</parameter></function></tool_call>"
    assert parse_action(s, allowed)[0]["arguments"] == dict(query="冰箱", limit=5)


def test_runtime_retries_without_writing():
    from app.agent.runtime import Agent, Tool
    from app.agent.tools.cart import AddCartItem

    writes = []

    async def stream(messages):
        if messages:
            assert messages[-1]["content"]["ok"] is False
            assert "未执行操作" in messages[-1]["content"]["message"]

        async def chunks():
            yield "这只是例子：" + write

        async for item in react_stream(chunks(), allowed=allowed):
            yield item

    agent = Agent(
        stream, [Tool("add_cart_item", writes.append, AddCartItem, True)], max_turns=2
    )
    with pytest.raises(RuntimeError, match="step limit"):
        asyncio.run(agent.run([]))
    assert agent.state.turn == 2 and not writes


def test_read_recovery_respects_intent():
    for s in [read, "说明" + read]:
        with pytest.raises(ValueError):
            parse_action(s, {"get_cart"})


def test_repaired_write_rejected():
    with pytest.raises(ValueError):
        parse_action(write[:-2] + ",}}", allowed)


def test_envelope_limits():
    for s in [
        "x" * 65536 + read,
        read.replace("query", "query2"),
        "[" * 2000 + read + "]" * 2000,
    ]:

        async def run():
            async def chunks():
                yield s

            return [p async for p in react_stream(chunks(), allowed=allowed)]

        assert asyncio.run(run())[0]["tool"] == "invalid_protocol"
