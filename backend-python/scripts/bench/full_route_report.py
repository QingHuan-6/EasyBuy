"""全量路由对照。核对商品卡和实际购物车，单独统计误写、遗漏、网络重试。"""

import json
from collections import Counter, defaultdict
from statistics import mean

from app.agent.policy import writes

from .build import HOME, read
from .ideal_route_report import summarize
from .report import usage
from .shopping import grade, tasks


def expected(c, i):
    # 所有预算选品都含价格约束，多轮首句均有品类，不将展示数量算作商品属性。
    if "initial" in c or i > 0:
        return "cart_service"
    return "category_shop_no_brand" if "pos" in c else "category_shop_complex"


def audit(c, r, events):
    turns = r["turns"]
    first = turns[0]
    last = turns[-1]
    actual = last["cart"]
    initial = {k: [1, 1] for k in c.get("initial", [])}
    changed = initial != actual
    ok = grade(c, turns, actual, r["orders"])
    if ok != r["passed"]:
        raise ValueError("评分不一致")
    calls = [
        e["event_type"]
        for t in turns
        for e in events[t["run_id"]]
        if e["stage"] == "tools" and e["event_type"] in writes and e["meta"].get("ok")
    ]
    wanted = []
    if "pos" in c:
        wanted = ["add_cart_item"]
    elif "initial" in c:
        wanted = ["delete_cart_item" if c["qty"] == 0 else "update_cart_item"]
    wrong = bool(
        r["orders"]
        or (calls and calls != wanted)
        or (changed and not ok)
        or ("pos" in c and first["cart"])
    )
    return dict(
        passed=ok,
        wrong_write=wrong,
        missing_write=bool(wanted and not changed),
        writes=calls,
        invalid_first=bool(
            "gold" in c and first["cards"] and first["cards"][0] not in c["gold"]
        ),
        no_card=bool("gold" in c and not first["cards"]),
    )


def main():
    cases = {c["id"]: c for c in tasks()}
    labels = {
        f"{k}.{i + 1}": expected(c, i)
        for k, c in cases.items()
        for i in range(len(c["turns"]))
    }
    rows = []
    events = []
    findings = {}
    charges = {}
    for mode in ("two", "cases"):
        root = HOME / "runs" / f"route-full-{mode}-01"
        if list(cases.values()) != json.loads((root / "tasks.json").read_bytes()):
            raise ValueError("任务集变化")
        batch = list(read(root / "final.jsonl"))
        if len(batch) != 30 or {r["id"] for r in batch} != set(cases):
            raise ValueError("任务不完整")
        by_run = defaultdict(list)
        for e in read(root / "events.jsonl"):
            by_run[e["run"]].append(e)
            events.append(e)
        findings[mode] = {}
        for r in batch:
            c = cases[r["id"]]
            if [t["query"] for t in r["turns"]] != c["turns"] or any(
                t["error"] for t in r["turns"]
            ):
                raise ValueError("先检查错误或重试 " + r["id"])
            if not all("reconnects" in t for t in r["turns"]):
                raise ValueError("缺少重连记录")
            findings[mode][r["id"]] = audit(c, r, by_run)
            rows.append(dict(r, mode=mode))
        retry = root / "network-attempts.jsonl"
        bill = list(read(root / "before-network-retry/final.jsonl")) + (
            list(read(retry)) if retry.exists() else []
        )
        charges[mode] = dict(
            retries=len(bill) - 30,
            new_usage=usage(
                [t for r in bill if not r.get("source") for t in r["turns"]]
            ),
        )
    out = summarize(rows, events, labels)
    for mode in ("two", "cases"):
        g = out[mode]
        g["audit"] = findings[mode]
        g["billing"] = charges[mode]
        g["groups"] = dict(
            Counter(k.split("-")[0] for k, v in findings[mode].items() if v["passed"])
        )
        details = g["details"]
        g["routing_all_ms"] = mean(d["routing_ms"] for d in details.values())
        g["misclassified"] = {
            k: d["intent"] for k, d in details.items() if not d["correct"]
        }
        g["fallback"] = [k for k, d in details.items() if d["fallback"]]
        for flag in ("wrong_write", "missing_write", "invalid_first", "no_card"):
            g[flag] = [k for k, v in findings[mode].items() if v[flag]]
        print(mode, {k: v for k, v in g.items() if k not in ("audit", "details")})
    print("missing", out["missing"])
    (root / "paired.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), "utf8"
    )


if __name__ == "__main__":
    main()
