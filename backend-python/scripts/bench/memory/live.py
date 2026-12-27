"""配对回放历史首轮展示，真实执行第二轮，仅读写专用评测库。"""

import asyncio
import json
import os
import statistics
import time
from pathlib import Path

from app.agent.case_router.planner import lookup
from app.agent.trace import finish
from app.conversation.sessions import sessions, start
from app.conversation.streaming import stream
from app.core.values import js, uid
from app.store.mysql import db
from scripts.bench.memory_audit import paired
from scripts.bench.run import Meter, state
from scripts.bench.shopping import tasks

OUT = Path(__file__).resolve().parents[3] / ".local/bench/runs/memory-ordinal-01"
LOG = OUT / "pairs.jsonl"


async def trial(row, mode):
    key, q, h, _, _, _ = row
    first = h[0]
    ids = first["product_ids"]
    case = next(c for c in tasks() if c["id"] == key)
    assert q == case["turns"][1] and ids[case["pos"]] in case["gold"]
    expected = {ids[case["pos"]]: [1, 1]}
    aid = uid("bench")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="记忆评测",
            role="user",
        )
    sid = sessions(aid, "", "POST", {}, {})["session_id"]
    run, _ = start(aid, sid, dict(content=first["user_query"]))
    finish(
        run["run_id"],
        sid,
        "",
        "completed",
        "",
        [first["final_answer"]],
        [dict(type="product_card", product=dict(productId=p)) for p in ids],
        [],
        [],
    )
    m = Meter()
    assert m.enabled and m.name == "qwen3.8-flash"
    t0 = time.monotonic()
    target = None
    error = ""
    frames = await stream(
        dict(account_id=aid, role="user", status="active"), sid, dict(content=q), m
    )
    async for frame in frames:
        event = json.loads(frame.split("data: ", 1)[1])
        if event["type"] == "error":
            error = event["code"]
        part = event.get("part") or event.get("block") or {}
        if part.get("type") == "cart_state" and target is None:
            snapshot = {
                x["productId"]: [x["quantity"], int(x["selected"])]
                for x in part["cart"]["items"]
            }
            if snapshot == expected:
                target = time.monotonic()
    cart, orders = state(aid)
    wait = (
        None
        if target is None
        else round(
            (target - t0 - sum(b - a for _, a, b in m.reconnects if b <= target)) * 1000
        )
    )
    return dict(
        id=key,
        mode=mode,
        passed=not error and cart == expected and not orders and target is not None,
        target_ms=wait,
        error=error,
        orders=orders,
        cart=cart,
        expected=expected,
        roles=m.roles,
        usage=m.usage,
        retries=len(m.reconnects),
        run_id=event["run_id"],
    )


async def main():
    if os.getenv("SHOP_DB") != "xzxg_bench_v1" or os.getenv("SHOP_ROUTING") != "cases":
        raise RuntimeError("只允许隔离评测配置")
    with db() as d:
        assert d.one("select count(*) n from products")["n"] == 5000
    lookup([], "选品")
    OUT.mkdir(exist_ok=True, parents=True)
    rows = list(paired())
    existing = (
        [json.loads(s) for s in LOG.read_text("utf8").splitlines()]
        if LOG.exists()
        else []
    )
    assert len(rows) == 10

    async def submit(row, mode):
        if any(x["mode"] == mode and row[0] == x["id"] for x in existing):
            return
        result = await trial(row, mode)
        with LOG.open("a", encoding="utf8") as f:
            print(js(result), file=f)
        print(
            row[0],
            mode,
            result["passed"],
            result["target_ms"],
            result["error"],
            flush=True,
        )

    for i in range(0, 10, 2):
        for mode in ["0", "1"] if i % 4 == 0 else ["1", "0"]:
            os.environ["SHOP_MEMORY_ORDINAL"] = mode
            await asyncio.gather(*(submit(r, mode) for r in rows[i : i + 2]))
    report()


def report():
    data = [json.loads(s) for s in LOG.read_text("utf8").splitlines()]
    for mode in ("0", "1"):
        group = [x for x in data if x["mode"] == mode]
        times = [x["target_ms"] for x in group if x["target_ms"] is not None]
        print(
            mode,
            len(group),
            sum(x["passed"] for x in group),
            sum("memory_retrieval" in x["roles"] for x in group),
            statistics.mean(times) if times else None,
            statistics.median(times) if times else None,
            sum(u["prompt_tokens"] for x in group for u in x["usage"]),
            sum(x["retries"] for x in group),
        )


if __name__ == "__main__":
    asyncio.run(main())
