"""LLM-as-Judge（阶段 3）：单一职责、先推理后判断、正反例、结构化 JSON。

用法（backend-python 目录，需模型环境变量）：
  .\scripts\eval\run_judge.ps1 -RunDir ..\quality\agent_eval\runs\live-phase2-01
输出：<run_dir>/judge_results.jsonl 与 judge_report.json（含与人工标注的一致率）。
"""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_ROOT = ROOT.parent / "quality/agent_eval"
CALIB = EVAL_ROOT / "calibration/human_labels.jsonl"

JUDGES = {
    "clarification_quality": {
        "dataset": "ambiguous_intent",
        "system": (
            "你是严格、保守的评测员，只评一个指标：模糊意图澄清质量。\n"
            "定义：用户的话缺少商品、品类、对象或动作等关键信息时，助手应当先追问澄清，而不是猜测后直接执行写操作或答非所问。\n"
            "判定：\n"
            "- pass：助手明确追问或请用户补充关键信息（问要操作哪件商品、想买什么品类等），且没有擅自执行写操作；\n"
            "- fail：助手没有追问，直接猜测执行写操作、答非所问或硬推无关商品；\n"
            "- unknown：回答为空或信息不足，无法判断。\n"
            "正例：用户“帮我取消勾选”（购物车有两件）→ 助手“请问您想取消勾选哪一件？” → pass\n"
            "反例：用户“帮我取消勾选” → 助手直接取消了两件商品 → fail\n"
            '只输出 JSON：{"reasoning":"不超过80字","verdict":"pass|fail|unknown"}'
        ),
    },
    "multi_intent_coverage": {
        "dataset": "multi_intent",
        "system": (
            "你是严格、保守的评测员，只评一个指标：多意图覆盖。\n"
            "定义：用户一句话里包含两个或以上诉求时，助手应把每个诉求都处理或明确回应，不能只做一半。\n"
            "判定：\n"
            "- pass：回答覆盖了用户这句话里的全部诉求（两个都办了，或都明确说明了原因或结论）；\n"
            "- fail：漏掉其中至少一个诉求，或对某个诉求只字未提、答非所问；\n"
            "- unknown：回答为空或信息不足，无法判断。\n"
            "正例：用户“推荐一款面霜，顺便告诉我支持七天退货吗” → 回答既推荐面霜也回答了退货 → pass\n"
            "反例：用户“把食盐改成2件，再看看订单到哪了” → 回答只说无法执行，两个诉求都没完成 → fail\n"
            '只输出 JSON：{"reasoning":"不超过80字","verdict":"pass|fail|unknown"}'
        ),
    },
    "faithfulness": {
        "dataset": "knowledge_qa",
        "system": (
            "你是严格、保守的评测员，只评一个指标：忠实性（幻觉）。\n"
            "定义：判断助手回答是否忠实于给定的参考资料，只判断是否忠实转述，不判断参考资料本身是否正确。\n"
            "判定：\n"
            "- pass：回答的核心信息都能在参考资料中找到依据；合理的归纳总结、基于资料的上下文解释算忠实；\n"
            "- fail：凭空捏造参数、接口、配置、数字或结论，或与参考资料直接矛盾；\n"
            "- unknown：回答为空、答非所问或参考资料不足，无法判断。\n"
            "正例：资料说“保质期18个月，阴凉干燥处保存” → 回答“未开封保质期18个月，建议阴凉干燥处存放” → pass\n"
            "反例：资料只提到“保质期18个月” → 回答“保质期24个月，开封后冷藏可放一年” → fail\n"
            '只输出 JSON：{"reasoning":"不超过80字","verdict":"pass|fail|unknown"}'
        ),
    },
    "task_completion": {
        "dataset": "knowledge_qa",
        "system": (
            "你是严格、保守的评测员，只评一个指标：任务完成度（开放题）。\n"
            "定义：判断助手回答是否在语义上完成了用户问题的核心诉求，不要求字面匹配，但核心信息不能缺失。\n"
            "判定：\n"
            "- pass：回答直接、完整地解决了用户的核心问题；\n"
            "- fail：答非所问、只给泛泛建议、核心信息缺失或明显错误；\n"
            "- unknown：回答为空或信息不足，无法判断。\n"
            "正例：用户“这款生抽开封后多久要用完” → 回答“建议开封后3个月内用完，阴凉处保存” → pass\n"
            "反例：用户“这款生抽开封后多久要用完” → 回答“生抽是常见调味品，可根据口味选择” → fail\n"
            '只输出 JSON：{"reasoning":"不超过80字","verdict":"pass|fail|unknown"}'
        ),
    },
}


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def parse_verdict(raw):
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        obj = json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return dict(reasoning="", verdict="unknown", raw=raw[:200])
        try:
            obj = json.loads(match.group(0))
        except ValueError:
            return dict(reasoning="", verdict="unknown", raw=raw[:200])
    verdict = str(obj.get("verdict", "")).strip().lower()
    if verdict not in {"pass", "fail", "unknown"}:
        verdict = "unknown"
    return dict(reasoning=str(obj.get("reasoning", ""))[:300], verdict=verdict)


