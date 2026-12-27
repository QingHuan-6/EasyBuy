"""Python port of rag/tokenize.go, rag/ranker.go and MySQL knowledge facets."""

import re

from app.core.tokenize import terms
from app.retrievalconfig.settings import setting


def rank(rows, parts):
    def weight(name, value):
        return setting("rerank.weight." + name, value)

    title = weight("title_match", 0.35)
    term = weight("term_match", 0.45)
    brand = weight("brand_boost", 0.35)
    model = weight("model_boost", 0.30)
    category = weight("category_boost", 0.15)
    models = [
        x
        for x in parts
        if (len(x.encode()) >= 4 and re.search("[0-9]", x))
        or re.search(
            "iphone|ipad|macbook|matepad|matebook|thinkpad|mix|fold|pro|max|airism|ultraboost",
            x,
        )
    ]
    categories = [
        x
        for x in parts
        if re.search(
            "手机|平板|电脑|笔记本|面霜|精华|防晒|洁面|咖啡|茶饮|调味|跑鞋|t恤|夹克|碳酸|饮料",
            x,
        )
    ]

    def score(r):
        if not parts:
            return 0.1
        name = r["title"].lower()
        text = name + "\n" + r["snippet"].lower()
        count = sum(x in text for x in parts)
        value = title * any(x in name for x in parts) + term * (count / len(parts))
        # Go retrievalconfig.Apply assigns all query terms to BrandBoostTerms.
        if count:
            value += brand
        if any(x in text for x in models):
            value += model
        if any(x in text for x in categories):
            value += category
        return max(0, min(1, value))

    return sorted(rows, key=lambda r: (-score(r), r["chunk_id"]))


def facets(p):
    brand = p["brand"].strip().lower()
    brands = terms(brand) + ([brand] if brand else [])
    raw = list(p["tags"] or []) + [
        s for s in p["sellingPoints"] or [] if not re.search("[:：]", s)
    ]
    raw.extend(
        [
            p["categoryId"].removeprefix("c_dataset_"),
            {"c_phone": "手机", "c_mouse": "鼠标"}.get(p["categoryId"], ""),
        ]
    )
    broad = {
        "",
        "数码电子",
        "美妆护肤",
        "服饰运动",
        "食品饮料",
        "digital",
        "beauty",
        "clothes",
        "food",
    }
    cats = [
        t.strip().lower()
        for t in raw
        if t.strip().lower() not in broad and not any(x in t.lower() for x in brands)
    ]
    return brands, cats


def facet_filter(q, rows, cards):
    sources = {r["source"] for r in rows}
    cards = [p for p in cards if p["productId"] in sources]
    if not cards:
        return rows
    allowed = {p["productId"] for p in product_candidates(q, cards)}
    known = {p["productId"] for p in cards}
    return [
        r for r in rows if r["source"] not in known or r["source"] in allowed
    ] or rows


def product_candidates(q, cards):
    q = q.lower()
    info = {p["productId"]: (p, *facets(p)) for p in cards}
    brands = list(dict.fromkeys(x for _, bs, _ in info.values() for x in bs))[:80]
    brands = [x for x in brands if x in q or any(t in q for t in terms(x))]
    cats = [x for _, _, cs in info.values() for x in cs]
    for pattern, aliases in [
        (
            "电脑|笔记本|matebook|macbook|thinkbook|thinkpad",
            "笔记本电脑 笔记本 轻薄本 laptop",
        ),
        ("手机", "智能手机 手机 iphone"),
        ("平板", "平板电脑 平板 ipad matepad pad"),
        ("耳机", "真无线耳机 耳机 freebuds"),
    ]:
        if re.search(pattern, q):
            cats.extend(aliases.split())
    cats = [x for x in list(dict.fromkeys(cats))[:120] if x in q]
    parts = list(dict.fromkeys([q, *terms(q)]))[:12]
    ranked = []
    for p, _, cs in info.values():
        text = " ".join(
            [
                p["name"],
                p["brand"],
                p["categoryId"],
                *p["tags"],
                *p["sellingPoints"],
                p["recommendReason"],
            ]
        ).lower()
        facet = " ".join([p["brand"], p["categoryId"], *cs]).lower()
        if brands and not any(x in text for x in brands):
            continue
        if cats and not any(x in facet for x in cats):
            continue
        score = sum(x in text for x in parts) + 4 * (q in p["name"].lower())
        score += 10 * any(x in p["brand"].lower() for x in brands) + 8 * bool(cats)
        ranked.append((score, p))
    return [p for _, p in sorted(ranked, key=lambda pair: -pair[0])]


def document(p):
    lines = [
        label + ": " + p[field]
        for label, field in [
            ("product_id", "productId"),
            ("name", "name"),
            ("brand", "brand"),
            ("category_id", "categoryId"),
            ("merchant", "merchantName"),
            ("stock_status", "stockStatus"),
        ]
    ]
    if p["tags"]:
        lines.append("tags: " + "、".join(p["tags"]))
    if p["sellingPoints"]:
        lines.append("selling_points: " + "、".join(p["sellingPoints"]))
    if p["recommendReason"].strip():
        lines.append("recommend_reason: " + p["recommendReason"][:240])
    return chr(10).join(lines)


