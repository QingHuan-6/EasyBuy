"""FAQ100 固定回放。只把历史和本轮问题送给检索器。"""

import argparse
import json

from app.rag import ranking
from app.rag.knowledge_fusion import fuse
from scripts.bench.faq100.validate import HERE, read, validate
from scripts.bench.knowledge_eval import CACHE, collect, snapshot


def retrieve(q, vec, rows, cards):
    parts = ranking.terms(q)
    keys = [q.lower(), *parts[:6]]
    pool = [
        r
        for r in rows.values()
        if any(t in r["title"].lower() or t in r["snippet"].lower() for t in keys)
    ][: ranking.setting("keyword.top_n", 200)]
    seen = {r["chunk_id"] for r in pool}
    pool.extend(rows[k] for k in vec if k not in seen)
    old = ranking.facet_filter(q, ranking.rank(pool, parts), cards)
    return {
        "pool": pool,
        "original": old,
        "dense": [rows[k] for k in vec],
        "rrf": fuse(old, vec),
    }


def run(refresh):
    validate()
    queries = {
        x["id"]: "\n".join([h["content"] for h in x["history"]] + [x["query"]])
        for x in read("queries.jsonl")
    }
    if refresh:
        collect(inputs=queries.values())
    rows, cards = snapshot()
    cache = json.loads(CACHE.read_text())
    details = []
    for key, q in queries.items():
        variants = retrieve(q, cache[q], rows, cards)
        details.append(
            dict(
                id=key,
                query=q,
                ranking={n: [r["chunk_id"] for r in rs] for n, rs in variants.items()},
            )
        )
    labels = {x["id"]: x for x in read("labels.jsonl")}
    for x in details:
        label = labels[x["id"]]
        target = label["chunk_id"]
        x.update(kind=label["kind"], target=target)
        for n, ids in x.pop("ranking").items():
            x[n] = ids.index(target) + 1 if target in ids else 0
            if n != "pool":
                x[n + "_top5"] = ids[:5]
    (HERE / "ranks.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in details),
        encoding="utf8",
    )
    report = [
        "|分组|方案|数量|Hit@1|Hit@5|Hit@10|MRR@10|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for group in ["全部", "单轮", *sorted({x["kind"] for x in details})]:
        subset = [
            x
            for x in details
            if group == "全部"
            or group == x["kind"]
            or (group == "单轮" and x["kind"] != "多轮指代")
        ]
        for variant in ("original", "dense", "rrf"):
            p = [x[variant] for x in subset]
            hits = [sum(0 < i <= k for i in p) for k in (1, 5, 10)]
            mrr = sum(1 / i for i in p if 0 < i <= 10) / len(p)
            report.append(
                f"|{group}|{variant}|{len(p)}|{hits[0]}|{hits[1]}|{hits[2]}|{mrr:.4f}|"
            )
    text = "\n".join(report)
    print(text)
    (HERE / "metrics.md").write_text(
        "# FAQ100 检索结果\n\nHit 列为命中题数，除以该组数量可得命中率。original 为原规则，dense 为纯向量，rrf 为筛选后融合。\n\n"
        + text
        + "\n",
        encoding="utf8",
    )
    for x in details:
        if not 0 < x["rrf"] <= 5 or not 0 < x["dense"] <= 5:
            print(x["id"], x["pool"], x["original"], x["dense"], x["rrf"], x["query"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true")
    run(parser.parse_args().collect)
