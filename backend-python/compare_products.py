"""Replay product queries on both local backends without changing server settings."""

import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "quality/data/eval/rag_recall_cases.jsonl"


def run(port, cases, model):
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False, timeout=60
    ) as c:
        credentials = dict(
            username=os.getenv("EVAL_ADMIN_USERNAME", "admin"),
            password=os.getenv("EVAL_ADMIN_PASSWORD", "admin123456"),
        )
        c.headers["Authorization"] = (
            "Bearer "
            + c.post("auth/login", json=credentials).raise_for_status().json()["token"]
        )
        results = []
        try:
            for case in cases:
                meta = case.get("metadata") or {}
                constraints = dict(
                    brands=[meta["brand"]] if meta.get("brand") else [],
                    terms=[],
                    categories=[
                        s for s in (meta.get("sub_category"), case.get("category")) if s
                    ],
                )
                params = dict(
                    query=case["query"],
                    limit=case.get("top_k", 10),
                    constraints=constraints,
                    rerank_model_enabled=model,
                    llm_filter_enabled=False,
                )
                for i in range(9):
                    r = c.post("eval/products", json=params)
                    if r.status_code != 429:
                        break
                    time.sleep(min(8, 2**i))
                row = r.raise_for_status().json()
                ids = row.get("product_ids") or []
                rank = next(
                    (
                        i
                        for i, pid in enumerate(ids, 1)
                        if pid in case["expected_product_ids"]
                    ),
                    0,
                )
                results.append(
                    dict(
                        id=case["id"],
                        query=params["query"],
                        product_ids=ids,
                        candidate_product_ids=row.get("candidate_product_ids") or [],
                        rank=rank,
                        provider=(row.get("rerank") or {}).get("provider"),
                    )
                )
                if len(results) % 50 == 0:
                    print(port, len(results), flush=True)
        finally:
            c.post("auth/logout")
    return results


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--rule", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--go-report", type=Path)
    args = parser.parse_args()
    cases = [json.loads(s) for s in DATA.read_text("utf8").splitlines() if s.strip()]
    cases = [x for x in cases if x.get("expected_product_ids")][: args.limit]
    mode = "rule" if args.rule else "model"
    target = (
        ROOT
        / "quality/reports"
        / datetime.now().strftime("python_compare_%Y%m%d_%H%M%S")
    )
    target.mkdir(parents=True)
    print(target, flush=True)
    runs = []
    for port in [8080, 8081]:
        if args.go_report and port == 8080:
            report = json.loads(args.go_report.read_text("utf8"))
            assert report["mode"] == mode
            rows = report["results"]
            assert [(x["id"], x["query"]) for x in rows] == [
                (x["id"], x["query"]) for x in cases
            ]
        else:
            rows = run(port, cases, not args.rule)
        hits = sum(bool(x["rank"]) for x in rows)
        report = dict(
            type="product_search_eval",
            mode=mode,
            dataset=DATA.name,
            generated_at=datetime.now().astimezone().isoformat(),
            total=len(rows),
            hits=hits,
            hit_rate_at_k=hits / len(rows),
            mrr=sum(1 / x["rank"] for x in rows if x["rank"]) / len(rows),
        )
        print(port, report, flush=True)
        (target / f"products_{port}.json").write_text(
            json.dumps(dict(report, results=rows), ensure_ascii=False), "utf8"
        )
        runs.append(rows)
    for field in ["candidate_product_ids", "product_ids", "rank"]:
        print(
            field,
            sum(a[field] == b[field] for a, b in zip(*runs, strict=True)),
            "/",
            len(cases),
        )


if __name__ == "__main__":
    main()
