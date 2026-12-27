"""统一评测：从现有评测运行结果生成多指标报告（质量/成本/性能）。

MVP 只评估 basic_skill / multi_turn 两个端到端数据集，复用 scripts.bench.shopping.grade
做通过判定，保证与旧 report.py 口径一致；模块级指标待 runner 接入 Trace 后补齐。
用法：python -X utf8 -m scripts.eval.report --bench-run parallel-tail-on
"""

import argparse
import json
import statistics
from decimal import Decimal
from pathlib import Path

from scripts.bench import shopping
from scripts.eval.schema import PRIMARY_METRIC

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT.parent
EVAL_ROOT = SHOP / "quality/agent_eval"
RUNS = ROOT / ".local/bench/runs"


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def p95(values):
    values = sorted(values)
    return values[max(0, int(0.95 * len(values) + 0.999999) - 1)] if values else 0


def after_content(turn):
    if "message_end_ms" in turn and "last_content_ms" in turn:
        return turn["message_end_ms"] - turn["last_content_ms"]
    return None


def cost_of(usage):
    total = Decimal("0")
    frames = 0
    for u in usage:
        c = str(u.get("cost") or "")
        if c.startswith("¥"):
            total += Decimal(c[1:])
            frames += 1
    return total, frames


def grade_case(case, row):
    """复用旧 grader 做通过判定；非 shopping 来源的用例返回 None（本次运行未覆盖）。"""
    legacy = case.get("meta", {}).get("legacy")
    if not legacy or case["meta"].get("kind") not in {"search", "multi", "cart"}:
        return None
    turns = row["turns"]
    cart = turns[-1].get("cart", {})
    passed = shopping.grade(legacy, turns, cart, row.get("orders", 0))
    assert passed == row["passed"], case["id"]
    return passed


def evaluate(bench_run):
    run_dir = RUNS / bench_run
    rows = {r["id"]: r for r in read_jsonl(run_dir / "final.jsonl")}
    cases = []
    for name in ("basic_skill", "multi_turn"):
        cases.extend(read_jsonl(EVAL_ROOT / "datasets" / f"{name}.jsonl"))

    results = []
    for c in cases:
        row = rows.get(c["id"])
        if row is None:
            continue
        passed = grade_case(c, row)
        if passed is None:
            continue
        turns = row["turns"]
        usage = [u for t in turns for u in t.get("usage", [])]
        cost, cost_frames = cost_of(usage)
        after = [after_content(t) for t in turns if after_content(t) is not None]
        results.append(
            dict(
                id=c["id"],
                sceneCode=c["sceneCode"],
                sceneName=c["sceneName"],
                datasetType=c["datasetType"],
                primaryMetric=PRIMARY_METRIC[c["datasetType"]],
                status="pass" if passed else "fail",
                error="",
                cost=dict(
                    model_calls=sum(len(t.get("roles", [])) for t in turns),
                    tool_calls=None,
                    total_tokens=sum(u.get("total_tokens", 0) for u in usage),
                    recorded_cny=float(cost),
                    cost_frames=cost_frames,
                    usage_frames=len(usage),
                ),
                latency=dict(
                    ttft_ms=[t["ttft"] for t in turns if t.get("ttft") is not None],
                    message_end_ms=[t["message_end_ms"] for t in turns if "message_end_ms" in t],
                    after_content_ms=after,
                ),
            )
        )

    def aggregate(rows_):
        total = len(rows_)
        passed = sum(r["status"] == "pass" for r in rows_)
        ttft = [v for r in rows_ for v in r["latency"]["ttft_ms"]]
        end = [v for r in rows_ for v in r["latency"]["message_end_ms"]]
        after = [v for r in rows_ for v in r["latency"]["after_content_ms"]]
        calls = sum(r["cost"]["model_calls"] for r in rows_)
        tokens = sum(r["cost"]["total_tokens"] for r in rows_)
        cny = sum(r["cost"]["recorded_cny"] for r in rows_)
        turns = sum(len(r["latency"]["ttft_ms"]) for r in rows_)
        return dict(
            cases=total,
            passed=passed,
            passRate=round(passed / total, 4) if total else None,
            errors=sum(bool(r["error"]) for r in rows_),
            quality={},
            cost=dict(
                model_calls=calls,
                avg_model_calls_per_turn=round(calls / turns, 2) if turns else None,
                total_tokens=tokens,
                recorded_cny=round(cny, 5),
            ),
            performance=dict(
                ttft_ms=dict(n=len(ttft), mean=round(statistics.mean(ttft)) if ttft else None, p95=p95(ttft) if ttft else None),
                message_end_ms=dict(n=len(end), mean=round(statistics.mean(end)) if end else None, p95=p95(end) if end else None),
                after_content_ms=dict(n=len(after), mean=round(statistics.mean(after)) if after else None, p95=p95(after) if after else None),
            ),
        )

    by_type = {}
    for r in results:
        by_type.setdefault(r["datasetType"], []).append(r)
    summary = dict(
        bench_run=bench_run,
        overall=aggregate(results),
        by_dataset={k: aggregate(v) for k, v in by_type.items()},
        by_scene={},
        module_metrics={"status": "pending", "note": "路由/意图/工具等模块级指标待接入 Trace（需要 MySQL）"},
    )
    for r in results:
        summary["by_scene"].setdefault(r["sceneCode"], []).append(r)
    summary["by_scene"] = {k: aggregate(v) for k, v in summary["by_scene"].items()}

    out = EVAL_ROOT / "runs" / f"eval-{bench_run}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), "utf8"
    )
    (out / "report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
    )
    (out / "report.md").write_text(render_markdown(summary), "utf8")
    return summary, out


