"""仅核对首次评测的原始决策，避免覆盖全量成绩。定向端到端复测另存。"""

import asyncio
import json
import os

from app.agent.case_router.planner import validate_decision
from app.core.settings import defaults
from app.llm.client import parse

from .baseline import REPORT, setup
from .build import HOME, read
from .full_route_report import expected
from .retry_network import network
from .run import Meter, run
from .shopping import tasks

SOURCE = HOME / "runs/route-full-cases-01"


def replay():
    policy = json.loads(
        defaults["prompts"]["agent.prompt.intent_tool_policy"]["content"]
    )
    cases = {c["id"]: c for c in tasks()}
    rows = json.loads((SOURCE / "decisions.json").read_bytes())
    assert {(r["id"], r["turn"]) for r in rows} == {
        (k, i) for k, c in cases.items() for i in range(len(c["turns"]))
    }
    hits = 0
    for r in rows:
        i = r["turn"]
        c = cases[r["id"]]
        assert r["query"] == c["turns"][i]
        raw = parse(r["output"])
        d = validate_decision(raw, policy, i)
        hits += d.intent == expected(c, i)
        if d.intent != raw["intent"] or isinstance(
            raw["slots"].get("constraints"), list
        ):
            print(c["id"], d)
    print("offline", hits, len(rows))


async def probe():
    assert (
        REPORT.name == "route-check-cases-01" and os.getenv("SHOP_ROUTING") == "cases"
    )
    assert Meter().enabled and Meter().name == "qwen3.8-flash"
    setup()
    log = REPORT / "attempts.jsonl"
    old = list(read(log)) if log.exists() else []
    for c in tasks():
        if c["id"] not in {"search-05", "search-08"}:
            continue
        previous = [r for r in old if r["id"] == c["id"]]
        for _ in range(len(previous), 4):
            if previous and not network(previous[-1]):
                break
            row = await run(c)
            previous.append(row)
            with log.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            print(row["id"], row["passed"], row["turns"][0]["roles"], flush=True)
    from .baseline import db

    with db() as d:
        for r in read(log):
            for event in d.all(
                "select event_type,metadata_json from agent_trace_events where run_id=%s and event_type in ('selected','fallback','context','normalized')",
                r["turns"][0]["run_id"],
            ):
                meta = json.loads(event["metadata_json"])
                print(
                    r["id"], event["event_type"], meta.get("intent"), meta.get("slots")
                )


if __name__ == "__main__":
    replay()
    if REPORT.name == "route-check-cases-01":
        asyncio.run(probe())
