"""按购物车动作比对原版和示例版。总分包含未改提示词的控制任务。"""

import json

from .build import HOME, read
from .compare_models import inspect


def inspect_cart(root):
    events = list(read(root / "events.jsonl"))
    cases = {}
    for r in read(root / "final.jsonl"):
        if not r["id"].startswith("cart-"):
            continue
        stream = [e for e in events if e["case"] == r["id"]]
        tools = [e for e in stream if e["stage"] == "tools"]
        cases[r["id"]] = dict(
            passed=r["passed"],
            first=tools[0]["event_type"] if tools else None,
            path=[[x["event_type"], x["status"]] for x in tools],
            answer=r["turns"][0]["text"],
            cart=r["turns"][0]["cart"],
        )
    assert len(cases) == 10
    return dict(
        first_get_cart=sum(c["first"] == "get_cart" for c in cases.values()),
        no_tool=sum(not c["path"] for c in cases.values()),
        passed=sum(c["passed"] for c in cases.values()),
        cases=cases,
    )


if __name__ == "__main__":
    old = HOME / "runs/qwen4-protocol-v2"
    new = HOME / "runs/qwen4-cart-p3"
    assert json.loads((old / "tasks.json").read_bytes()) == json.loads(
        (new / "tasks.json").read_bytes()
    )
    a, v1 = inspect(old)
    b, v2 = inspect(new)
    data = dict(
        p0=inspect_cart(old),
        p3=inspect_cart(new),
        gains=sorted(b - a),
        regressions=sorted(a - b),
        v2=v1,
        prompt=v2,
    )
    (new / "comparison.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )
    for g in ("p0", "p3"):
        print(g, {k: v for k, v in data[g].items() if k != "cases"})
    print(data["gains"], data["regressions"])
