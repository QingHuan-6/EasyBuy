"""在专用库测量现有商品检索，使用已知正例，保留逐条排名。"""

import json
import math
import os
import re
import statistics
import time

import httpx

from app.rag import products, vectors
from app.store.mysql import db

from .build import HOME, OUT, read

VERSION = os.getenv("SHOP_BENCH_RUN", "baseline")
if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", VERSION):
    raise ValueError("Invalid SHOP_BENCH_RUN")
REPORT = HOME / "baseline" if VERSION == "baseline" else HOME / "runs" / VERSION


def setup():
    os.environ["SHOP_DB"] = "xzxg_bench_v1"
    vectors.MILVUS = "http://127.0.0.1:19533"
    assert (
        httpx.get(vectors.MILVUS + "/health", trust_env=False).json()["service"]
        == "bench-v1"
    )
    with db() as d:
        ids = {r["product_id"] for r in d.all("select product_id from products")}
    # Milvus Lite 重启后已有集合处于 released，先通过隔离服务加载。
    vectors.vector("products", "collections/create")
    assert len(ids) == 5000 and ids == set(
        vectors.vector("products", "entities/manifest")
    ) == {x["id"] for x in read(OUT / "catalog.jsonl")}
    REPORT.mkdir(exist_ok=True, parents=True)


def p95(v):
    return sorted(v)[math.ceil(0.95 * len(v)) - 1]


def metrics(ids, grades):
    relevant = {k for k, v in grades.items() if v >= 2}

    def dcg(scores):
        return sum((2**v - 1) / math.log2(i + 2) for i, v in enumerate(scores[:5]))

    hits = len(set(ids[:5]) & relevant)
    return dict(
        recall=hits / len(relevant),
        hit=int(hits > 0),
        ndcg=dcg([grades.get(i, 0) for i in ids])
        / dcg(sorted(grades.values(), reverse=True)),
        unjudged=sum(i not in grades for i in ids),
    )


def summary(rows):
    return dict(
        n=len(rows),
        **{
            k: round(statistics.mean(x[k] for x in rows), 4)
            for k in ["hit", "recall", "ndcg", "unjudged", "ms"]
        },
        p95=p95([x["ms"] for x in rows]),
        empty=sum(not x["ids"] for x in rows),
        local=sum(x["provider"] == "local" for x in rows),
    )


def main():
    setup()
    path = REPORT / "retrieval.jsonl"
    rows = list(read(path)) if path.exists() else []
    done = {r["id"] for r in rows}
    with path.open("a", encoding="utf8") as f:
        for x in read(OUT / "text.jsonl"):
            if x["id"] in done:
                continue
            t = time.perf_counter()
            result = products.search(dict(query=x["query"], limit=5))
            ids = result["product_ids"]
            r = dict(
                id=x["id"],
                split=x["split"],
                ids=ids,
                provider=result["rerank"]["provider"],
                fallback=result["rerank"]["fallback"],
                ms=round(1000 * (time.perf_counter() - t)),
                **metrics(ids, x["grades"]),
            )
            print(json.dumps(r), file=f, flush=True)
            rows.append(r)
            if len(rows) % 10 == 0:
                print(summary(rows), flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 150
    print(summary(rows))


if __name__ == "__main__":
    main()
