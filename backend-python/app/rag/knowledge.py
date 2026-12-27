from app.core.errors import require
from app.core.values import camel
from app.rag import ranking
from app.rag.knowledge_fusion import excerpt, fuse
from app.rag.vectors import recall
from app.store.catalog import products
from app.store.mysql import db


def knowledge(b):
    q = require(
        (b.get("keyword") or b.get("query") or "").strip(),
        "empty_query",
        "请输入问题",
        400,
    )
    k = int(b.get("top_k", 5))
    k = k if 1 <= k <= 20 else 5
    parts = ranking.terms(q)
    vec = recall(q, "knowledge", ranking.setting("vector.top_n", 200))
    args = [f"%{t}%" for t in [q, *parts[:6]] for _ in range(2)]
    fields = "select chunk_id,title,snippet,source from knowledge_chunks where "
    where = " or ".join(["title like %s or snippet like %s"] * (len(args) // 2))
    with db() as d:
        rows = d.all(
            fields + where + " order by sort_order,chunk_id limit %s",
            *args,
            ranking.setting("keyword.top_n", 200),
        )
        missing = vec.keys() - {r["chunk_id"] for r in rows}
        if missing:
            rows.extend(
                d.all(
                    fields + "chunk_id in (" + ",".join(["%s"] * len(missing)) + ")",
                    *missing,
                )
            )
        cards = products(d)
    ranked = ranking.facet_filter(q, ranking.rank(rows, parts), cards)
    ranked = fuse(ranked, vec)
    return dict(
        keyword=q,
        items=[
            camel(dict(r, snippet=excerpt(r["snippet"], parts))) for r in ranked[:k]
        ],
    )
