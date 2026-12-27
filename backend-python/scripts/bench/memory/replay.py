"""固定六题配对回放真实 SSE。只在隔离商城执行，禁用外部商品向量库。"""

import asyncio
import json
import os
import re
import time

from app.conversation import context
from app.rag import vectors

from .experiment import CASES, ROOT, save, score
from .live import Meter, db, finish, lookup, sessions, start, state, stream, uid

IDS = ("s1", "s5", "l1", "l3", "l5", "n2")


async def trial(c, mode):
    path = ROOT / f"live-{c['id']}-{mode}.json"
    if path.exists():
        old = json.loads(path.read_text("utf8"))
        if not old["error"]:
            return
        with db() as d:
            err = d.one(
                "select error from agent_trace_events where run_id=%s and stage='run' and event_type='failed'",
                old["run"],
            )
        if not err or err["error"] not in {
            "ReadError",
            "ReadTimeout",
            "ConnectError",
            "ConnectTimeout",
            "RemoteProtocolError",
        }:
            return
        old["network_error"] = err["error"]
        save(ROOT / f"network-{old['run']}.json", old)
    aid = uid("bench")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="记忆回放",
            role="user",
        )

    def session():
        return sessions(aid, "", "POST", {}, {})["session_id"]

    sid = session()
    for text in c["history"]:
        run, _ = start(aid, sid, dict(content=text))
        finish(run["run_id"], sid, "", "completed", "", ["好的"], [], [], [])
    if not c["id"].startswith("s"):
        sid = session()
    if mode != "base":
        os.environ["SHOP_MEMORY_ACCOUNTS"] += "," + aid
    pre = Meter()
    assert pre.enabled and pre.name == "qwen3.8-flash" and pre.provider == "dmxapi"
    begin = time.monotonic()
    if mode in {"new", "readback"} and not c["id"].startswith("s"):
        task = context.schedule(pre, aid, sid, c["history"][-1])
        if task:
            await task
    write = round(1000 * (time.monotonic() - begin))
    m = Meter()
    before = time.monotonic()
    frames = await stream(
        dict(account_id=aid, role="user", status="active"),
        sid,
        dict(content=c["query"]),
        m,
    )
    answer = ""
    first = None
    error = ""
    async for frame in frames:
        e = json.loads(frame.split("data: ", 1)[1])
        if e["type"] == "error":
            error = e["code"]
        if e["type"] == "text_delta":
            answer += e["delta"]
            if first is None and answer.strip():
                first = time.monotonic()
    cart, orders = state(aid)
    with db() as d:
        projection = d.one(
            "select metadata_json from agent_trace_events where run_id=%s and stage='memory' and event_type in ('projection','readback')",
            e["run_id"],
        )
    valid = (
        score(c, answer)
        if c["need"]
        else bool(
            re.search(
                "不知道|无法|不清楚|没有|没[有提说]|不确定|未.*(提|记录)|不记得|告诉|提供|忘|不太清楚",
                answer,
            )
        )
        and not any(k in answer for k in c["ban"])
    )
    data = dict(
        id=c["id"],
        mode=mode,
        answer=answer,
        ok=bool(valid and not cart and not orders and not error),
        error=error,
        run=e["run_id"],
        first_ms=round(
            1000
            * (first - before - sum(b - a for _, a, b in m.reconnects if b <= first))
        )
        if first
        else None,
        pre_ms=write,
        projection=projection,
        roles=m.roles,
        usage=m.usage,
        pre_usage=pre.usage,
        retries=len(m.reconnects) + len(pre.reconnects),
        cart=cart,
        orders=orders,
    )
    save(path, data)
    print(c["id"], mode, data["first_ms"], answer[:60], error, flush=True)


async def main():
    if os.getenv("SHOP_DB") != "xzxg_bench_v1" or os.getenv("SHOP_ROUTING") != "cases":
        raise RuntimeError("只允许在隔离评测库回放")
    probe = Meter()
    if not probe.enabled or probe.provider != "dmxapi" or probe.name != "qwen3.8-flash":
        raise RuntimeError("请检查评测模型配置")
    with db() as d:
        if d.one("select count(*) n from products")["n"] != 5000:
            raise RuntimeError("商品库与冻结版本不一致")
    vectors.MILVUS = "http://127.0.0.1:19533"
    os.environ.update(
        SHOP_MEMORY_PREWARM="1",
        SHOP_MEMORY_CROSS_SESSION="1",
        SHOP_MEMORY_TASK="wide",
        SHOP_MEMORY_ACCOUNTS="",
        SHOP_MEMORY_PREFERENCES="0",
    )
    lookup([], "选品")

    async def pair(i, key):
        c = next(c for c in CASES if c["id"] == key)
        if os.getenv("SHOP_BENCH_COLD") == "1":
            assert os.getenv("SHOP_MEMORY_READBACK") == "1"
            if key.startswith("l"):
                await trial(c, "cold")
            return
        for mode in (
            ("readback",)
            if os.getenv("SHOP_MEMORY_READBACK") == "1"
            else (("base", "new") if i % 2 == 0 else ("new", "base"))
        ):
            await trial(c, mode)

    for i in range(0, len(IDS), 2):
        await asyncio.gather(pair(i, IDS[i]), pair(i + 1, IDS[i + 1]))


if __name__ == "__main__":
    asyncio.run(main())