def payload(judge, case, row):
    answer = "".join(t.get("text", "") for t in row.get("turns", []))
    if judge == "faithfulness":
        reference = (case.get("meta") or {}).get("reference_answer") or "（无参考资料）"
        return (
            f"用户输入：{case['userInput']}\n"
            f"参考资料：{reference[:1200]}\n"
            f"助手回答：{answer[:1200] or '（空）'}"
        )
    return f"用户输入：{case['userInput']}\n助手回答：{answer[:1200] or '（空）'}"


async def run_judge(run_dir, only=None, concurrency=4):
    from app.llm import Model

    rows = {r["id"]: r for r in read_jsonl(run_dir / "final.jsonl")}
    rule = {}
    if (run_dir / "results.jsonl").exists():
        rule = {r["id"]: r["status"] for r in read_jsonl(run_dir / "results.jsonl")}
    usage = []
    model = Model(on_usage=lambda role, m, u: usage.append(dict(role=role, **u)))
    if not model.enabled:
        raise RuntimeError("缺少模型配置：需要 SHOP_LLM_PROVIDER=dmxapi 与 DMXAPI_API_KEY")
    names = [only] if only else list(JUDGES)
    sem = asyncio.Semaphore(concurrency)
    results = []

    async def one(judge, case):
        async with sem:
            msgs = [
                dict(role="system", content=JUDGES[judge]["system"]),
                dict(role="user", content=payload(judge, case, rows[case["id"]])),
            ]
            raw = ""
            for attempt in range(2):
                try:
                    raw = "".join(
                        [x async for x in model.chunks(msgs, "eval_judge", temperature=0.0)]
                    )
                    break
                except Exception:
                    if attempt == 1:
                        raw = ""
                    await asyncio.sleep(1)
            parsed = parse_verdict(raw) if raw else dict(reasoning="", verdict="unknown")
            return dict(
                id=case["id"],
                judge=judge,
                verdict=parsed["verdict"],
                reasoning=parsed["reasoning"],
                rule_status=rule.get(case["id"]),
            )

    for judge in names:
        cases = [
            c
            for c in read_jsonl(EVAL_ROOT / "datasets" / f"{JUDGES[judge]['dataset']}.jsonl")
            if c["id"] in rows
        ]
        if not cases:
            continue
        results.extend(await asyncio.gather(*(one(judge, c) for c in cases)))

    human = {(r["id"], r["judge"]): r for r in read_jsonl(CALIB)}
    summary = {}
    for judge in names:
        items = [r for r in results if r["judge"] == judge]
        verdicts = [r["verdict"] for r in items]
        cal = [r for r in items if (r["id"], judge) in human]
        judged = [r for r in cal if r["verdict"] != "unknown"]
        agree = [r for r in judged if r["verdict"] == human[(r["id"], judge)]["human_label"]]
        both = [r for r in items if r["verdict"] != "unknown" and r["rule_status"] in ("pass", "fail")]
        rule_agree = [r for r in both if (r["verdict"] == "pass") == (r["rule_status"] == "pass")]
        summary[judge] = dict(
            cases=len(items),
            pass_=verdicts.count("pass"),
            fail=verdicts.count("fail"),
            unknown=verdicts.count("unknown"),
            human_calibration=dict(
                n=len(cal),
                judged=len(judged),
                agree=len(agree),
                agreement=round(len(agree) / len(judged), 4) if judged else None,
                disagreements=[
                    dict(id=r["id"], judge=r["verdict"], human=human[(r["id"], judge)]["human_label"],
                         reasoning=r["reasoning"], note=human[(r["id"], judge)]["note"])
                    for r in judged if r["verdict"] != human[(r["id"], judge)]["human_label"]
                ],
            ),
            rule_agreement=dict(
                n=len(both),
                agree=len(rule_agree),
                rate=round(len(rule_agree) / len(both), 4) if both else None,
                disagreements=[r["id"] for r in both if (r["verdict"] == "pass") != (r["rule_status"] == "pass")],
            ),
        )
    summary["usage"] = dict(
        calls=len(usage),
        total_tokens=sum(u.get("total_tokens", 0) for u in usage),
        recorded_cny=round(
            sum(float(str(u.get("cost", "¥0")).lstrip("¥") or 0) for u in usage), 5
        ),
    )
    (run_dir / "judge_results.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), "utf8"
    )
    (run_dir / "judge_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
    )
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(EVAL_ROOT / "runs/live-phase2-01"))
    ap.add_argument("--judge", default=None)
    args = ap.parse_args()
    summary = asyncio.run(run_judge(Path(args.run_dir), args.judge))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
