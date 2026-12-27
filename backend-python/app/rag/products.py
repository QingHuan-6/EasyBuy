import asyncio
import re
import time

import httpx

from app.core.errors import fail, require
from app.core.settings import TOKEN
from app.core.telemetry import current_trace, elapsed, record
from app.core.values import js
from app.rag import ranking
from app.rag.vectors import (
    GPU,
    post,
    recall,
)
from app.store.catalog import products, products_by_ids
from app.store.mysql import db


def filters(obj):
    return [
        v.lower()
        for k in ["brands", "terms", "categories"]
        for v in (obj or {}).get(k, [])
        if isinstance(v, str) and v
    ]


def search(b):
    start = time.monotonic()
    q = require(b.get("query", "").strip(), "empty_query", "请输入问题", 400)
    k = min(20, max(1, int(b.get("limit") or 10)))
    b = dict(b)
    for field in ("constraints", "negative"):
        raw = b.get(field) or {}
        if not isinstance(raw, dict):
            fail()
        normalized = {}
        for k2 in ("brands", "terms", "categories"):
            values = raw.get(k2) or []
            if not isinstance(values, list) or not all(
                isinstance(v, str) for v in values
            ):
                fail()
            parts = list(dict.fromkeys(v.strip() for v in values if v.strip()))
            if parts:
                normalized[k2] = parts
        b[field] = normalized
    vec = recall(q, "products", ranking.setting("product.initial_vector_limit", 80))
    with db() as d:
        rows = products(d, keyword=q)
        existing = {p["productId"] for p in rows}
        missing = [x for x in vec if x not in existing]
        if missing:
            by_id = {p["productId"]: p for p in products_by_ids(d, missing)}
            rows.extend(by_id[x] for x in vec if x in by_id and x not in existing)
    rows = ranking.product_candidates(q, rows)
    candidates = [p["productId"] for p in rows]
    neg = filters(b.get("negative"))
    dropped = [
        p["productId"] for p in rows if any(x in ranking.product_text(p) for x in neg)
    ]
    items = [p for p in rows if p["productId"] not in dropped]

    def cfg(key, default):
        return ranking.setting("product.rerank." + key, default)

    rerank_start = time.monotonic()
    enabled = cfg("enabled", "true") == "true"
    model = (
        enabled
        and bool(TOKEN)
        and b.get("rerank_model_enabled", cfg("model_enabled", "true") == "true")
    )
    meta = dict(
        enabled=enabled, provider="rule", model="", fallback=False, error="", scores=[]
    )
    scores = []
    if model and items:
        try:
            query = q
            for field, label in [("constraints", "正向约束"), ("negative", "负向约束")]:
                if filters(b.get(field)):
                    query += chr(10) + label + "：" + js(b[field])
            pool = items[: cfg("max_candidates", 80)]
            ranks = post(
                GPU + "/api/v1/services/rerank/text-rerank/text-rerank",
                dict(
                    input=dict(
                        query=query, documents=[ranking.document(p) for p in pool]
                    ),
                    parameters=dict(top_n=len(pool)),
                ),
            )["output"]["results"]
            scores = [(float(x["relevance_score"]), pool[x["index"]]) for x in ranks]
            if not scores:
                raise ValueError()
            threshold = cfg("model_min_score", 0.5)
            delta = cfg("model_max_score_delta", 0.12)
            if delta > 0:
                threshold = max(threshold, scores[0][0] - delta)
            items = [p for score, p in scores if score >= threshold]
            meta.update(provider="local", model="BAAI/bge-reranker-v2-m3")
        except (ValueError, httpx.HTTPError, KeyError, IndexError):
            fallback = cfg("fallback_rule_enabled", "true") == "true"
            meta.update(
                fallback=fallback,
                error="local_rerank_failed",
                provider="rule" if fallback else "",
            )
    if enabled and items and meta["provider"] == "rule":
        scores = sorted(
            [(ranking.rule_score(q, p, b.get("constraints") or {}), p) for p in items],
            key=lambda x: -x[0],
        )
        items = [p for _, p in scores]
    meta["scores"] = [
        dict(
            product_id=p["productId"],
            rank=i + 1,
            score=score,
            reasons=["bge_reranker_v2_m3" if meta["provider"] == "local" else "rule"],
        )
        for i, (score, p) in enumerate(scores[:20])
    ]
    # 这里位于同步检索线程，在相关性过滤前保存真实的重排次序。
    if enabled and current_trace.get() is not None:
        asyncio.run(
            record(
                "tools.search_products.rerank",
                "rerank",
                dict(
                    query=q,
                    provider=meta["provider"],
                    model=meta["model"],
                    fallback=meta["fallback"],
                    error=meta["error"],
                    candidate_product_ids=candidates,
                    product_ids=[p["productId"] for p in items],
                    dropped_product_ids=list(dropped),
                    rerank_scores=meta["scores"][:20],
                    constraints=b.get("constraints", {}),
                    negative=b.get("negative", {}),
                ),
                elapsed(rerank_start),
            )
        )
    negative_only = bool(candidates) and len(dropped) == len(candidates)
    items, excluded, reason = ranking.relevant(q, b, items)
    dropped = list(dict.fromkeys(excluded + dropped))
    weak = negative_only or bool(excluded and not items)
    items = items[: min(10, k, ranking.setting("product.ok.max_results", 10))]
    return dict(
        query=q,
        items=items,
        product_ids=[p["productId"] for p in items],
        candidate_product_ids=candidates,
        dropped_product_ids=dropped,
        relevance_status="ok" if items else "weak" if weak else "no_match",
        relevance_reason="候选商品全部命中用户否定约束" if negative_only else reason,
        duration_ms=int((time.monotonic() - start) * 1000),
        rerank=meta,
    )


def evaluate_products(b):
    result = search(b)
    fields = [
        "product_id",
        "sku_id",
        "name",
        "brand",
        "price",
        "image_url",
        "stock_status",
        "merchant_name",
        "selling_points",
        "risk_notes",
        "recommend_reason",
    ]

    def card(p):
        obj = {
            key: p[re.sub(r"_([a-z])", lambda m: m[1].upper(), key)] for key in fields
        }
        obj["recommend_reason"] = obj["recommend_reason"][:180]
        return obj

    result["items"] = [card(p) for p in result["items"]]
    return result
