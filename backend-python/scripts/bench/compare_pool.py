"""仅对缓存中的候选做离线对照。保留原向量前 80，复用原模型、阈值和商品文本。"""

import json

from app.rag import ranking

from .baseline import REPORT, db, products, setup
from .build import OUT, read


def main():
    setup()
    with db() as d:
        docs = {p["productId"]: ranking.document(p) for p in products.products(d)}
    queries = {q["id"]: q["query"] for q in read(OUT / "text.jsonl")}
    path = REPORT / "vector_pool.jsonl"
    done = {r["id"] for r in read(path)} if path.exists() else set()
    threshold = ranking.setting("product.rerank.model_min_score", 0.5)
    delta = ranking.setting("product.rerank.model_max_score_delta", 0.12)
    assert threshold == 0 and delta == 0.12
    with path.open("a", encoding="utf8") as f:
        for row in read(REPORT / "stages.jsonl"):
            if row["id"] in done:
                continue
            ids = row["vector"][:80]
            response = products.post(
                products.GPU + "/api/v1/services/rerank/text-rerank/text-rerank",
                dict(
                    input=dict(
                        query=queries[row["id"]], documents=[docs[i] for i in ids]
                    ),
                    parameters=dict(top_n=len(ids)),
                ),
            )
            ranks = response["output"]["results"]
            floor = max(threshold, float(ranks[0]["relevance_score"]) - delta)
            kept = [
                ids[r["index"]] for r in ranks if float(r["relevance_score"]) >= floor
            ][:5]
            print(json.dumps(dict(id=row["id"], ids=kept)), file=f, flush=True)


if __name__ == "__main__":
    main()
