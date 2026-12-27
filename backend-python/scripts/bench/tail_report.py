"""配对比较 SHOP_PARALLEL_TAIL=0/1 两次 30 条任务评测的等待指标。不调用模型。"""

import json
import statistics

from .baseline import p95
from .build import HOME, read

RUNS = HOME / "runs"


def load(name):
    folder = RUNS / name
    rows = list(read(folder / "final.jsonl"))
    summary = json.loads((folder / "summary.json").read_text("utf8"))
    return {r["id"]: r for r in rows}, summary


def turns(rows):
    result = {}
    for tid, r in rows.items():
        for i, t in enumerate(r["turns"]):
            result[(tid, i)] = t
    return result


def cost(summary):
    u = summary["usage"]
    return dict(calls=u["calls"], usage_frames=u["usage_frames"],
                total_tokens=u["total_tokens"], recorded_cny=u["recorded_cny"])


def after_content(turn):
    if "message_end_ms" in turn and "last_content_ms" in turn:
        return turn["message_end_ms"] - turn["last_content_ms"]
    return None


def pairs_for(a, b, key):
    pairs = []
    for k in a:
        x = after_content(a[k]) if key == "after_content_ms" else a[k].get(key)
        y = after_content(b[k]) if key == "after_content_ms" else b[k].get(key)
        if x is None or y is None:
            continue
        pairs.append((x, y))
    return pairs


def stats(pairs):
    dx = [x - y for x, y in pairs]
    return dict(
        n=len(pairs),
        off_mean=round(statistics.mean(x for x, _ in pairs), 1),
        on_mean=round(statistics.mean(y for _, y in pairs), 1),
        off_p95=round(p95([x for x, _ in pairs]), 1),
        on_p95=round(p95([y for _, y in pairs]), 1),
        paired_saved_mean=round(statistics.mean(dx), 1),
        paired_saved_median=round(statistics.median(dx), 1),
        faster=sum(d > 0 for d in dx),
        slower=sum(d < 0 for d in dx),
        same=sum(d == 0 for d in dx),
    )


def main():
    off, off_s = load("parallel-tail-off")
    on, on_s = load("parallel-tail-on")
    assert off.keys() == on.keys()
    a, b = turns(off), turns(on)
    assert a.keys() == b.keys()
    metrics = {}
    for key in ("after_content_ms", "ttft", "last_content_ms", "message_end_ms", "ms"):
        pairs = pairs_for(a, b, key)
        if pairs:
            metrics[key] = stats(pairs)
    guide = [k for k in a if "followups" in a[k]["roles"]]
    other = [k for k in a if k not in guide]
    result = dict(
        off=dict(passed=off_s["passed"], turns=off_s["turns"], errors=off_s["errors"],
                 failed=off_s["failed"], usage=cost(off_s)),
        on=dict(passed=on_s["passed"], turns=on_s["turns"], errors=on_s["errors"],
                failed=on_s["failed"], usage=cost(on_s)),
        metrics=metrics,
        after_content_by_group=dict(
            with_followups=stats(
                pairs_for({k: a[k] for k in guide}, {k: b[k] for k in guide}, "after_content_ms")
            ),
            without_followups=stats(
                pairs_for({k: a[k] for k in other}, {k: b[k] for k in other}, "after_content_ms")
            ),
        ),
    )
    path = RUNS / "parallel-tail-paired.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
