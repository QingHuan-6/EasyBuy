"""读取固定的商品、标注和中间结果，复算误筛、前五排名与价格上限。"""

import json
import re
import sys
from collections import Counter
from statistics import mean, median

from app.core.values import sha
from app.rag import ranking

from .baseline import metrics, p95
from .build import HOME, OUT, read

BASE = HOME / "baseline"
ROOT = HOME / "runs/rag-diagnosis-01"


def keyed(path):
    rows = list(read(path))
    result = {r["id"]: r for r in rows}
    assert len(result) == len(rows)
    return result


def card(x):
    return dict(
        productId=x["id"],
        name=x["title"],
        brand=x["brand"],
        categoryId="c_" + sha(x["category"])[:16],
        tags=x["category"].split("-"),
        sellingPoints=[],
        recommendReason="",
    )


def rules(query, cards):
    # 仅离线读取真实筛选器返回时的局部变量，不在计时进程安装探针。
    info = {}

    def capture(frame, event, arg):
        if event == "return" and frame.f_code is ranking.product_candidates.__code__:
            for k in ("brands", "cats"):
                info[k] = frame.f_locals[k]

    old = sys.getprofile()
    try:
        sys.setprofile(capture)
        picked = ranking.product_candidates(query, cards)
    finally:
        sys.setprofile(old)
    return [p["productId"] for p in picked], info


def cap(query):
    match = re.search(
        r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:元\s*(?:以内|预算内|内)|以内)", query
    )
    return float(match[1]) if match else None


def score(ids, grades):
    first = next((i for i, k in enumerate(ids[:5], 1) if grades.get(k, 0) >= 2), None)
    return dict(
        **metrics(ids[:5], grades),
        mrr=1 / first if first else 0,
        returned=len(ids[:5]),
        low=sum(grades.get(k, 2) < 2 for k in ids[:5]),
    )


def stages(q, r, alt, catalog):
    grades = q["grades"]
    pos = {k for k, v in grades.items() if v >= 2}
    union = list(dict.fromkeys(r["keyword"] + r["vector"]))
    selected, info = rules(q["query"], [card(catalog[k]) for k in union])
    assert selected == r["candidate"], q["id"]
    pools = dict(
        keyword=r["keyword"],
        vector=r["vector"],
        union=union,
        filtered=selected,
        pool=selected[:80],
        ranked=r["ranked"][:5],
        final=r["final"],
    )
    assert set(pools["ranked"]) <= set(pools["pool"])
    assert pools["final"] == pools["ranked"][: len(pools["final"])]
    coverage = {k: len(pos.intersection(v)) / len(pos) for k, v in pools.items()}
    lost = next(
        (
            k
            for k in ("union", "filtered", "pool", "ranked", "final")
            if not coverage[k]
        ),
        "hit",
    )
    rule_loss = []
    for pid in sorted(pos.intersection(union).difference(selected)):
        p = card(catalog[pid])
        text = " ".join([p["name"], p["brand"], p["categoryId"], *p["tags"]]).lower()
        facet = " ".join([p["brand"], p["categoryId"], *ranking.facets(p)[1]]).lower()
        brand = bool(info["brands"]) and not any(x in text for x in info["brands"])
        category = bool(info["cats"]) and not any(x in facet for x in info["cats"])
        assert brand or category
        rule_loss.append(
            dict(
                id=pid,
                why="both" if brand and category else "brand" if brand else "category",
            )
        )
    ceiling = cap(q["query"])
    over = [
        k
        for k in r["final"]
        if ceiling is not None and round(catalog[k]["price"], 2) > ceiling
    ]
    schemes = dict(
        rule=selected[:5],
        reranked=pools["ranked"],
        final=r["final"],
        vector_reranked=alt["ids"],
    )
    return dict(
        id=q["id"],
        split=q["split"],
        query=q["query"],
        coverage=coverage,
        lost=lost,
        **info,
        removed=rule_loss,
        size={k: len(v) for k, v in pools.items()},
        price_cap=ceiling,
        over=over,
        first_over=bool(over and over[0] == r["final"][0]),
        final=r["final"],
        scores={k: score(ids, grades) for k, ids in schemes.items()},
    )


