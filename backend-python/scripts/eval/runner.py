"""统一评测执行器（阶段 1）：实时运行购物类用例并生成报告，或复用已有运行结果。

用法（backend-python 目录）：
  python -X utf8 -m scripts.eval.runner --from-run parallel-tail-on
  python -X utf8 -m scripts.eval.runner --live --dataset basic_skill --limit 3 --label live-basic-smoke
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


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def live_cases(dataset, limit):
    rows = read_jsonl(EVAL_ROOT / "datasets" / f"{dataset}.jsonl")
    rows = [
        r
        for r in rows
        if (r.get("meta") or {}).get("kind") in LIVE_KINDS
        and (r.get("meta") or {}).get("legacy")
    ]
    return rows[:limit] if limit else rows


async def run_live(dataset, limit, label, concurrency=3):
    os.environ.setdefault("SHOP_DB", "xzxg_bench_v1")
    import httpx

    from scripts.bench.baseline import setup
    from scripts.bench.run import Meter, run

    setup()
    if not Meter().enabled:
        raise RuntimeError("缺少模型配置：需要 SHOP_LLM_PROVIDER=dmxapi 与 DMXAPI_API_KEY")
    cases = live_cases(dataset, limit)
    if not cases:
        raise RuntimeError(f"{dataset} 没有可实时运行的购物类用例")
    out_dir = EVAL_ROOT / "runs" / label
    out_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(concurrency)

    async def one(c):
        async with sem:
            for attempt in range(3):
                try:
                    r = await asyncio.wait_for(run(c["meta"]["legacy"]), timeout=120)
                    return r
                except (asyncio.TimeoutError, OSError, httpx.HTTPError) as exc:
                    if attempt == 2:
                        return dict(
                            id=c["id"], passed=False, turns=[], orders=0,
                            error=type(exc).__name__,
                        )
                    await asyncio.sleep(2)

    started = time.monotonic()
    rows = await asyncio.gather(*(one(c) for c in cases))
    (out_dir / "final.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf8"
    )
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
