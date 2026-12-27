"""在隔离库串行计时。只在当前评测进程包裹原函数，不改业务代码和索引内容。"""

import json
from contextlib import ExitStack
from time import perf_counter
from unittest.mock import patch

from app.rag import products, ranking, vectors

from .baseline import REPORT, setup
from .build import OUT, read


def profile(q):
    times = {}
    counts = {}

    def wrap(module, name, label):
        original = getattr(module, name)

        def measured(*args, **kwargs):
            key = (
                label
                if name != "products"
                else ("keyword_sql" if "keyword" in kwargs else "catalog_load")
            )
            start = perf_counter()
            result = original(*args, **kwargs)
            times[key] = round((perf_counter() - start) * 1000, 3)
            if name == "products":
                counts[key] = len(result)
            if name == "hits":
                counts[key] = len(result)
            return result

        return patch.object(module, name, measured)

    with ExitStack() as stack:
        for target in (
            (vectors, "embed", "embedding"),
            (vectors, "hits", "milvus"),
            (products, "products", "mysql"),
            (ranking, "product_candidates", "facets"),
            (products, "post", "reranker"),
            (ranking, "relevant", "relevant"),
        ):
            stack.enter_context(wrap(*target))
        start = perf_counter()
        r = products.search(dict(query=q["query"], limit=5))
        total = (perf_counter() - start) * 1000
    if not counts.get("milvus") or r["rerank"]["fallback"]:
        raise RuntimeError("检索服务异常 " + q["id"])
    times["other"] = round(total - sum(times.values()), 3)
    return dict(
        id=q["id"],
        ms=round(total, 3),
        times=times,
        counts=counts,
        ids=r["product_ids"],
        scores=r["rerank"]["scores"],
    )


def main():
    if REPORT.name != "rag-diagnosis-01":
        raise ValueError("请设置 SHOP_BENCH_RUN=rag-diagnosis-01")
    setup()
    qs = list(read(OUT / "text.jsonl"))
    path = REPORT / "timing.jsonl"
    done = {r["id"] for r in read(path)} if path.exists() else set()
    print("warmup", profile(qs[0])["ms"], flush=True)
    with path.open("a", encoding="utf8") as f:
        for n, q in enumerate(qs, 1):
            if q["id"] in done:
                continue
            row = profile(q)
            print(json.dumps(row), file=f, flush=True)
            if n % 25 == 0:
                print(n, row["times"], flush=True)


if __name__ == "__main__":
    main()
