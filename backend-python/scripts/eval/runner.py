"""统一评测执行器（阶段 1/2）：实时运行用例并生成报告，或复用已有运行结果。

用法（backend-python 目录）：
  python -X utf8 -m scripts.eval.runner --from-run parallel-tail-on
  python -X utf8 -m scripts.eval.runner --live --dataset basic_skill --limit 3 --label live-basic-smoke
  python -X utf8 -m scripts.eval.runner --live --dataset phase2 --label live-phase2-01
"""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

from scripts.eval import report

ROOT = Path(__file__).resolve().parents[2]
EVAL_ROOT = ROOT.parent / "quality/agent_eval"
LIVE_KINDS = {"search", "multi", "cart"}
PHASE2 = ("abnormal_input", "multi_intent", "ambiguous_intent", "long_dialogue")


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def live_cases(dataset, limit):
    def load(name):
        return read_jsonl(EVAL_ROOT / "datasets" / f"{name}.jsonl")

    if dataset == "phase2":
        rows = []
        for name in PHASE2:
            rows.extend(load(name))
        # 记忆用例（multi_turn 中 kind=memory）依赖 100 件库的特定商品（玉兰油/薇诺娜），
        # 在 5000 件评测库上首轮检索不到商品，暂不随 phase2 实时运行；其验证见 memory/V2、PERSISTENCE 报告。
    elif dataset in PHASE2 or dataset == "instruction_following":
        rows = load(dataset)
    elif dataset == "knowledge_qa":
        all_rows = load("knowledge_qa")
        if limit:
            step = max(1, len(all_rows) // limit)
            return all_rows[::step][:limit]
        return all_rows
    elif dataset == "multi_turn":
        rows = [
            c
            for c in load("multi_turn")
            if (c.get("meta") or {}).get("kind") == "memory"
            and (c.get("expected") or {}).get("contains")
        ]
    else:
        rows = [
            c
            for c in load(dataset)
            if (c.get("meta") or {}).get("kind") in LIVE_KINDS
            and (c.get("meta") or {}).get("legacy")
        ]
    return rows[:limit] if limit else rows


def _state(aid):
    from app.store.mysql import db

    with db() as d:
        cart = {
            r["product_id"]: [r["quantity"], int(r["selected"])]
            for r in d.all(
                "select product_id,quantity,selected from cart_items where account_id=%s",
                aid,
            )
        }
        orders = d.one(
            "select count(*) n from orders where account_id=%s", aid
        )["n"]
    return cart, orders


async def run_chat_case(case):
    """通用对话执行：单轮或多轮，共享 session，记录与旧 run.py 同口径的字段。"""
    from app.conversation.sessions import sessions
    from app.conversation.streaming import stream
    from app.core.values import uid
    from app.store.mysql import db
    from scripts.bench.run import Meter

    aid = uid("eval")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="统一评测",
            role="user",
        )
        for pid in (case.get("meta") or {}).get("initial") or []:
            d.insert(
                "cart_items",
                cart_item_id=uid("ci"),
                account_id=aid,
                product_id=pid,
                sku_id="sku_" + pid,
                quantity=1,
                selected=1,
            )
    sid = sessions(aid, "", "POST", {}, {})["session_id"]
    chain = case.get("conversationChain") or [
        dict(turnNumber=1, userInput=case["userInput"])
    ]
    turns, orders = [], 0
    for turn in chain:
        model = Meter()
        t0 = time.monotonic()
        item = dict(
            query=turn["userInput"],
            cards=[],
            text="",
            ttft=None,
            error="",
            usage=model.usage,
            roles=model.roles,
        )
        frames = await stream(
            dict(account_id=aid, role="user", status="active"),
            sid,
            dict(content=turn["userInput"]),
            model,
        )
        async for frame in frames:
            e = json.loads(frame.split("data: ", 1)[1])
            elapsed_ms = round((time.monotonic() - t0) * 1000)
            if e.get("run_id"):
                item["run_id"] = e["run_id"]
            if e["type"] == "message_end":
                item["message_end_ms"] = elapsed_ms
            if e["type"] == "error":
                item["error"] = e.get("code", "error")
            if e["type"] == "text_delta" and (e.get("delta") or "").strip():
                if item["ttft"] is None:
                    item["ttft"] = elapsed_ms
                item["last_content_ms"] = elapsed_ms
                item["text"] += e["delta"]
            part = e.get("part") or e.get("block") or {}
            if part.get("type") == "product_card":
                card = part["product"]
                item["cards"].append(
                    card.get("productId") or card.get("product_id")
                )
        item["ms"] = round((time.monotonic() - t0) * 1000)
        item["cart"], orders = _state(aid)
        turns.append(item)
        if item["error"]:
            break
    return dict(id=case["id"], turns=turns, orders=orders)


