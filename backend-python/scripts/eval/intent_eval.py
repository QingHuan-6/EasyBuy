"""感知模块评测：意图识别（准确率 + 宏平均精确率/召回率）与降级触发准确率。

数据：quality/agent_eval/datasets/intent.jsonl（131 条：意图 101 + 非导购 30）。
用法：.\scripts\eval\run_intent.ps1 -Label eval-intent-01
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_ROOT = ROOT.parent / "quality/agent_eval"


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


async def evaluate(label, limit=0, concurrency=4):
    os.environ.setdefault("SHOP_ROUTING", "cases")
    os.environ.setdefault("SHOP_DB", "xzxg_bench_v1")
    from app.agent.intent import case_plan, classify
    from app.agent.prompts.loader import prompt_map
    from app.llm import Model

    model = Model()
    if not model.enabled:
        raise RuntimeError("缺少模型配置：需要 SHOP_LLM_PROVIDER=dmxapi 与 DMXAPI_API_KEY")
    prompts = await asyncio.to_thread(prompt_map)
    cases = read_jsonl(EVAL_ROOT / "datasets/intent.jsonl")
    if limit:
        cases = cases[:limit]
    sem = asyncio.Semaphore(concurrency)

    async def one(c):
        async with sem:
            exp_route = c["expected"]["route"]
            exp_intent = c["expected"]["intent"]
            row = dict(
                id=c["id"], group=(c.get("meta") or {}).get("group"),
                expected_route=exp_route, expected_intent=exp_intent,
                predicted_route="", predicted_intent="", error="",
            )
            try:
                plan = await case_plan(model, prompts, c["userInput"], [], [])
                if not plan:
                    plan = await classify(model, prompts, c["userInput"])
                row["predicted_route"] = plan["route"]
                row["predicted_intent"] = plan["intent"]
            except Exception as exc:
                import traceback

                row["error"] = f"{type(exc).__name__}: {exc}"
                row["trace"] = traceback.format_exc()[-1200:]
            return row

    results = await asyncio.gather(*(one(c) for c in cases))
    ok = [r for r in results if not r["error"]]
    n = len(results)
    route_ok = sum(r["predicted_route"] == r["expected_route"] for r in ok)
    intent_ok = sum(r["predicted_intent"] == r["expected_intent"] for r in ok)
    labels = sorted({r["expected_intent"] for r in results})
    per = {}
    for lab in labels:
        support = sum(r["expected_intent"] == lab for r in results)
        predicted = sum(r["predicted_intent"] == lab for r in ok)
        tp = sum(r["expected_intent"] == lab and r["predicted_intent"] == lab for r in ok)
        per[lab] = dict(
            support=support,
            precision=round(tp / predicted, 4) if predicted else None,
            recall=round(tp / support, 4) if support else None,
        )
    macro_p = [v["precision"] for v in per.values() if v["precision"] is not None]
    macro_r = [v["recall"] for v in per.values() if v["recall"] is not None]
    out_of_scope = [r for r in results if r["expected_intent"] in {"chitchat", "unsupported"}]
    fallback_ok = sum(
        r["predicted_route"] == "non_guide"
        and r["predicted_intent"] in {"chitchat", "unsupported"}
        for r in out_of_scope
    )
    summary = dict(
        label=label,
        cases=n,
        errors=sum(bool(r["error"]) for r in results),
        intent_accuracy=round(intent_ok / len(ok), 4) if ok else None,
        route_accuracy=round(route_ok / len(ok), 4) if ok else None,
        macro_precision=round(sum(macro_p) / len(macro_p), 4) if macro_p else None,
        macro_recall=round(sum(macro_r) / len(macro_r), 4) if macro_r else None,
        fallback_trigger=dict(
            n=len(out_of_scope),
            correct=fallback_ok,
            rate=round(fallback_ok / len(out_of_scope), 4) if out_of_scope else None,
        ),
        per_intent=per,
    )
    out = EVAL_ROOT / "runs" / label
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), "utf8"
    )
    (out / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="eval-intent-01")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()
    summary = asyncio.run(evaluate(args.label, args.limit, args.concurrency))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
