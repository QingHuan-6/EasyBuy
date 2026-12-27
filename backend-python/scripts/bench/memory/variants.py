"""使用和会话层相同的过滤、抽取与合并逻辑。"""

import asyncio
import time

from app.agent.memory.state import eligible, extract, values
from app.rag import vectors


def rank(q, facts):
    if not facts:
        return {}
    keys = list(facts)
    rows = vectors.post(
        vectors.GPU + "/v1/embeddings",
        {"input": [q] + [k + " " + facts[k] for k in keys]},
    )["data"]
    vec = [r["embedding"] for r in sorted(rows, key=lambda r: r["index"])]
    assert len(vec) == len(keys) + 1
    scores = [sum(a * b for a, b in zip(vec[0], v, strict=True)) for v in vec[1:]]
    return {
        keys[i]: facts[keys[i]]
        for i in sorted(range(len(keys)), key=scores.__getitem__, reverse=True)[:2]
    }


async def materialize(c, mode, m):
    from .experiment import job

    assert mode in ("dst", "profile", "dense")
    if mode == "dense":
        saved = await job(c, "profile")
        t = time.monotonic()
        result = await asyncio.to_thread(rank, c["query"], saved["context"])
        return result, dict(rank_ms=round(1000 * (time.monotonic() - t)))
    rows = eligible(
        [dict(user_query=text, record_id=i) for i, text in enumerate(c["history"])]
        if not c.get("scope")
        else []
    )
    state = await extract(m, rows, mode == "profile")
    return values(state), dict(sources=[v["source"] for v in state.values()])
