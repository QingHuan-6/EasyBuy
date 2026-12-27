"""离线按任务和轮次配对，不把缺失的结果时间记成零或用纯文本时间替代。"""

import json
from collections import defaultdict
from statistics import mean

from .baseline import REPORT
from .build import read
from .report import usage, wait_metrics


def compare(rows, events):
    by_run = defaultdict(list)
    for event in events:
        by_run[event["run"]].append(event)
    result = {}
    variant = "cases" if any(r["mode"] == "cases" for r in rows) else "single"
    modes = ("two", variant)
    if any(r["mode"] not in modes for r in rows):
        raise ValueError("mixed route experiments")
    for mode in modes:
        group = [r for r in rows if r["mode"] == mode]
        turns = [t for r in group for t in r["turns"]]
        details = {}
        for r in group:
            for n, t in enumerate(r["turns"]):
                key = f"{r['id']}.{n + 1}"
                events_for_run = by_run[t["run_id"]]
                if not events_for_run or key in details:
                    raise ValueError(key)
                metric = (
                    "target_cart_ms"
                    if n or r["id"].startswith("cart-")
                    else "first_product_card_ms"
                )
                details[key] = dict(
                    metric=metric,
                    wait_ms=t.get(metric),
                    routing_ms=sum(
                        e["duration_ms"]
                        for e in events_for_run
                        if e["stage"].startswith("planner.")
                        and e["event_type"] in ("llm_call", "retrieved", "fallback")
                    ),
                    intent=[
                        e["meta"].get("intent")
                        for e in events_for_run
                        if e["event_type"] == "selected"
                    ],
                    fallback=any(e["event_type"] == "fallback" for e in events_for_run),
                    error=t["error"],
                )
        result[mode] = dict(
            passed=sum(r["passed"] for r in group),
            tasks=len(group),
            failed=[r["id"] for r in group if not r["passed"]],
            wait=wait_metrics(turns),
            usage=usage(turns),
            details=details,
        )
    a, b = (result[m]["details"] for m in modes)
    complete = sorted(
        k
        for k in a.keys() & b.keys()
        if all(d[k]["wait_ms"] is not None for d in (a, b))
    )
    result["missing"] = sorted((a.keys() | b.keys()) - set(complete))
    for mode, details in (("two", a), (variant, b)):
        for field in ("wait_ms", "routing_ms"):
            result[mode]["paired_" + field] = (
                round(mean(details[k][field] for k in complete)) if complete else None
            )
    return result


if __name__ == "__main__":
    report = compare(list(read(REPORT / "final.jsonl")), read(REPORT / "events.jsonl"))
    report["including_retries"] = usage(
        [t for r in read(REPORT / "attempts.jsonl") for t in r["turns"]]
    )
    (REPORT / "route-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), "utf8"
    )
    print(report)
