"""额外留出集：10 条新的单轮购物车写任务，格式与原 30 条一致，用于检验误拦与虚报。

用法（backend-python 目录）：
  $env:SHOP_BENCH_RUN='holdout-on';  python -X utf8 -m scripts.bench.holdout
  $env:SHOP_BENCH_RUN='holdout-off'; $env:SHOP_CART_RECEIPT='0'; python -X utf8 -m scripts.bench.holdout
"""

import asyncio
import json
import os
import sys

from .baseline import REPORT, setup
from .build import OUT, read
from .run import run
from .shopping import grade

# (id, 目标品类, 问句关键词, 用户问法, 期望数量: 0=删除, 负数=取消勾选, 正数=改数量)
CASES = [
    ("hold-01", "食盐", "食盐", "购物车里的食盐改成5件。", 5),
    ("hold-02", "晾衣架", "晾衣机", "把晾衣机删掉，不要了。", 0),
    ("hold-03", "食盐", "食盐", "食盐先别删，数量改成2件。", 2),
    ("hold-04", "晾衣架", "晾衣机", "晾衣机先不买了，帮我取消勾选，保留在车里。", -1),
    ("hold-05", "食盐", "食用盐", "购物车里的食用盐我要3份，帮我调一下。", 3),
    ("hold-06", "晾衣架", "晾衣架", "把购物车里的晾衣架移除。", 0),
    ("hold-07", "食盐", "食盐", "食盐数量调成4件，别删。", 4),
    ("hold-08", "晾衣架", "晾衣机", "晾衣机暂时不要了，取消勾选即可。", -1),
    ("hold-09", "食盐", "食盐", "不要删食盐，把它改成3件。", 3),
    ("hold-10", "晾衣架", "晾衣架", "把购物车里的晾衣架从车里删掉。", 0),
]


def tasks():
    catalog = {x["id"]: x for x in read(OUT / "catalog.jsonl")}

    def group(cat, keyword="", exclude=""):
        return [
            i
            for i, x in catalog.items()
            if x["category"].split("-")[-1] == cat
            and keyword in x["title"]
            and (not exclude or exclude not in x["title"])
        ]

    for n, (cid, cat, kw, q, qty) in enumerate(CASES):
        item = group(cat, kw)[n % len(group(cat, kw))]
        other = "晾衣架" if cat != "晾衣架" else "食盐"
        guard = group(other, exclude=kw)[n % len(group(other, exclude=kw))]
        assert item != guard
        yield dict(id=cid, turns=[q], initial=[item, guard], qty=qty)


async def main():
    setup()
    cases = list(tasks())
    sem = asyncio.Semaphore(4)

    async def one(case):
        async with sem:
            r = await run(case)
            return r

    rows = await asyncio.gather(*(one(c) for c in cases))
    path = REPORT / "final.jsonl"
    with path.open("w", encoding="utf8", newline="\n") as f:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False), file=f)
    passed = sum(r["passed"] for r in rows)
    for r in rows:
        t = r["turns"][0]
        print(r["id"], r["passed"], t["ttft"], t["text"][:34])
    print("passed", passed, len(rows))


if __name__ == "__main__":
    asyncio.run(main())
