"""离线复核固定输入和逐条结果，不再调用模型。"""

import json
from collections import Counter
from decimal import Decimal
from statistics import mean

from .baseline import REPORT, metrics, p95, summary
from .build import OUT, read
from .shopping import grade, tasks


def usage(turns):
    frames = [u for t in turns for u in t["usage"]]
    calls = sum(len(t["roles"]) for t in turns)
    if frames and frames[0]["model"].startswith("qwen"):
        if any(u["model"] != frames[0]["model"] for u in frames):
            raise ValueError("评测记录混用了不同模型")
        prices = [
            Decimal(u["cost"][1:])
            for u in frames
            if str(u.get("cost", "")).startswith("¥")
        ]
        return dict(
            model=frames[0]["model"],
            calls=calls,
            usage_frames=len(frames),
            total_tokens=sum(u["total_tokens"] for u in frames),
            cost_frames=len(prices),
            recorded_cny=float(sum(prices)),
        )
    fields = [
        "total_tokens",
        "prompt_cache_hit_tokens",
        "prompt_cache_miss_tokens",
        "completion_tokens",
    ]
    counts = {k: sum(u[k] for u in frames) for k in fields}
    assert all(u["model"] == "deepseek-flash" for u in frames)
    cost = (
        counts["prompt_cache_hit_tokens"] * 0.02
        + counts["prompt_cache_miss_tokens"]
        + 4 * counts["completion_tokens"]
    ) / 1e6
    return dict(
        calls=calls,
        usage_frames=len(frames),
        offpeak_cny_recorded_only=round(cost, 5),
        **counts,
    )


def wait_metrics(turns):
    """以评测端收到 SSE 为准。旧记录无法补算的指标保留空样本。"""
    result = {}
    for key in (
        "ttft",
        "first_product_card_ms",
        "first_cart_state_ms",
        "target_cart_ms",
        "first_order_summary_ms",
        "message_end_ms",
        "after_content_ms",
    ):
        if key == "after_content_ms":
            values = [
                t["message_end_ms"] - t["last_content_ms"]
                for t in turns
                if "message_end_ms" in t and "last_content_ms" in t
            ]
        else:
            values = [t[key] for t in turns if t.get(key) is not None]
        result[key] = dict(
            count=len(values),
            mean_ms=round(mean(values)) if values else None,
            p95_ms=p95(values) if values else None,
        )
    return result


def report():
    ranking_file = REPORT / "retrieval.jsonl"
    ranking = list(read(ranking_file)) if ranking_file.exists() else []
    queries = {x["id"]: x for x in read(OUT / "text.jsonl")}
    if ranking_file.exists():
        assert len(ranking) == len({r["id"] for r in ranking}) == 150
    for r in ranking:
        q = queries[r["id"]]
        assert len(r["ids"]) == len(set(r["ids"])) <= 5
        assert all(r[k] == v for k, v in metrics(r["ids"], q["grades"]).items())
        assert r["split"] == q["split"]
    cases = list(tasks())
    assert cases == json.loads((REPORT / "tasks.json").read_bytes())
    records = list(read(REPORT / "final.jsonl"))
    data = {r["id"]: r for r in records}
    assert len(records) == len(data) == 30
    groups = Counter()
    failed = []
    for case in cases:
        r = data[case["id"]]
        turns = r["turns"]
        assert [t["query"] for t in turns] == case["turns"][: len(turns)]
        assert len(turns) == len(case["turns"]) or turns[-1]["error"]
        assert grade(case, turns, turns[-1]["cart"], r["orders"]) == r["passed"]
        if r["passed"]:
            groups[r["id"].split("-")[0]] += 1
        else:
            failed.append(r["id"])
    turns = [t for r in records for t in r["turns"]]
    pilot = REPORT / "shopping.jsonl"
    if REPORT.name == "qwen4-dmx-json-v1":
        pilot = REPORT.parent / "qwen4-dmx-v1" / "final.jsonl"
    seen = {t["run_id"] for t in turns}
    extra = []
    for source in (
        pilot,
        REPORT / "before-network-retry" / "final.jsonl",
        REPORT / "network-attempts.jsonl",
    ):
        if source.exists():
            for row in read(source):
                for t in row["turns"]:
                    if t["run_id"] not in seen:
                        extra.append(t)
                        seen.add(t["run_id"])
    ttft = [t["ttft"] for t in turns if t["ttft"] is not None]
    stats = dict(
        wait=wait_metrics(turns),
        retrieval=summary(ranking) if ranking else None,
        test=summary([r for r in ranking if r["split"] == "test"]) if ranking else None,
        returned=sum(len(r["ids"]) for r in ranking) if ranking else None,
        unjudged=sum(r["unjudged"] for r in ranking) if ranking else None,
        passed=sum(groups.values()),
        groups=groups,
        failed=failed,
        turns=len(turns),
        errors=sum(bool(t["error"]) for t in turns),
        first_text_count=len(ttft),
        mean_first_text_ms=round(mean(ttft)) if ttft else None,
        p95_first_text_ms=p95(ttft) if ttft else None,
        mean_turn_ms=round(mean(t["ms"] for t in turns)),
        p95_turn_ms=p95([t["ms"] for t in turns]),
        p95_task_ms=p95([sum(t["ms"] for t in r["turns"]) for r in records]),
        usage=usage(turns),
        including_pilot=usage(turns + extra),
    )
    (REPORT / "summary.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(stats)


if __name__ == "__main__":
    report()
