"""Evaluation suites and report contracts used by the admin UI."""

import json
import re
from datetime import datetime

from app.core.errors import fail, require
from app.core.settings import ROOT

SUITES = [
    (
        "rag_retriever_eval",
        "RAG 检索召回",
        "tool",
        "rag_recall_cases",
        "node quality/evals/run_rag_recall_eval.mjs quality/data/eval/rag_recall_cases.jsonl",
    ),
    (
        "product_search_eval",
        "商品召回重排",
        "tool",
        "rag_recall_cases",
        "node quality/evals/run_product_search_eval.mjs quality/data/eval/rag_recall_cases.jsonl",
    ),
    (
        "image_search_eval",
        "图片搜索",
        "tool",
        "image_search_cases",
        "node quality/evals/run_image_search_eval.mjs quality/data/eval/image_search_cases.jsonl",
    ),
    (
        "intent",
        "意图识别",
        "tool",
        "intent_cases",
        "node quality/evals/run_intent_eval.mjs quality/data/eval/intent_cases.jsonl",
    ),
    (
        "non_guide_intent",
        "非导购服务域识别",
        "tool",
        "non_guide_intent_cases",
        "node quality/evals/run_intent_eval.mjs quality/data/eval/non_guide_intent_cases.jsonl",
    ),
    (
        "agent_e2e",
        "导购 Agent 端到端",
        "agent",
        "agent_e2e_queries",
        "node quality/evals/run_agent_e2e.mjs quality/data/eval/agent_e2e_queries.jsonl",
    ),
    (
        "agent_no_inventory",
        "Agent 无库存误挂品",
        "agent",
        "agent_no_inventory_cases",
        "node quality/evals/run_agent_e2e.mjs quality/data/eval/agent_no_inventory_cases.jsonl",
    ),
]
NAMES = dict(
    rag_recall_cases="RAG 召回测试集",
    intent_cases="意图识别测试集",
    image_search_cases="图片搜索测试集",
    agent_e2e_queries="Agent 端到端测试集",
    agent_no_inventory_cases="Agent 无库存误挂品测试集",
)
TYPES = [
    ("no_inventory", "agent_no_inventory"),
    ("rag", "rag_recall"),
    ("intent", "intent"),
    ("image_search", "image_search_eval"),
    ("agent", "agent_e2e"),
]
FIELDS = "type dataset generated_at total evaluated hits correct accuracy hit_rate_at_k mrr by_query_type by_group by_case_type latency_ms image_total_duration_ms_p95 image_download_duration_ms_p95 image_embedding_duration_ms_p95 image_vector_search_duration_ms_p95 image_rerank_duration_ms_p95".split()


def report(f, detail=False):
    payload = json.loads(f.read_text("utf8"))
    if not isinstance(payload, dict):
        raise ValueError()
    variants = [x for x in payload.get("variants") or [] if isinstance(x, dict)]
    best = max(
        variants,
        key=lambda v: (v.get("hit_rate_at_k") or 0, v.get("mrr") or 0),
        default={},
    )
    summary = {k: payload.get(k) for k in FIELDS}
    summary["total"] = payload.get("total") or payload.get("total_cases")
    summary["pass_rate"] = (
        payload.get("pass_rate")
        or payload.get("accuracy")
        or payload.get("recall_case_hit_rate")
        or payload.get("hit_rate_at_k")
        or 0
    )
    if best:
        summary.update(
            variants=variants,
            evaluated=best.get("total"),
            pass_rate=best.get("hit_rate_at_k") or 0,
        )
        summary.update(
            {k: best.get(k) for k in ("hits", "hit_rate_at_k", "mrr", "by_query_type")}
        )
    base = dict(id=f.parent.name + "/" + f.stem, path=f.as_posix())
    if detail:
        return dict(
            base,
            summary=summary,
            results=payload.get("results", best.get("results")),
            raw=summary,
        )
    return dict(
        base,
        type=summary["type"] or "",
        dataset=summary["dataset"] or "",
        generated_at=summary["generated_at"] or "0001-01-01T00:00:00Z",
        total=summary["total"] or best.get("total") or 0,
        evaluated=summary["evaluated"] or 0,
        hits=summary["hits"] or 0,
        pass_rate=summary["pass_rate"],
    )


def dashboard(path):
    root = ROOT / "quality"
    if path:
        key = path.removeprefix("reports/")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", key) or ".." in key:
            fail("bad_report_id", "报告 ID 不合法")
        f = root / "reports" / (key + ".json")
        require(
            f.resolve().is_relative_to((root / "reports").resolve()) and f.is_file(),
            "report_not_found",
            "测评报告不存在",
        )
        return report(f, True)
    datasets = []
    for f in sorted((root / "data/eval").glob("*.jsonl")):
        kind = next((v for k, v in TYPES if k in f.stem), "custom")
        datasets.append(
            dict(
                id=f.stem,
                type=kind,
                name=NAMES.get(f.stem, f.stem),
                path=f.as_posix(),
                case_count=sum(
                    bool(x.strip()) for x in f.read_text("utf8").splitlines()
                ),
                updated_at=datetime.fromtimestamp(f.stat().st_mtime)
                .astimezone()
                .isoformat(),
            )
        )
    reports = []
    for f in sorted((root / "reports").glob("*/*.json")):
        try:
            reports.append(report(f))
        except (OSError, TypeError, ValueError):
            continue
    reports = sorted(reports, key=lambda r: r["generated_at"], reverse=True)[:50]
    tools = []
    for key, name, scope, dataset, cmd in SUITES:
        family = next(
            (x for x in ("rag_", "intent", "image_search") if key.startswith(x)), key
        )
        latest = next(
            (
                r["id"]
                for r in reports
                if key in r["type"] or r["type"].startswith(family)
            ),
            "",
        )
        tools.append(
            dict(
                id=key,
                name=name,
                scope=scope,
                dataset_id=dataset if any(x["id"] == dataset for x in datasets) else "",
                command=cmd,
                latest_report_id=latest,
            )
        )
    return dict(tools=tools, datasets=datasets, reports=reports)
