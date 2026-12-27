"""知识片段融合。商品搜索保留自己的排序规则。"""


def fuse(lexical, vector_scores, offset=60):
    """两路名次各投一票。向量不可用时严格保持关键词顺序。"""
    if not vector_scores:
        return lexical
    dense = sorted(vector_scores, key=vector_scores.get, reverse=True)
    scores = {key: 1 / (offset + i) for i, key in enumerate(dense, 1)}
    for i, row in enumerate(lexical, 1):
        key = row["chunk_id"]
        scores[key] = scores.get(key, 0) + 1 / (offset + i)
    return sorted(lexical, key=lambda row: -scores[row["chunk_id"]])


def excerpt(text, parts, limit=160):
    """在原文中选取覆盖查询词最多的连续窗口，保留原句，不额外调用模型。"""
    text = text.strip()
    if len(text) <= limit or not parts:
        return text[:limit]
    # 按片段起点与命中附近取窗。无字面匹配时回退到开头。
    lower = text.lower()
    starts = {0}
    matches = []
    for term in dict.fromkeys(parts):
        if not term or len(term) > limit:
            continue
        pos = lower.find(term)
        if pos >= 0:
            matches.append(term)
            starts.add(max(0, min(pos - limit // 3, len(text) - limit)))

    def score(start):
        window = lower[start : start + limit]
        return sum(len(term) for term in matches if term in window), -start

    start = max(starts, key=score)
    return text[start : start + limit]