def stats(rows):
    out = dict(
        n=len(rows),
        first_loss=Counter(x["lost"] for x in rows),
        removed=Counter(i["why"] for x in rows for i in x["removed"]),
    )
    for key in ("coverage", "size"):
        out[key] = {k: round(mean(x[key][k] for x in rows), 5) for k in rows[0][key]}
    out["scores"] = {
        mode: {k: round(mean(x["scores"][mode][k] for x in rows), 5) for k in sample}
        for mode, sample in rows[0]["scores"].items()
    }
    out["hard_filter"] = Counter(
        "+".join(sorted({i["why"] for i in x["removed"]}))
        for x in rows
        if x["lost"] == "filtered"
    )
    out["source_hits"] = Counter(
        "both"
        if x["coverage"]["keyword"] and x["coverage"]["vector"]
        else "keyword_only"
        if x["coverage"]["keyword"]
        else "vector_only"
        if x["coverage"]["vector"]
        else "neither"
        for x in rows
    )
    for before, after in (
        ("rule", "reranked"),
        ("reranked", "final"),
        ("final", "vector_reranked"),
    ):
        out[before + "_to_" + after] = {
            direction: [
                x["id"]
                for x in rows
                if x["scores"][after]["hit"] - x["scores"][before]["hit"] == step
            ]
            for direction, step in (("gain", 1), ("loss", -1))
        }
    budget = [x for x in rows if x["price_cap"] is not None]
    out["budget"] = dict(
        n=len(budget),
        nonempty=sum(bool(x["final"]) for x in budget),
        returned=sum(len(x["final"]) for x in budget),
        over=sum(len(x["over"]) for x in budget),
        first_over=sum(x["first_over"] for x in budget),
        any_over=sum(bool(x["over"]) for x in budget),
    )
    return out


def main():
    catalog = keyed(OUT / "catalog.jsonl")
    queries = keyed(OUT / "text.jsonl")
    original = keyed(BASE / "stages.jsonl")
    alt = keyed(BASE / "vector_pool.jsonl")
    assert (
        len(catalog) == 5000
        and len(queries) == 150
        and queries.keys() == original.keys() == alt.keys()
    )
    rows = [stages(q, original[k], alt[k], catalog) for k, q in queries.items()]
    ROOT.mkdir(exist_ok=True, parents=True)
    out = {
        "all": stats(rows),
        "dev": stats([x for x in rows if x["split"] == "dev"]),
        "test": stats([x for x in rows if x["split"] == "test"]),
    }
    timed = ROOT / "timing.jsonl"
    if timed.exists():
        runs = keyed(timed)
        if len(runs) == 150:
            assert runs.keys() == queries.keys()
            out["same_order"] = sum(
                runs[k]["ids"] == original[k]["final"] for k in runs
            )
            out["time"] = {}
            for stage in [
                "total",
                "embedding",
                "milvus",
                "keyword_sql",
                "catalog_load",
                "facets",
                "reranker",
                "relevant",
                "other",
            ]:
                values = [
                    r["ms"] if stage == "total" else r["times"].get(stage, 0)
                    for r in runs.values()
                ]
                out["time"][stage] = [round(f(values), 2) for f in (mean, median, p95)]
            out["catalog_reads"] = Counter(
                r["counts"].get("catalog_load", 0) for r in runs.values()
            )
    out["positive_over_cap"] = {
        x["id"]: sum(
            v >= 2 and round(catalog[k]["price"], 2) > x["price_cap"]
            for k, v in queries[x["id"]]["grades"].items()
        )
        for x in rows
        if x["price_cap"] is not None
    }
    (ROOT / "audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), "utf8"
    )
    (ROOT / "queries.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), "utf8"
    )
    print(out["all"], out.get("time"), out.get("same_order"), out.get("catalog_reads"))
    for x in rows:
        if x["lost"] == "filtered":
            print(
                x["id"], x["brands"], x["cats"], Counter(i["why"] for i in x["removed"])
            )
        if x["over"]:
            print(
                "price",
                x["id"],
                x["price_cap"],
                [catalog[k]["price"] for k in x["final"]],
            )


if __name__ == "__main__":
    main()
