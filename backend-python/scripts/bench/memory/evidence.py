"""按期望事实核验进入后续链路的证据，不能据此推断生成答案正确率。"""

from collections import Counter
from decimal import Decimal
from statistics import mean

from app.core.values import js
from scripts.bench.memory.preferences_eval import HERE, LOG, PATH, read


def report():
    cases = read(HERE / "cases.jsonl")
    runs = read(LOG)
    quotes = read(PATH)
    assert len(cases) == 30 and runs.keys() == cases.keys()
    assert set(quotes) == {
        k
        for k, c in cases.items()
        if c["kind"] in {"distance", "cross_session", "conflict"}
    }
    out = [
        "# 记忆组件逐题结果",
        "",
        "记录数为案例路由裁剪前后。命中按商品 ID 列表完全一致或预期事实均在记忆摘要与槽位中出现计分。更新题额外检查有价格槽位时使用新预算。未测最终推荐。",
        "",
        "|题号|类别|记录数|基础命中|回查引文|",
        "|---|---|---:|---|---|",
    ]
    counts = Counter()
    for key, c in cases.items():
        r = runs[key]
        slots = (r["plan"] or {}).get("slots", {})
        raw = r["evidence"] + js(slots)
        if "ids" in c:
            ok = r["allowed"] == c["ids"]
        else:
            ok = all(x in raw for x in c["need"])
            if c["kind"] == "update" and "max_price" in slots:
                ok &= slots["max_price"] == int(c["need"][1])
        quote = quotes.get(key, {}).get("quote")
        if quote:
            assert any(quote in text for text in c["history"])
            assert all(s in quote for s in c["need"])
        counts[c["kind"]] += int(ok)
        out.append(
            f"|{key}|{c['kind']}|{r['visible']} → {r['keep']}|{int(ok)}|{quote or '—'}|"
        )
    print(counts)
    print("quote", sum(bool(r["quote"]) for r in quotes.values()))
    print(
        "recorded cost",
        sum(
            Decimal(u["cost"].lstrip("¥"))
            for x in [*runs.values(), *quotes.values()]
            for u in x["usage"]
            if u.get("cost")
        ),
    )
    for n in ("distance", "cross_session", "conflict"):
        print(n, mean(r["total_ms"] for r in runs.values() if r["kind"] == n))
    (HERE / "EVIDENCE.md").write_text("\n".join(out) + "\n", encoding="utf8")


if __name__ == "__main__":
    report()
