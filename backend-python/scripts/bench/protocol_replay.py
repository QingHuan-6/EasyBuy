"""只回放模型输出，不执行工具、不调用模型。"""

import asyncio
import json
import os
import sys
from collections import Counter

from app.agent.model import react_stream
from app.core.settings import defaults
from app.store.mysql import db

from .build import HOME, read

root = HOME / "runs/qwen4-dmx-json-v1"
cache = root / "react.jsonl"


def export():
    os.environ["SHOP_DB"] = "xzxg_bench_v1"
    with db() as d, cache.open("w", encoding="utf8") as f:
        for r in read(root / "final.jsonl"):
            for t in r["turns"]:
                for x in d.all(
                    "select stage,metadata_json from agent_trace_events where run_id=%s and event_type='llm_call' order by trace_event_id",
                    t["run_id"],
                ):
                    if x["stage"].startswith("react.step."):
                        m = json.loads(x["metadata_json"])
                        print(
                            json.dumps(
                                dict(
                                    case=r["id"],
                                    step=x["stage"],
                                    intent=m["intent"],
                                    raw=m["raw_output"],
                                ),
                                ensure_ascii=False,
                            ),
                            file=f,
                        )


async def replay():
    policies = json.loads(
        defaults["prompts"]["agent.prompt.intent_tool_policy"]["content"]
    )
    stats = Counter()
    with (root / "replay.jsonl").open("w", encoding="utf8") as f:
        for x in read(cache):
            p = policies[x["intent"]]
            allowed = set(p["tools"] + p.get("skills", [])) - set(p["disabled"])

            async def chunks():
                for i in range(0, len(x["raw"]), 7):
                    yield x["raw"][i : i + 7]

            old = [s async for s in react_stream(chunks())]
            meta = {}
            new = [s async for s in react_stream(chunks(), allowed=allowed, trace=meta)]

            def bad(a):
                return any(
                    isinstance(v, dict) and v.get("tool") == "invalid_protocol"
                    for v in a
                )

            result = (
                ("rejected" if bad(new) else "recovered")
                if bad(old)
                else ("unchanged" if old == new else "changed")
            )
            stats[result] += 1
            if result != "unchanged":
                print(
                    x["case"],
                    result,
                    meta.get("parse_mode"),
                    [v.get("tool") for v in new if isinstance(v, dict)],
                    x["raw"][:14],
                )
            print(
                json.dumps(dict(case=x["case"], step=x["step"], result=result, **meta)),
                file=f,
            )
    print(stats)
    assert (
        not stats["changed"]
        and stats["unchanged"] == 66
        and stats["rejected"] + stats["recovered"] == 21
    )


if __name__ == "__main__":
    if "--export" in sys.argv:
        export()
    asyncio.run(replay())
