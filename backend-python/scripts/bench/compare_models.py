"""只读比较固定购物任务的两套结果，按 ID 配对，保留工具协议错误证据。"""

import json
from collections import Counter
from statistics import mean

from .build import HOME, read
from .report import usage


def inspect(root):
    rows = {r["id"]: r for r in read(root / "final.jsonl")}
    turns = [t for r in rows.values() for t in r["turns"]]
    events = list(read(root / "events.jsonl"))
    assert {t["run_id"] for t in turns} == {x["run"] for x in events}
    assert len(rows) == 30
    tools = [x for x in events if x["stage"] == "tools"]
    invalid = [x for x in tools if x["event_type"] == "invalid_protocol"]
    result = dict(
        invalid_protocol=len(invalid),
        affected_tasks=sorted(set(x["case"] for x in invalid)),
        tool_counts=Counter(x["event_type"] for x in tools),
        mean_calls=round(mean(len(t["roles"]) for t in turns), 2),
        failed_tools_by_task={
            k: [x["event_type"] for x in tools if x["case"] == k]
            for k, v in rows.items()
            if not v["passed"]
        },
        run_errors=Counter(
            x["error"] for x in events if x["stage"] == "run" and x["error"]
        ),
        usage=usage(turns),
    )
    return {k for k, v in rows.items() if v["passed"]}, result


if __name__ == "__main__":
    old = HOME / "baseline"
    new = HOME / "runs/qwen4-dmx-json-v1"
    assert json.loads((old / "tasks.json").read_bytes()) == json.loads(
        (new / "tasks.json").read_bytes()
    )
    a, deep = inspect(old)
    b, qwen = inspect(new)
    pilot = HOME / "runs/qwen4-dmx-v1/final.jsonl"
    comparison = dict(
        deepseek=deep, qwen=qwen, regressions=sorted(a - b), gains=sorted(b - a)
    )
    if pilot.exists():
        comparison["separate_pilot"] = usage(
            [t for r in read(pilot) for t in r["turns"]]
        )
    (new / "comparison.json").write_text(
        json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf8"
    )
    print(comparison)
