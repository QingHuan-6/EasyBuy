"""用真实 SSE 序列化回放执行过程，不连接模型或交易库。"""

import asyncio
import json

from app.agent.progress import ExecutionProgress
from app.conversation.streaming import sse


def replay(scenario):
    frames = []

    async def send(kind, **kwargs):
        frames.append(json.loads(sse(kind, "test", **kwargs).split("data: ")[1]))

    asyncio.run(scenario(ExecutionProgress(send)))
    assert all(f["type"] == "thinking_delta" and f["snapshot"] for f in frames)
    assert all(f["step"]["id"] == "retrieve" for f in frames)
    return [f["step"] for f in frames]


def test_authorization_failure_survives_next_turn():
    async def scenario(progress):
        await progress.turn(1)
        await progress.start("add_cart_item")
        await progress.finish(
            "add_cart_item", dict(ok=False, message="缺少当前操作授权"), 0
        )
        await progress.turn(2)
        await progress.close()

    steps = replay(scenario)
    assert [s["status"] for s in steps] == [
        "running",
        "running",
        "failed",
        "running",
        "failed",
    ]
    assert "未执行" in steps[2]["summary"]
    assert "第 2 轮" in steps[-1]["summary"]
    assert "add_cart_item" not in str(steps)


def test_rolling_search_results():
    async def scenario(progress):
        for i in range(1, 6):
            await progress.turn(i)
            await progress.start("search_products")
            await progress.finish(
                "search_products", dict(ok=True, result=dict(items=[{}, {}])), 37
            )
        await progress.turn(6)
        await progress.close()

    steps = replay(scenario)
    assert max(len(s["summary"].splitlines()) for s in steps) == 4
    assert "返回 2 条候选（37 ms）" in steps[-1]["summary"]
    assert steps[-1]["status"] == "done"


def test_parallel_and_private_errors():
    async def scenario(progress):
        await progress.start("get_cart")
        await progress.start("unknown")
        await progress.finish("unknown", dict(ok=False, message="private-error"), 2)
        await progress.finish("get_cart", dict(ok=True), 4)

    steps = replay(scenario)
    assert steps[2]["status"] == "running"
    assert steps[3]["status"] == "failed"
    assert "private-error" not in str(steps)
