"""固定首次路由结果做配对消融，只有回查命中才替换原证据。"""

import asyncio
import json
import os
from unittest.mock import AsyncMock

from app.agent.memory.preferences import recall_quote, should_recall
from app.conversation.sessions import preference_records
from app.core.values import js
from scripts.bench.memory.model_probe import HERE, LOG, OUT, Meter, Store

PATH = OUT / "quotes.jsonl"


def read(path):
    return {
        row["id"]: row for row in map(json.loads, path.read_text("utf8").splitlines())
    }


async def main():
    assert os.environ.get("SHOP_MEMORY_CROSS_SESSION") == "1"
    base = read(LOG)
    saved = read(PATH) if PATH.exists() else {}
    sem = asyncio.Semaphore(3)

    async def one(c):
        k = c["id"]
        if k in saved or c["kind"] not in {"distance", "cross_session", "conflict"}:
            return
        m = Meter()
        assert m.enabled and m.provider == "dmxapi" and m.name == "qwen3.8-flash"
        db = Store(c)
        try:
            records = preference_records(db, "a", "s")
        finally:
            db.conn.close()
        assert all(r["user_query"] in c["history"] for r in records)
        quote = None
        if should_recall(c["query"], base[k]["plan"]):
            async with sem:
                quote = await recall_quote(m, c["query"], records, AsyncMock())
        result = dict(id=k, quote=quote, usage=m.usage, candidates=len(records))
        with PATH.open("a", encoding="utf8") as f:
            print(js(result), file=f)
        print(k, quote, flush=True)

    await asyncio.gather(*(one(c) for c in read(HERE / "cases.jsonl").values()))


if __name__ == "__main__":
    asyncio.run(main())
