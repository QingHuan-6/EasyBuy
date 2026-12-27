"""在模型调用边界记录真实消息、耗时与失败状态，避免记录 HTTP 请求头。"""

import asyncio
from contextlib import asynccontextmanager
from time import monotonic

from app.core.telemetry import current_trace, elapsed, record
from app.core.values import sha

STAGES = {
    "planner_cases": "planner.cases",
    "planner_single": "planner.single",
    "planner_route": "planner.route",
    "planner_guide_intent": "planner.guide_intent",
    "planner_non_guide_intent": "planner.non_guide_intent",
    "memory_summary": "memory.summary",
    "memory_retrieval": "memory.retrieval",
    "product_filter": "tools.search_products.filter",
    "need_summary": "thinking.need_summary",
    "followups": "followups",
}


def prompt_fields(messages, temperature):
    """哈希使用脱敏前的模型输入，分隔符与 Go promptHash 一致。"""
    return dict(
        messages=messages,
        temperature=temperature,
        prompt_chars=sum(len(m["content"]) for m in messages),
        prompt_hash="sha256:"
        + sha("".join(m["role"] + "\n" + m["content"] + "\n---\n" for m in messages)),
    )


@asynccontextmanager
async def llm_call(stage, model, messages, temperature=0.1, **extra):
    if current_trace.get() is None:
        yield extra
        return
    start = monotonic()
    status, error = "ok", ""
    try:
        yield extra
    except (Exception, asyncio.CancelledError) as exc:
        status = "failed"
        error = type(exc).__name__
        raise
    finally:
        await record(
            stage,
            "llm_call",
            dict(**prompt_fields(messages, temperature), **extra),
            elapsed(start),
            model=model,
            status=status,
            error=error,
        )
