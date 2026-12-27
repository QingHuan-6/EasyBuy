"""只读取已有路由实验，分开统计前台检索与尾部摘要。"""

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from app.agent.memory import resolve_ids

RUN = Path(__file__).resolve().parents[2] / ".local/bench/runs/route-full-cases-01"


def lines(name):
    return [json.loads(s) for s in (RUN / name).read_text("utf8").splitlines()]


def paired():
    events = defaultdict(list)
    for e in lines("events.jsonl"):
        events[e["run"]].append(e)
    for row in lines("final.jsonl"):
        if len(row["turns"]) != 2:
            continue
        first, t = row["turns"]
        es = events[t["run_id"]]
        h = [
            dict(
                record_id=first["run_id"],
                user_query=first["query"],
                final_answer=first["text"],
                product_ids=first["cards"],
            )
        ]
        slots = next(x["meta"]["slots"] for x in es if x["event_type"] == "context")
        applied = next(
            x["meta"]["referenced_product_ids"]
            for x in es
            if x["event_type"] == "applied"
        )
        yield row["id"], t["query"], h, slots, applied, t["cart"]


def report():
    tasks = lines("final.jsonl")
    turns = [t for x in tasks for t in x["turns"]]
    runs = {t["run_id"] for t in turns}
    assert len(tasks) == 30 and len(runs) == len(turns) == 40
    events = [e for e in lines("events.jsonl") if e["run"] in runs]
    usage = [u for t in turns for u in t["usage"]]
    print(
        "usage entries",
        len(usage),
        "input tokens",
        sum(u["prompt_tokens"] for u in usage),
    )
    for stage in ["memory.retrieval", "memory.summary"]:
        times = [e["duration_ms"] for e in events if e["stage"] == stage]
        us = [u for u in usage if u["role"] == stage.replace(".", "_")]
        print(
            stage,
            len(times),
            "mean/median/max ms",
            mean(times),
            median(times),
            max(times),
            "usage",
            len(us),
            "input",
            sum(u["prompt_tokens"] for u in us),
        )
    pairs = list(paired())
    print(
        "second turns",
        len(pairs),
        "same IDs as rule and cart",
        sum(resolve_ids(q, h) == ids == list(cart) for _, q, h, _, ids, cart in pairs),
    )
    print(
        "mean second turn target ms",
        mean(t["target_cart_ms"] for x in tasks for t in x["turns"][1:]),
    )
    print(
        "candidate counts",
        [
            e["meta"]["candidate_count"]
            for e in events
            if e["stage"] == "memory.retrieval"
        ],
    )


if __name__ == "__main__":
    report()
