"""统一评测：从评测运行结果生成多指标报告（质量/成本/性能）。

- 通过判定复用 scripts.bench.shopping.grade（与旧 report.py 口径一致）
- 模块级指标从 agent_trace_events 读取：路由 / 意图 / 工具调用（路由错时下游指标 skipped）
- 用法：
    python -X utf8 -m scripts.eval.report --bench-run parallel-tail-on
    python -X utf8 -m scripts.eval.report --run-dir <任意含 final.jsonl 的目录>
"""

import argparse
import json
import os
import statistics
from decimal import Decimal
from pathlib import Path

from scripts.eval import graders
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


def evaluate(run_dir, label=None):
    run_dir = Path(run_dir)
    if not run_dir.exists():
        run_dir = RUNS / str(run_dir)
    rows = {r["id"]: r for r in read_jsonl(run_dir / "final.jsonl")}
    cases = []
    for name in (
        "basic_skill",
        "multi_turn",
        "abnormal_input",
        "multi_intent",
        "ambiguous_intent",
        "long_dialogue",
        "instruction_following",
        "tool_call",
    ):
        path = EVAL_ROOT / "datasets" / f"{name}.jsonl"
        if path.exists():
            cases.extend(read_jsonl(path))
    cases = [c for c in cases if c["id"] in rows]

    run_ids = [
        t.get("run_id") for c in cases for t in rows[c["id"]]["turns"] if t.get("run_id")
    ]
    os.environ.setdefault("SHOP_DB", "xzxg_bench_v1")
    trace_status = "ok"
    try:
        trace = graders.fetch_trace(run_ids)
    except Exception as exc:  # 数据库不可用时降级，只出端到端指标
        trace = {}
        trace_status = f"unavailable: {type(exc).__name__}"

    results = []
    for c in cases:
        row = rows[c["id"]]
        graded = graders.grade_case(c, row, trace)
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
                status=graded["primary"]["status"],
                error="",
                diagnostics=graded["diagnostics"],
                skipped=graded["skipped"],
                durations=graded.get("durations", {}),
                tool_calls=graded.get("tool_calls", 0),
                cost=dict(
                    model_calls=sum(len(t.get("roles", [])) for t in turns),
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

    def module_stats(rows_):
        def count(key, wanted):
            return sum(1 for r in rows_ if r["diagnostics"][key].get("status") == wanted)

        route_ok, route_fail = count("route", "ok"), count("route", "fail")
        intent_ok, intent_fail = count("intent", "ok"), count("intent", "fail")
        tool_ok, tool_fail = count("tools", "ok"), count("tools", "fail")
        param_ok, param_fail = count("params", "ok"), count("params", "fail")
        calls = sum(
            r["diagnostics"]["tools"].get("calls", 0)
            for r in rows_
            if r["diagnostics"]["tools"].get("status") in ("ok", "fail")
        )
        ok_calls = sum(
            r["diagnostics"]["tools"].get("ok_calls", 0)
            for r in rows_
            if r["diagnostics"]["tools"].get("status") in ("ok", "fail")
        )
        return dict(
            route_decision_accuracy=dict(
                applicable=route_ok + route_fail,
                correct=route_ok,
                rate=round(route_ok / (route_ok + route_fail), 4) if route_ok + route_fail else None,
            ),
            intent_accuracy=dict(
                applicable=intent_ok + intent_fail,
                correct=intent_ok,
                rate=round(intent_ok / (intent_ok + intent_fail), 4) if intent_ok + intent_fail else None,
                skipped=count("intent", "skipped"),
            ),
            tool_decision_accuracy=dict(
                applicable=tool_ok + tool_fail,
                correct=tool_ok,
                rate=round(tool_ok / (tool_ok + tool_fail), 4) if tool_ok + tool_fail else None,
                skipped=count("tools", "skipped"),
            ),
            tool_call_success_rate=dict(
                calls=calls,
                ok_calls=ok_calls,
                rate=round(ok_calls / calls, 4) if calls else None,
            ),
            parameter_mapping_accuracy=dict(
                applicable=param_ok + param_fail,
                correct=param_ok,
                rate=round(param_ok / (param_ok + param_fail), 4) if param_ok + param_fail else None,
            ),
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
        tool_calls = sum(r.get("tool_calls", 0) for r in rows_)
        turns = sum(len(r["latency"]["ttft_ms"]) for r in rows_)
        planner_ms = [r.get("durations", {}).get("planner_ms", 0) for r in rows_]
        tools_ms = [r.get("durations", {}).get("tools_ms", 0) for r in rows_]
        return dict(
            cases=total,
            passed=passed,
            passRate=round(passed / total, 4) if total else None,
            errors=sum(bool(r["error"]) for r in rows_),
            module=module_stats(rows_),
            cost=dict(
                model_calls=calls,
                avg_model_calls_per_turn=round(calls / turns, 2) if turns else None,
                tool_calls=tool_calls,
                avg_tool_calls_per_turn=round(tool_calls / turns, 2) if turns else None,
                total_tokens=tokens,
                recorded_cny=round(cny, 5),
            ),
            performance=dict(
                ttft_ms=dict(n=len(ttft), mean=round(statistics.mean(ttft)) if ttft else None, p95=p95(ttft) if ttft else None),
                message_end_ms=dict(n=len(end), mean=round(statistics.mean(end)) if end else None, p95=p95(end) if end else None),
                after_content_ms=dict(n=len(after), mean=round(statistics.mean(after)) if after else None, p95=p95(after) if after else None),
                planner_ms=dict(n=len(planner_ms), mean=round(statistics.mean(planner_ms), 1) if planner_ms else None, p95=round(p95(planner_ms), 1) if planner_ms else None),
                tools_ms=dict(n=len(tools_ms), mean=round(statistics.mean(tools_ms), 1) if tools_ms else None, p95=round(p95(tools_ms), 1) if tools_ms else None),
            ),
        )

    by_type, by_scene = {}, {}
    for r in results:
        by_type.setdefault(r["datasetType"], []).append(r)
        by_scene.setdefault(r["sceneCode"], []).append(r)
    summary = dict(
        run=str(run_dir),
        label=label or f"eval-{run_dir.name}",
        trace_status=trace_status,
        overall=aggregate(results),
        by_dataset={k: aggregate(v) for k, v in by_type.items()},
        by_scene={k: aggregate(v) for k, v in by_scene.items()},
        failed=[r["id"] for r in results if r["status"] != "pass"],
    )

    out = EVAL_ROOT / "runs" / summary["label"]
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
    m = o["module"]
    lines = [
        f"# 统一评测报告 · {s['label']}",
        "",
        f"来源：`{s['run']}/final.jsonl`；Trace 状态：`{s['trace_status']}`；通过判定复用 `shopping.grade`。",
        "",
        "## 质量（主指标）",
        "",
        "| 数据集 | 用例 | 通过 | 通过率 | 主指标 |",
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
        "## 模块级诊断指标",
        "",
        "| 指标 | 适用用例 | 正确 | 比率 | 跳过（路由不匹配） |",
        "|---|---:|---:|---:|---:|",
        f"| 路由决策准确率 | {m['route_decision_accuracy']['applicable']} | {m['route_decision_accuracy']['correct']} | {fmt(m['route_decision_accuracy']['rate'])} | 0 |",
        f"| 意图识别准确率 | {m['intent_accuracy']['applicable']} | {m['intent_accuracy']['correct']} | {fmt(m['intent_accuracy']['rate'])} | {m['intent_accuracy']['skipped']} |",
        f"| 工具决策准确率 | {m['tool_decision_accuracy']['applicable']} | {m['tool_decision_accuracy']['correct']} | {fmt(m['tool_decision_accuracy']['rate'])} | {m['tool_decision_accuracy']['skipped']} |",
        f"| 工具调用成功率 | {m['tool_call_success_rate']['calls']} 次调用 | {m['tool_call_success_rate']['ok_calls']} | {fmt(m['tool_call_success_rate']['rate'])} | - |",
        f"| 参数映射准确率 | {m['parameter_mapping_accuracy']['applicable']} | {m['parameter_mapping_accuracy']['correct']} | {fmt(m['parameter_mapping_accuracy']['rate'])} | - |",
        "",
        "> 口径：路由不匹配时，意图/工具指标标 skipped，不计入分子分母，只在路由准确率里扣分；没填写的预期项不进入分母。",
        "",
        "## 成本",
        "",
        f"- 模型调用：{o['cost']['model_calls']} 次（平均每轮 {o['cost']['avg_model_calls_per_turn']} 次）",
        f"- 工具调用：{o['cost'].get('tool_calls', 0)} 次（平均每轮 {o['cost'].get('avg_tool_calls_per_turn')} 次）",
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
        ("planner_ms", "模块耗时·规划/路由"),
        ("tools_ms", "模块耗时·工具调用"),
    ):
        v = o["performance"][key]
        lines.append(f"| {label} | {v['n']} | {v['mean']} | {v['p95']} |")
    lines += [
        "",
        "## 失败用例",
        "",
        "、".join(s["failed"]) if s["failed"] else "无",
        "",
        "## 局限",
        "",
        "- 当前只覆盖 `basic_skill` / `multi_turn` 中购物任务与多轮加购的 30 条；其余数据集（意图/知识/检索/故障注入/无库存/应答）待 runner 接入。",
        "- 工具调用成功率按期望工具的调用次数统计；路由错误时下游指标已跳过。",
        "- 成本 `recorded_cny` 只统计返回了费用字段的调用。",
    ]
    return "\n".join(lines) + "\n"


def fmt(v):
    return "-" if v is None else f"{v:.1%}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench-run", default=None)
    ap.add_argument("--run-dir", default=None)
    args = ap.parse_args()
    if args.run_dir:
        summary, out = evaluate(args.run_dir)
    else:
        summary, out = evaluate(RUNS / (args.bench_run or "parallel-tail-on"))
    print(json.dumps(dict(overall=summary["overall"], trace_status=summary["trace_status"], out=str(out)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
