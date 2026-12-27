"""只重试隔离评测中 Trace 确认的网络故障，业务结果无论成败都不再重试。"""

import asyncio
import json
import shutil

from .baseline import REPORT, db, setup
from .build import read
from .probe import traces
from .run import Meter, run
from .shopping import tasks


def network(row):
    t = row["turns"][-1]
    if not t["error"]:
        return False
    with db() as d:
        error = d.one(
            "select error from agent_trace_events where run_id=%s and stage='run' and status='failed'",
            t["run_id"],
        )
    return bool(
        error
        and error["error"]
        in {
            "ReadError",
            "ConnectError",
            "ConnectTimeout",
            "ReadTimeout",
            "RemoteProtocolError",
        }
    )


async def main():
    setup()
    if not Meter().enabled:
        raise RuntimeError("Missing model")
    cases = list(tasks())
    assert json.loads((REPORT / "tasks.json").read_bytes()) == cases
    path = REPORT / "final.jsonl"
    rows = list(read(path))
    assert len(rows) == len({r["id"] for r in rows}) == len(cases)
    assert {u["model"] for r in rows for t in r["turns"] for u in t["usage"]} == {
        Meter().name
    }
    backup = REPORT / "before-network-retry"
    if not backup.exists():
        backup.mkdir()
        for name in ["final.jsonl", "events.jsonl", "summary.json", "comparison.json"]:
            if (REPORT / name).exists():
                shutil.copy2(REPORT / name, backup / name)
    log = REPORT / "network-attempts.jsonl"
    history = list(read(log)) if log.exists() else []
    # 多条网络故障同时恢复时，保持与首轮相同的任务并发上限。
    slots = asyncio.Semaphore(4)

    async def retry(index, r):
        previous = [v for v in history if v["id"] == r["id"]]
        if previous:
            r = previous[-1]
        for n in range(len(previous), 3):
            if not network(r):
                break
            print("retry", r["id"], n + 1, flush=True)
            if n:
                await asyncio.sleep(2**n)
            async with slots:
                r = await run(next(c for c in cases if c["id"] == r["id"]))
            with log.open("a", encoding="utf8") as f:
                print(json.dumps(r, ensure_ascii=False), file=f)
            print(r["id"], r["passed"], [t["error"] for t in r["turns"]], flush=True)
        rows[index] = r

    queue = [retry(i, r) for i, r in enumerate(rows) if network(r)]
    if queue:
        await asyncio.gather(*queue)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
            encoding="utf8",
        )
        tmp.replace(path)
    traces()
    print("passed", sum(r["passed"] for r in rows), len(rows))


if __name__ == "__main__":
    asyncio.run(main())
