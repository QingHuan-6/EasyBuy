"""只读复跑。保留每个阶段的商品 ID，以便离线核对丢失位置。"""

import json
import os
from unittest.mock import patch

from app.rag import ranking
from app.store.mysql import db

from .baseline import REPORT, products, setup
from .build import OUT, read


def traces():
    os.environ["SHOP_DB"] = "xzxg_bench_v1"
    with db() as d, (REPORT / "events.jsonl").open("w", encoding="utf8") as f:
        for row in read(REPORT / "final.jsonl"):
            for t in row["turns"]:
                for e in d.all(
                    "select stage,event_type,status,duration_ms,error,metadata_json,trace_event_id from agent_trace_events where run_id=%s order by trace_event_id",
                    t["run_id"],
                ):
                    m = json.loads(e.pop("metadata_json"))
                    e["meta"] = {
                        k: m[k]
                        for k in (
                            "slots",
                            "keep",
                            "hits",
                            "parse_mode",
                            "protocol",
                            "arguments",
                            "result_item_count",
                            "tool",
                            "intent",
                            "route",
                            "reason",
                            "message",
                            "referenced_product_ids",
                            "prompt_chars",
                            "candidate_count",
                            "ok",
                            "product_ids",
                            "tool_count",
                            "streamed",
                            "status",
                            "name",
                        )
                        if k in m
                    }
                    e["ts"] = int(e.pop("trace_event_id")[4:-10]) // 1000000
                    print(
                        json.dumps(
                            dict(run=t["run_id"], case=row["id"], **e),
                            ensure_ascii=False,
                        ),
                        file=f,
                    )


def replay(q):
    data = {}
    fetch = products.products
    recall = products.recall

    def source(*args, **kw):
        rows = fetch(*args, **kw)
        if "keyword" in kw:
            data["keyword"] = [p["productId"] for p in rows]
        return rows

    def vectors(*args, **kw):
        result = recall(*args, **kw)
        data["vector"] = list(result)
        return result

    with (
        patch.object(products, "products", source),
        patch.object(products, "recall", vectors),
    ):
        r = products.search(dict(query=q, limit=5, llm_filter_enabled=False))
    assert not r["rerank"]["fallback"]
    data["candidate"] = r["candidate_product_ids"]
    data["ranked"] = [x["product_id"] for x in r["rerank"]["scores"]]
    data["final"] = r["product_ids"]
    return data


if __name__ == "__main__":
    traces()
    setup()
    print(
        {
            k: ranking.setting("product." + k, "unknown")
            for k in [
                "rerank.model_min_score",
                "rerank.model_max_score_delta",
                "lexical_guard.enabled",
                "rerank.max_candidates",
            ]
        },
        flush=True,
    )
    path = REPORT / "stages.jsonl"
    done = {r["id"] for r in read(path)} if path.exists() else set()
    with path.open("a", encoding="utf8") as f:
        for q in read(OUT / "text.jsonl"):
            if q["id"] in done:
                continue
            print(
                json.dumps(dict(id=q["id"], **replay(q["query"]))), file=f, flush=True
            )
