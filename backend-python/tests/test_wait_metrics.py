"""验证等待时间口径与回答后的并发时序，不访问外部服务。"""

import asyncio
from unittest.mock import Mock

import pytest

from app.conversation import streaming as s
from scripts.bench.report import wait_metrics


def test_wait_metrics():
    stats = wait_metrics(
        [
            dict(
                ttft=400,
                first_product_card_ms=300,
                last_content_ms=600,
                message_end_ms=800,
            ),
            dict(ttft=500),
        ]
    )
    assert stats["ttft"]["mean_ms"] == 450
    assert stats["after_content_ms"] == dict(count=1, mean_ms=200, p95_ms=200)
    assert stats["first_product_card_ms"]["mean_ms"] == 300
    assert stats["first_cart_state_ms"]["count"] == 0


@pytest.mark.parametrize(
    "parallel,fail",
    [(True, ""), (False, ""), (True, "followups"), (True, "memory_summary")],
)
def test_stream_tail(monkeypatch, parallel, fail):
    monkeypatch.setenv("SHOP_PARALLEL_TAIL", str(int(parallel)))
    monkeypatch.setitem(s.cfg["memory.summary_enabled"], "config_value", "true")
    run = dict(run_id="run", trace_id="tr", message_id="msg", previous_summary="")
    monkeypatch.setattr(s, "start", lambda *a: (run, []))
    monkeypatch.setattr(
        s, "prompt_map", lambda: dict(session_summary="摘要", followups="追问")
    )
    monkeypatch.setattr(s.risk, "check", lambda *_: None)
    monkeypatch.setattr(s.risk, "check_account", lambda *_: None)
    monkeypatch.setattr(s.runs, "write_trace", Mock())
    finish = Mock()
    monkeypatch.setattr(s.runs, "finish", finish)

    async def respond(agent):
        await agent.output.text("推荐商品")
        agent.followup_input = "{}"

    monkeypatch.setattr(s.ShopAgent, "respond", respond)

    async def verify():
        both = asyncio.Event()
        order = []

        class Model:
            enabled = True

            async def structured(self, prompt, payload, role):
                order.append(role)
                if len(order) == 2:
                    both.set()
                if parallel:
                    await both.wait()
                order.append("end_" + role)
                if role == fail:
                    raise ValueError()
                return ["还有吗"] if role == "followups" else {"summary": "推荐"}

        frames = await s.stream(
            dict(account_id="a"), "sid", dict(content="买什么"), Model()
        )
        events = [x.splitlines()[0] async for x in frames]
        assert events[-1] == "event: message_end" and "event: error" not in events
        assert ("event: followups" in events) == (fail != "followups")
        assert finish.call_args.args[4] == ("" if fail == "memory_summary" else "推荐")
        assert (set(order[:2]) == {"followups", "memory_summary"}) == parallel

    asyncio.run(asyncio.wait_for(verify(), 2))