def rule_score(q, p, positive):
    def w(k, d):
        return setting("product.rerank.weight." + k, d)

    text = product_text(p)
    score = w("query_phrase", 2.0) * (q.lower() in text)
    for part in evidence_terms(q):
        if part in text:
            score += w("query_term", 6.0) * (1 + 0.5 * (part in p["name"].lower()))
    for field in ("brands", "categories", "terms"):
        for raw in positive.get(field, []):
            part = raw.strip().lower()
            if part and part in text:
                score += w("constraint", 12.0)
                if field == "brands" and part in p["brand"].lower():
                    score += w("brand", 18.0)
                if field == "categories":
                    score += w("category", 10.0) * (
                        1 + (part in p["categoryId"].lower())
                    )
    return score


def product_text(p):
    return "\n".join(
        [
            p["productId"],
            p["name"],
            p["brand"],
            p["categoryId"],
            p["merchantName"],
            p["recommendReason"],
            *p["tags"],
            *p["sellingPoints"],
            *p["riskNotes"],
        ]
    ).lower()


def evidence_terms(query):
    q = query.lower()
    generic = set("推荐 怎么选 好用 商品 产品 一下 几个 一款 适合".split())
    generic.update(
        x
        for x in re.split(r"[,，;；\s]+", setting("rerank.generic_terms", "").lower())
        if x
    )
    words = q.split()
    for word in words[:]:
        for item in sorted(generic):
            if word.startswith(item):
                words.append(word[len(item) :])
            if word.endswith(item):
                words.append(word[: -len(item)])
    items = [
        t
        for t in dict.fromkeys(words + terms(q))
        if t
        and t not in generic
        and not (t.endswith("推") and t + "荐" in q)
        and not (len(t) > 2 and any(w in t for w in generic))
    ]
    return [
        t
        for t in items
        if not any(
            t != u and t in u and not any(w in u for w in generic) for u in items
        )
    ]


def model_filter(model, q, b, pool):
    import asyncio
    from pathlib import Path

    from app.core.values import js

    prompt = Path(__file__).with_name("product_filter.txt").read_text("utf8")
    user = "用户检索词：" + q
    constraints = {k: b[k] for k in ("constraints", "negative") if b.get(k)}
    if constraints:
        user += "\n结构化约束：" + js(constraints)
    user += "\n\n候选商品：\n"
    for i, p in enumerate(pool, 1):
        user += f"{i}. product_id={p['productId']}\n名称：{p['name']}\n品牌：{p['brand']}\n类目ID：{p['categoryId']}"
        if p["tags"]:
            user += "\n标签：" + "、".join(p["tags"])
        if p["sellingPoints"]:
            user += "\n卖点：" + "、".join(p["sellingPoints"])
        user += "\n说明：" + p["recommendReason"][:120] + "\n\n"
    # Search runs in a worker thread for both HTTP and Agent tool calls.
    response = asyncio.run(model.structured(prompt, user, "product_filter"))
    ids = response["relevant_product_ids"]
    if not isinstance(ids, list):
        raise ValueError()
    allowed = {p["productId"]: p for p in pool}
    kept = [allowed[i] for i in dict.fromkeys(ids) if i in allowed]
    return (
        kept,
        [i for i in allowed if i not in ids],
        response.get("reason") or "小模型完成商品相关性过滤",
    )


def relevant(q, b, items):
    import httpx

    from app.llm import Model

    if not items:
        return [], [], "没有召回到商品"
    if b.get(
        "llm_filter_enabled", setting("product.llm_filter.enabled", "false") == "true"
    ):
        model = Model()
        if model.enabled:
            try:
                return model_filter(
                    model,
                    q,
                    b,
                    items[: setting("product.llm_filter.max_candidates", 10)],
                )
            except (ValueError, KeyError, TypeError, httpx.HTTPError):
                pass
    parts = evidence_terms(q)
    if not parts or setting("product.lexical_guard.enabled", "false") != "true":
        return items, [], "未启用词面保护或 query 缺少有效词面证据，保留原始检索结果"
    minimum = setting("product.lexical_guard.min_evidence_count", 1)
    ratio = setting("product.lexical_guard.min_match_ratio", 0.35)
    scored = []
    for p in items:
        text = product_text(p)
        scored.append((sum(x in text for x in parts), p))
    kept, dropped = [], []
    for count, p in sorted(scored, key=lambda x: (-x[0], x[1]["productId"])):
        if count >= minimum and (
            count / len(parts) >= ratio
            or (len(parts) <= 3 and count >= 1)
            or count >= 2
        ):
            kept.append(p)
        else:
            dropped.append(p["productId"])
    return kept, dropped, f"有 {len(kept)} 个商品达到词面证据要求"
