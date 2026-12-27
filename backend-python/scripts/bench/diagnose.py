"""基于已存事件和逐阶段候选离线诊断，无网络调用。"""

import json
from collections import Counter
from statistics import mean, median

from app.agent.memory.references import resolve_ids
from app.agent.policy import authorized

from .baseline import REPORT, metrics, p95
from .build import OUT, read
from .shopping import tasks


def agent():
    records = list(read(REPORT / "final.jsonl"))
    cases = {x["id"]: x for x in tasks()}
    events = list(read(REPORT / "events.jsonl"))
    turns = [t for r in records for t in r["turns"]]
    calls = [x for x in events if x["event_type"] == "llm_call"]
    assert {x["run"] for x in events} == {t["run_id"] for t in turns}
    assert len(calls) == sum(len(t["roles"]) for t in turns)
    stats = {}
    for s in sorted({x["stage"] for x in calls}):
        xs = [x for x in calls if x["stage"] == s]
        times = [x["duration_ms"] for x in xs]
        stats[s] = dict(
            n=len(xs),
            mean_ms=round(mean(times)),
            median_ms=median(times),
            p95_ms=p95(times),
            cancelled=sum(x["error"] == "CancelledError" for x in xs),
        )

    def totals(t, prefixes):
        return sum(
            x["duration_ms"]
            for x in calls
            if x["run"] == t["run_id"] and x["stage"].startswith(prefixes)
        )

    route = [totals(t, "planner.") for t in turns]
    tail = [totals(t, ("memory.summary", "followups")) for t in turns]
    paired = []
    for r in records:
        if len(r["turns"]) != 2:
            continue
        first, last = r["turns"]
        ids = resolve_ids(
            last["query"],
            [
                dict(
                    product_ids=first["cards"],
                    user_query=first["query"],
                    final_answer=first["text"],
                )
            ],
        )
        target = first["cards"][cases[r["id"]]["pos"]]
        paired.append(
            dict(
                case=r["id"],
                correct=ids == [target],
                same=set(ids) == set(last["cart"]),
                summary_cancelled=any(
                    x["stage"] == "thinking.need_summary"
                    and x["run"] == last["run_id"]
                    and x["error"] == "CancelledError"
                    for x in calls
                ),
            )
        )
    q = cases["cart-10"]["turns"][0]
    tools = [x for x in events if x["stage"] == "tools"]
    return dict(
        trace=len(events),
        stages=stats,
        plan_mean=mean(route),
        plan_share=sum(route) / sum(t["ttft"] for t in turns),
        tail_mean=mean(tail),
        tail_share=sum(tail) / sum(t["ms"] for t in turns),
        pairs=paired,
        cart_authorized=[
            authorized("update_cart_item", s) for s in (q, q.replace("先不买了，", ""))
        ],
        tools=Counter(x["event_type"] for x in tools),
        failed_tools=sum(x["status"] == "failed" for x in tools),
        missing_usage=Counter(
            t
            for r in turns
            for t in (
                Counter(r["roles"]) - Counter(u["role"] for u in r["usage"])
            ).elements()
        ),
    )


def retrieval():
    control = {r["id"]: r["ids"] for r in read(REPORT / "vector_pool.jsonl")}
    rows = {x["id"]: x for x in read(REPORT / "stages.jsonl")}
    old = {x["id"]: x["ids"] for x in read(REPORT / "retrieval.jsonl")}
    assert len(rows) == len(old) == 150
    data = []
    for q in read(OUT / "text.jsonl"):
        r = rows[q["id"]]
        pos = {i for i, v in q["grades"].items() if v >= 2}
        union = set(r["vector"] + r["keyword"])
        pool = r["candidate"][:80]
        assert set(pool) <= union and set(r["final"]) <= set(r["ranked"])

        def cov(ids):
            return len(pos.intersection(ids)) / len(pos)

        d = dict(
            npos=len(pos),
            ceiling=min(len(pos), 5) / len(pos),
            keyword=cov(r["keyword"]),
            vector=cov(r["vector"]),
            union=cov(union),
            candidate=cov(r["candidate"]),
            pool=cov(pool),
            same=int(old[q["id"]] == r["final"]),
            vec_empty=int(not r["vector"]),
        )
        r["vector_bge"] = control[q["id"]]
        for k in ["candidate", "ranked", "final", "vector_bge"]:
            ids = r[k][:5]
            d.update({k + "_" + key: v for key, v in metrics(ids, q["grades"]).items()})
            d[k + "_size"] = len(ids)
            d[k + "_neg"] = sum(i in q["grades"] and i not in pos for i in ids)
        data.append((q, d))
    result = {}
    for s in ["dev", "test", "all"]:
        subset = [d for q, d in data if s == "all" or q["split"] == s]
        result[s] = {k: round(mean(d[k] for d in subset), 5) for k in subset[0]}
        result[s]["more_hits"] = sum(d["ranked_hit"] > d["final_hit"] for d in subset)
        result[s]["vector_gained"] = sum(
            d["vector_bge_hit"] > d["final_hit"] for d in subset
        )
        result[s]["vector_lost"] = sum(
            d["vector_bge_hit"] < d["final_hit"] for d in subset
        )
        result[s]["rescued_after_filter"] = sum(
            not d["candidate"] and d["vector_bge_hit"] for d in subset
        )
        result[s]["lost"] = Counter(
            next(
                k
                for k in ("union", "candidate", "pool", "ranked_hit", "final_hit")
                if not d[k]
            )
            for d in subset
            if not d["final_hit"]
        )
    return result


if __name__ == "__main__":
    out = dict(agent=agent(), retrieval=retrieval())
    (REPORT / "diagnosis.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(out)
