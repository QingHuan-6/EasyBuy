"""实测路由与记忆提取。使用合成历史，不生成最终答案、不调用交易工具。"""

import asyncio
import json
import os
from time import monotonic

from app.agent.case_router.planner import lookup
from app.agent.intent import case_plan
from app.agent.memory import recall_memory
from app.conversation.sessions import history
from app.core.settings import defaults
from app.core.values import js
from scripts.bench.memory.live import OUT
from scripts.bench.memory.probes import HERE, Store
from scripts.bench.run import Meter

LOG = OUT / "model-probes.jsonl"
P = {
    k.removeprefix("agent.prompt."): v["content"]
    for k, v in defaults["prompts"].items()
}


async def run(c):
    store = Store(c)
    try:
        rows = history(store, "a", "s")
    finally:
        store.conn.close()
    trace = []

    async def save(stage, event, meta, **kw):
        trace.append(dict(event=event, meta=meta))

    m = Meter()
    assert m.enabled and m.name == "qwen3.8-flash" and m.provider == "dmxapi"
    q = c["query"]
    start = monotonic()
    plan = await case_plan(m, P, q, rows, [])
    context = rows[: plan["keep"]] if plan else rows
    before = monotonic()
    enriched, allowed = await recall_memory(q, context, [], m, P, save, plan=plan)
    return dict(
        id=c["id"],
        kind=c["kind"],
        visible=len(rows),
        keep=len(context),
        plan=plan,
        evidence=enriched,
        allowed=allowed,
        trace=trace,
        usage=m.usage,
        roles=m.roles,
        retrieval_ms=round((monotonic() - before) * 1000),
        total_ms=round((monotonic() - start) * 1000),
    )


async def main():
    assert os.getenv("SHOP_ROUTING") == "cases"
    lookup([], "选品")
    OUT.mkdir(parents=True, exist_ok=True)
    done = (
        {json.loads(line)["id"] for line in LOG.read_text("utf8").splitlines()}
        if LOG.exists()
        else set()
    )
    sem = asyncio.Semaphore(3)

    async def one(c):
        if c["id"] in done:
            return
        async with sem:
            result = await run(c)
            with LOG.open("a", encoding="utf8") as f:
                print(js(result), file=f)
            print(c["id"], result["keep"], result["roles"], flush=True)

    await asyncio.gather(
        *(
            one(json.loads(line))
            for line in (HERE / "cases.jsonl").read_text("utf8").splitlines()
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
