"""六条固定请求配对评测。两批交换原版和实验版的先后顺序，网络异常保留尝试记录。"""

import asyncio
import json
import os

from .build import read
from .probe import traces
from .report import usage
from .retry_network import network
from .run import REPORT, Meter, run, setup, tasks

BATCHES = (("search-01", "multi-02", "cart-07"), ("search-03", "multi-03", "cart-10"))


async def main():
    if (
        not REPORT.name.startswith("route-pilot-")
        or Meter().name != "qwen3.8-flash"
        or not Meter().enabled
    ):
        raise RuntimeError("请使用独立 route-pilot- 目录和 Flash 评测配置")
    setup()
    cases = {c["id"]: c for c in tasks()}
    log = REPORT / "attempts.jsonl"
    history = list(read(log)) if log.exists() else []
    rows = []

    async def check(key, mode):
        previous = [r for r in history if (r["id"], r["mode"]) == (key, mode)]
        row = previous[-1] if previous else None
        for _ in range(len(previous), 4):
            if row and not network(row):
                break
            row = await run(cases[key])
            row["mode"] = mode
            with log.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            history.append(row)
            print(
                mode,
                key,
                row["passed"],
                [
                    (
                        t.get("first_product_card_ms"),
                        t.get("target_cart_ms"),
                        t["error"],
                    )
                    for t in row["turns"]
                ],
                flush=True,
            )
        return row

    variant = os.getenv("SHOP_ROUTE_VARIANT", "single")
    if variant not in {"single", "cases"} or any(
        r["mode"] not in ("two", variant) for r in history
    ):
        raise ValueError("请为每个路由实验选择独立目录")
    if variant == "cases":
        from app.agent.case_router.planner import lookup

        lookup([], "检查示例服务")
    modes = ("two", variant)
    for batch in BATCHES:
        for mode in modes:
            # 不在并发请求之间切换进程级开关。
            os.environ["SHOP_ROUTING"] = mode
            rows.extend(await asyncio.gather(*(check(key, mode) for key in batch)))
        modes = modes[::-1]
    (REPORT / "final.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf8"
    )
    traces()
    print(usage([t for r in history for t in r["turns"]]))


if __name__ == "__main__":
    asyncio.run(main())
