"""原作者 100 商品知识库离线回放。只消费冻结快照，不连接商品评测库。"""

import json
import sqlite3
from pathlib import Path

from app.core.settings import LOCAL, ROOT
from app.rag import ranking, vectors
from app.rag.knowledge_fusion import fuse

HERE = Path(__file__).parent
CACHE = ROOT / "backend-python/.local/knowledge-replay.json"


def snapshot():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    for line in (LOCAL / "eval100-v1/catalog.sql").read_text("utf8").splitlines():
        if line.startswith(
            ("INSERT INTO `products`", "INSERT INTO `knowledge_chunks`")
        ):
            conn.execute(
                line.split(" VALUES")[0].replace("INSERT INTO", "CREATE TABLE")
            )
            conn.execute(
                line.replace(r"\'", "''")
                .replace(r"\"", '"')
                .replace(r"\n", "\n")
                .replace(r"\\", "\\")
            )
    cards = [
        dict(
            productId=r["product_id"],
            name=r["name"],
            brand=r["brand"],
            categoryId=r["category_id"],
            tags=json.loads(r["tags_json"]),
            sellingPoints=json.loads(r["selling_points_json"]),
            recommendReason=r["recommend_reason"],
        )
        for r in conn.execute("select * from products order by sort_order,product_id")
    ]
    rows = {
        r["chunk_id"]: dict(r)
        for r in conn.execute(
            "select chunk_id,title,snippet,source from knowledge_chunks order by sort_order,chunk_id"
        )
    }
    assert len(cards) == 100 and len(rows) == 992
    return rows, cards


def official_faq():
    """只取冻结库中的商品，逐条校验原题、参考答案与入库片段。"""
    rows, cards = snapshot()
    ids = {c["productId"] for c in cards}
    seen = set()
    for path in sorted(
        (ROOT / "quality/data/ecommerce_agent_dataset").rglob("p_*.json")
    ):
        if path.stem not in ids:
            continue
        product = json.loads(path.read_text("utf-8-sig"))
        for i, pair in enumerate(product["rag_knowledge"]["official_faq"], 1):
            key = f"{product['product_id']}_ck_faq_{i:02d}"
            row = rows[key]
            if key in seen or (row["title"], row["snippet"], row["source"]) != (
                pair["question"],
                pair["answer"],
                product["product_id"],
            ):
                raise ValueError(f"FAQ 与快照不一致 {key}")
            seen.add(key)
            yield "official_faq", pair["question"], [key]
    if len(seen) != 439:
        raise ValueError("原始 FAQ 数量不匹配")


def cases(official=False):
    if official:
        yield from official_faq()
        return
    path = ROOT / "quality/data/eval/rag_recall_cases.jsonl"
    for line in path.read_text("utf8").splitlines():
        item = json.loads(line)
        yield "author", item["query"], item["expected_chunk_ids"]
    for line in (HERE / "knowledge_faq.tsv").read_text("utf8").splitlines():
        target, q = line.split("\t")
        yield "faq", q, [target]


def collect(official=False, *, inputs=None):
    if int(vectors.vector("knowledge", "collections/get_stats")["rowCount"]) != 992:
        raise ValueError("需要原版 992 条知识向量")
    vectors.vector("knowledge", "collections/create")
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    if inputs is None:
        inputs = (q for _, q, _ in cases(official))
    queries = list(dict.fromkeys(q for q in inputs if q not in data))
    for start in range(0, len(queries), 10):
        batch = queries[start : start + 10]
        res = vectors.post(vectors.GPU + "/v1/embeddings", {"input": batch})["data"]
        for r in res:
            hits = vectors.hits(
                "knowledge", r["embedding"], ranking.setting("vector.top_n", 80)
            )
            if not hits:
                raise ValueError("知识向量库为空")
            data[batch[r["index"]]] = {
                h["chunk_id"]: h["distance"]
                for h in hits
                if h["distance"] >= ranking.setting("vector.min_score", 0.5)
            }
        CACHE.write_text(json.dumps(data))
    print("cached queries", len(data))


def evaluate(official=False):
    from collections import defaultdict

    rows, cards = snapshot()
    cache = json.loads(CACHE.read_text())
    results = defaultdict(list)
    details = []
    for group, q, targets in cases(official):
        assert set(targets) <= rows.keys()
        parts = ranking.terms(q)
        vec = cache[q]
        keys = [q.lower(), *parts[:6]]
        pool = [
            r
            for r in rows.values()
            if any(t in r["title"].lower() or t in r["snippet"].lower() for t in keys)
        ][: ranking.setting("keyword.top_n", 200)]
        seen = {r["chunk_id"] for r in pool}
        pool.extend(rows[k] for k in vec if k not in seen)
        old = ranking.facet_filter(q, ranking.rank(pool, parts), cards)
        variants = {
            "pool": pool,
            "original": old,
            "dense": [rows[k] for k in vec],
            "rrf": fuse(old, vec),
        }
        detail = dict(query=q, targets=targets)
        for name, ranked in variants.items():
            pos = next(
                (i for i, r in enumerate(ranked, 1) if r["chunk_id"] in targets), 0
            )
            results[group, name].append(pos)
            detail[name] = pos
        details.append(detail)
    if official:
        CACHE.with_name("official-faq-ranks.json").write_text(
            json.dumps(details, ensure_ascii=False, indent=2), encoding="utf8"
        )
    for group in ("official_faq",) if official else ("author", "faq"):
        pairs = list(
            zip(results[group, "original"], results[group, "rrf"], strict=True)
        )
        print(
            group,
            "Hit@5 gained/lost",
            sum(not 0 < a <= 5 and 0 < b <= 5 for a, b in pairs),
            sum(0 < a <= 5 and not 0 < b <= 5 for a, b in pairs),
        )
    for key, p in results.items():
        print(
            *key,
            len(p),
            "found",
            sum(bool(i) for i in p),
            "hit1/5/10",
            *[sum(0 < i <= k for i in p) for k in (1, 5, 10)],
            "MRR10",
            round(sum(1 / i for i in p if 0 < i <= 10) / len(p), 4),
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--collect", action="store_true", help="调用本地 BGE 和 Milvus 补齐缺失向量结果"
    )
    parser.add_argument(
        "--official-faq", action="store_true", help="只跑 439 条原始 FAQ"
    )
    args = parser.parse_args()
    if args.collect:
        collect(args.official_faq)
    evaluate(args.official_faq)
