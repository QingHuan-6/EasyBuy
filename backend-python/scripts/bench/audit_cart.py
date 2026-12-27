"""只读审计三组评测中的首次 ReAct 输入及实际工具路径，无模型调用。"""

import hashlib
import json
import os

from app.store.mysql import db

from .build import HOME, read


def audit():
    os.environ["SHOP_DB"] = "xzxg_bench_v1"
    root = HOME / "runs/qwen4-protocol-v2"
    rows = []
    with db() as d:
        for version in ["baseline", "runs/qwen4-dmx-json-v1", "runs/qwen4-protocol-v2"]:
            for r in sorted(
                read(HOME / version / "final.jsonl"), key=lambda r: r["id"]
            ):
                if not r["id"].startswith("cart-"):
                    continue
                t = r["turns"][0]
                events = d.all(
                    "select stage,event_type,status,metadata_json from agent_trace_events where run_id=%s order by trace_event_id",
                    t["run_id"],
                )
                steps = [
                    json.loads(x["metadata_json"])
                    for x in events
                    if x["stage"].startswith("react.step.")
                ]
                first = steps[0]
                messages = first["messages"]
                raw = first["raw_output"]
                after = raw.partition("</final>")[2]
                tools = [
                    (x["event_type"], x["status"])
                    for x in events
                    if x["stage"] == "tools"
                ]
                assert messages[-1]["content"] == t["query"]
                rows.append(
                    dict(
                        version=version,
                        case=r["id"],
                        passed=r["passed"],
                        query=t["query"],
                        intent=first["intent"],
                        hash=hashlib.sha256(
                            json.dumps(
                                messages, ensure_ascii=False, sort_keys=True
                            ).encode()
                        ).hexdigest(),
                        first_output=raw,
                        steps=len(steps),
                        tools=tools,
                        cart=t["cart"],
                        run_id=t["run_id"],
                    )
                )
                if version.endswith("v2"):
                    print(r["id"], tools, repr(raw) if not tools else "", repr(after))
    assert len(rows) == 30
    print(
        "distinct inputs by case",
        [
            len({x["hash"] for x in rows if x["case"] == i})
            for i in sorted({x["case"] for x in rows})
        ],
    )
    (root / "cart_audit.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
    )
    (root / "cart_prompt.txt").write_text(messages[0]["content"], encoding="utf8")


if __name__ == "__main__":
    audit()
