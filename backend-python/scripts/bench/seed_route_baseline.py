"""复用六条同配置两级基线。新目录只补测其余任务，旧文件不改写。"""

import json

from .baseline import REPORT
from .build import read
from .route_pilot import BATCHES
from .shopping import grade, tasks


def seed():
    if REPORT.name != "route-full-two-01":
        raise ValueError("需要独立的两级基线目录")
    cases = {c["id"]: c for c in tasks()}
    source = REPORT.parent / "route-pilot-cases-01" / "final.jsonl"
    rows = [r for r in read(source) if r["mode"] == "two"]
    assert len(rows) == 6 and {r["id"] for r in rows} == set(sum(BATCHES, ()))
    for r in rows:
        c = cases[r["id"]]
        turns = r["turns"]
        assert c["turns"] == [t["query"] for t in turns]
        assert all(
            t["roles"][0 if i == 0 else 1] == "planner_route" and "reconnects" in t
            for i, t in enumerate(turns)
        )
        assert {u["model"] for t in turns for u in t["usage"]} == {"qwen3.8-flash"}
        assert grade(c, turns, turns[-1]["cart"], r["orders"]) == r["passed"]
        r["source"] = source.parent.name
    REPORT.mkdir(exist_ok=True, parents=True)
    with (REPORT / "final.jsonl").open("x", encoding="utf8") as f:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=f)
    print("已核对并复用", len(rows), "项两级基线")


if __name__ == "__main__":
    seed()