def render_markdown(s):
    o = s["overall"]
    lines = [
        f"# 统一评测报告 · {s['bench_run']}",
        "",
        f"来源运行：`.local/bench/runs/{s['bench_run']}/final.jsonl`；通过判定复用 `shopping.grade`（与旧 `report.py` 口径一致）。",
        "",
        "## 质量",
        "",
        "| 数据集 | 用例 | 通过 | 通过率（主指标） | 主指标 |",
        "|---|---:|---:|---:|---|",
    ]
    for name, agg in s["by_dataset"].items():
        lines.append(
            f"| {name} | {agg['cases']} | {agg['passed']} | {agg['passRate']:.1%} | {PRIMARY_METRIC[name]} |"
        )
    lines += ["", "场景通过率：", ""]
    for name, agg in s["by_scene"].items():
        lines.append(f"- {name}：{agg['passed']}/{agg['cases']}（{agg['passRate']:.1%}）")
    lines += [
        "",
        "## 成本",
        "",
        f"- 模型调用：{o['cost']['model_calls']} 次（平均每轮 {o['cost']['avg_model_calls_per_turn']} 次）",
        f"- Token：{o['cost']['total_tokens']}；记录费用：{o['cost']['recorded_cny']} 元",
        "",
        "## 性能",
        "",
        "| 指标 | 样本 | 均值 ms | P95 ms |",
        "|---|---:|---:|---:|",
    ]
    for key, label in (
        ("ttft_ms", "首正文等待 ttft"),
        ("message_end_ms", "整轮结束 message_end"),
        ("after_content_ms", "正文结束→message_end"),
    ):
        v = o["performance"][key]
        lines.append(f"| {label} | {v['n']} | {v['mean']} | {v['p95']} |")
    lines += [
        "",
        "## 模块级指标",
        "",
        f"待接入：{s['module_metrics']['note']}",
        "",
        "## 局限",
        "",
        "- 本次只覆盖 `parallel-tail-on` 运行中的 30 条（20 基础技能 + 10 多轮）；其余用例（应答/图片/无库存/意图/知识/故障注入）待 runner 接入。",
        "- 成本中的 `recorded_cny` 只统计返回了费用字段的调用。",
    ]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench-run", default="parallel-tail-on")
    args = ap.parse_args()
    summary, out = evaluate(args.bench_run)
    print(json.dumps(dict(overall=summary["overall"], out=str(out)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
