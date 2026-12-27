"""六任务配对的理想网络口径。保留原始记录，仅扣除已知前台连接失败和退避。"""

import json
from statistics import mean, median

from .baseline import REPORT, p95
from .build import read
from .report import usage
from .route_report import compare

# 按导购提示词的分类标准预设，本批次包含两种导购子类和购物车操作。
EXPECTED = {
    "search-01.1": "category_shop_complex",
    "search-03.1": "category_shop_complex",
    "multi-02.1": "category_shop_no_brand",
    "multi-03.1": "category_shop_no_brand",
    "multi-02.2": "cart_service",
    "multi-03.2": "cart_service",
    "cart-07.1": "cart_service",
    "cart-10.1": "cart_service",
}


def reconnect_ms(turn, until, planner=False):
    # 需求摘要、追问和会话总结在关键路径外，不从首卡或目标购物车时间中扣除。
    spans = sorted(
        (r["start_ms"], min(r["end_ms"], until))
        for r in turn.get("reconnects", [])
        if r["role"] not in {"need_summary", "memory_summary", "followups"}
        and (not planner or r["role"].startswith("planner_"))
    )
    end = total = 0
    for a, b in spans:
        total += max(0, b - max(a, end))
        end = max(end, b)
    return total


def summarize(rows, events, expected=EXPECTED):
    out = compare(rows, events)
    for mode in ("two", "cases"):
        group = out[mode]
        turns = {
            f"{r['id']}.{n}": t
            for r in rows
            if r["mode"] == mode
            for n, t in enumerate(r["turns"], 1)
        }
        for key, d in group["details"].items():
            t = turns[key]
            d["expected"] = expected[key]
            d["correct"] = d["intent"] == [expected[key]]
            d["raw_wait_ms"] = d["wait_ms"]
            if d["wait_ms"] is not None:
                d["wait_ms"] -= reconnect_ms(t, d["wait_ms"])
            d["routing_ms"] -= reconnect_ms(t, t["ms"], True)
        group["intent_hits"] = sum(d["correct"] for d in group["details"].values())
        group["connections_retried"] = sum(
            len(t.get("reconnects", [])) for t in turns.values()
        )
    paired = [
        k
        for k in expected
        if all(
            out[m]["details"].get(k, {}).get("wait_ms") is not None
            for m in ("two", "cases")
        )
    ]
    out["missing"] = sorted(set(expected) - set(paired))
    for mode in ("two", "cases"):
        group = out[mode]
        details = [group["details"][k] for k in paired]
        waits = [d["wait_ms"] for d in details]
        group.pop("wait")
        if not waits:
            raise ValueError("没有可配对的有效结果")
        group.update(
            paired_wait_ms=mean(waits),
            p50_ms=median(waits),
            p95_ms=p95(waits),
            paired_routing_ms=mean(d["routing_ms"] for d in details),
        )
        for metric in ("first_product_card_ms", "target_cart_ms"):
            times = [d["wait_ms"] for d in details if d["metric"] == metric]
            group[metric] = mean(times) if times else None
    return out


if __name__ == "__main__":
    rows = list(read(REPORT / "final.jsonl"))
    events = list(read(REPORT / "events.jsonl"))
    result = summarize(rows, events)
    attempts = list(read(REPORT / "attempts.jsonl"))
    result["all_attempts_usage"] = usage([t for r in attempts for t in r["turns"]])
    (REPORT / "ideal.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    for mode in ("two", "cases"):
        print(mode, {k: v for k, v in result[mode].items() if k != "details"})
        for key, d in result[mode]["details"].items():
            print(
                key,
                d["wait_ms"],
                d["routing_ms"],
                d["intent"],
                d["fallback"],
                d["raw_wait_ms"],
            )
    print("missing", result["missing"], result["all_attempts_usage"])
