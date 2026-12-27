"""商品检索性能对照：按固定 150 条查询串行计时，并保存可逐条比对的返回结果。

用法（backend-python 目录，SHOP_BENCH_RUN=rag-perf-01）：
  python -X utf8 -m scripts.bench.rag_perf run before
  python -X utf8 -m scripts.bench.rag_perf run after
  python -X utf8 -m scripts.bench.rag_perf compare before after
"""

import json
import statistics
import sys
from contextlib import ExitStack
from time import perf_counter
from unittest.mock import patch

from app.rag import products, ranking, vectors

from .baseline import REPORT, p95, setup
from .build import OUT, read


def profile(q):
    times = {}
    counts = {}

    def wrap(module, name, label):
        original = getattr(module, name)

        def measured(*args, **kwargs):
            if name == "products":
                key = "keyword_sql" if "keyword" in kwargs else "catalog_load"
            else:
                key = label
            start = perf_counter()
            result = original(*args, **kwargs)
            times[key] = round((perf_counter() - start) * 1000, 3)
            if name in {"products", "products_by_ids"}:
                counts[key] = counts.get(key, 0) + len(result)
            if name == "hits":
                counts[key] = len(result)
            return result

        return patch.object(module, name, measured)

    targets = [
        (vectors, "embed", "embedding"),
        (vectors, "hits", "milvus"),
        (products, "products", "mysql"),
        (ranking, "product_candidates", "facets"),
        (products, "post", "reranker"),
        (ranking, "relevant", "relevant"),
    ]
    if hasattr(products, "products_by_ids"):
        targets.append((products, "products_by_ids", "catalog_load"))
    with ExitStack() as stack:
        for target in targets:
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
        candidate_product_ids=r["candidate_product_ids"],
        dropped_product_ids=r["dropped_product_ids"],
        relevance_status=r["relevance_status"],
        relevance_reason=r["relevance_reason"],
        provider=r["rerank"]["provider"],
        fallback=r["rerank"]["fallback"],
        scores=[(x["product_id"], round(x["score"], 6)) for x in r["rerank"]["scores"]],
    )


def summarize(rows):
    def stat(key):
        values = [r["times"].get(key, 0) for r in rows]
        return dict(mean=round(statistics.mean(values), 2), p95=round(p95(values), 2))

    ms = [r["ms"] for r in rows]
    loads = [r["counts"].get("catalog_load", 0) for r in rows]
    return dict(
        n=len(rows),
        total=dict(
            mean=round(statistics.mean(ms), 2),
            p50=round(statistics.median(ms), 2),
            p95=round(p95(ms), 2),
        ),
        catalog_load=dict(mean=round(statistics.mean(loads), 1), max=max(loads)),
        stages={
            k: stat(k)
            for k in (
                "embedding",
                "milvus",
                "keyword_sql",
                "catalog_load",
                "facets",
                "reranker",
                "relevant",
                "other",
            )
        },
    )


def run(label):
    if REPORT.name != "rag-perf-01":
        raise ValueError("请设置 SHOP_BENCH_RUN=rag-perf-01")
    setup()
    qs = list(read(OUT / "text.jsonl"))
    assert len(qs) == 150
    for _ in range(2):
        profile(qs[0])
    path = REPORT / (label + ".jsonl")
    rows = []
    with path.open("w", encoding="utf8", newline="\n") as f:
        for n, q in enumerate(qs, 1):
            row = profile(q)
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), file=f, flush=True)
            if n % 25 == 0:
                print(n, row["times"], flush=True)
    result = summarize(rows)
    (REPORT / (label + "-summary.json")).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def compare(a, b):
    left = {r["id"]: r for r in read(REPORT / (a + ".jsonl"))}
    right = {r["id"]: r for r in read(REPORT / (b + ".jsonl"))}
    assert len(left) == len(right) == 150 and left.keys() == right.keys()
    fields = [
        "ids",
        "candidate_product_ids",
        "dropped_product_ids",
        "relevance_status",
        "relevance_reason",
        "provider",
        "fallback",
        "scores",
    ]
    diffs = []
    for k in left:
        changed = [f for f in fields if left[k][f] != right[k][f]]
        if changed:
            diffs.append(dict(id=k, fields=changed))
    print("compared", len(left), "queries;", "diffs:", len(diffs))
    for d in diffs[:20]:
        print(json.dumps(d, ensure_ascii=False))
    return 0 if not diffs else 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        sys.exit(compare(sys.argv[2], sys.argv[3]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