async def run_live(dataset, limit, label, concurrency=3):
    import httpx

    from scripts.bench.run import Meter, run

    if dataset == "knowledge_qa":
        # FAQ100 按 100 件演示库构建（992 条知识片段），使用 xzxg_python_test + 19532 向量服务
        os.environ["SHOP_DB"] = "xzxg_python_test"
    else:
        os.environ.setdefault("SHOP_DB", "xzxg_bench_v1")
        from scripts.bench.baseline import setup

        setup()
    if not Meter().enabled:
        raise RuntimeError("缺少模型配置：需要 SHOP_LLM_PROVIDER=dmxapi 与 DMXAPI_API_KEY")
    Meter.calls = -1000  # 放宽旧评测的单进程调用上限，跨数据集运行
    cases = live_cases(dataset, limit)
    if not cases:
        raise RuntimeError(f"{dataset} 没有可实时运行的用例")
    out_dir = EVAL_ROOT / "runs" / label
    out_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(concurrency)

    async def one(c):
        legacy = (c.get("meta") or {}).get("legacy")
        use_legacy = legacy and (c.get("meta") or {}).get("kind") in LIVE_KINDS
        async with sem:
            for attempt in range(3):
                try:
                    fn = run(legacy) if use_legacy else run_chat_case(c)
                    return await asyncio.wait_for(fn, timeout=120)
                except (asyncio.TimeoutError, OSError, httpx.HTTPError) as exc:
                    if attempt == 2:
                        return dict(
                            id=c["id"], turns=[], orders=0,
                            error=type(exc).__name__,
                        )
                    await asyncio.sleep(2)

    started = time.monotonic()
    rows = await asyncio.gather(*(one(c) for c in cases))
    (out_dir / "final.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf8"
    )
    if dataset == "knowledge_qa":
        # 知识问答的完成度/忠实性由 Judge 评，规则主指标不适用，跳过规则报告
        summary = dict(
            run=str(out_dir), label=label, trace_status="judge",
            overall=dict(cases=len(rows)),
        )
        (out_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
        )
        return summary, out_dir
    summary, out = report.evaluate(out_dir, label=label)
    summary["elapsed_s"] = round(time.monotonic() - started, 1)
    (out / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    return summary, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-run", default=None, help="已有评测运行目录名（.local/bench/runs/<name>）")
    ap.add_argument("--live", action="store_true", help="实时运行数据集")
    ap.add_argument("--dataset", default="basic_skill")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--label", default=None)
    ap.add_argument("--concurrency", type=int, default=3)
    args = ap.parse_args()
    if args.from_run:
        summary, out = report.evaluate(args.from_run)
    elif args.live:
        label = args.label or f"live-{args.dataset}-{time.strftime('%m%d-%H%M%S')}"
        summary, out = asyncio.run(
            run_live(args.dataset, args.limit, label, args.concurrency)
        )
    else:
        raise SystemExit("需要 --from-run 或 --live")
    print(json.dumps(dict(overall=summary["overall"], trace_status=summary["trace_status"], out=str(out)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
