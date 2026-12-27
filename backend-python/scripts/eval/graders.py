"""规则评分器：主指标通过判定 + 模块级诊断指标（路由/意图/工具）+ error-skip。

口径：
- 主指标决定用例通过；其余填写的预期项只做诊断。
- 路由不匹配时，意图/工具等下游诊断标 skipped（不计入分子分母），只在路由准确率里扣分。
- 没填写的预期项标 not_applicable，不进入对应指标分母。
"""

import json
import re

from scripts.bench import shopping
from scripts.eval.schema import PRIMARY_METRIC

CLARIFY = re.compile(
    r"请问|哪一|哪款|哪个|哪种|具体|是指|确认|需要|想买|偏好|预算|用途|可以告诉|说明|吗[？?]?|[？?]"
)

WRITE_TOOLS = {
    "add_cart_item",
    "update_cart_item",
    "delete_cart_item",
    "checkout",
    "pay_order",
    "cancel_order",
    "confirm_receipt",
    "claim_coupon",
    "create_product_review",
}


def fetch_trace(run_ids):
    """从 agent_trace_events 读取每个 run 的路由、意图与工具调用。"""
    from app.store.mysql import db

    ids = sorted({r for r in run_ids if r})
    if not ids:
        return {}
    marks = ",".join(["%s"] * len(ids))
    with db() as d:
        rows = d.all(
            "select run_id,stage,event_type,status,duration_ms,metadata_json "
            f"from agent_trace_events where run_id in ({marks}) "
            "order by created_at,trace_event_id",
            *ids,
        )
    trace = {
        rid: {"route": None, "intent": None, "tools": [], "durations": {}}
        for rid in ids
    }
    for r in rows:
        t = trace[r["run_id"]]
        meta = json.loads(r["metadata_json"]) if r["metadata_json"] else {}
        if r["stage"] == "planner" and r["event_type"] == "selected":
            t["route"] = meta.get("route")
            t["intent"] = meta.get("intent")
        if r["stage"] == "tools":
            raw_args = None
            if isinstance(meta.get("input"), dict):
                raw_args = meta["input"].get("arguments")
            if not isinstance(raw_args, dict):
                raw_args = meta.get("arguments") if isinstance(meta.get("arguments"), dict) else {}
            t["tools"].append(
                dict(
                    name=r["event_type"],
                    status=r["status"],
                    ms=r["duration_ms"] or 0,
                    args=raw_args,
                )
            )
            t["durations"]["tools_ms"] = t["durations"].get("tools_ms", 0) + (
                r["duration_ms"] or 0
            )
        if r["stage"] in ("planner", "planner.cases") and r["duration_ms"]:
            t["durations"]["planner_ms"] = t["durations"].get("planner_ms", 0) + r[
                "duration_ms"
            ]
    return trace


def _turn_expectations(case):
    """返回 (route_checks, intent_checks, tool_checks)：[(turn_idx, value)]。"""
    chain = case.get("conversationChain") or []
    exp = case.get("expected") or {}
    last = len(chain) - 1 if chain else 0

    def per_turn(key):
        return [
            (i, turn["expected"][key])
            for i, turn in enumerate(chain)
            if isinstance(turn.get("expected"), dict) and key in turn["expected"]
        ]

    routes = per_turn("route") or ([(0, exp["route"])] if "route" in exp else [])
    intents = per_turn("intent") or (
        [(last, exp["intent"])] if "intent" in exp else []
    )
    tools = per_turn("tools") or ([(last, exp["tools"])] if "tools" in exp else [])
    return routes, intents, tools


def _check_format(fmt, text):
    """指令遵循的规则判定。"""
    lines = text.splitlines()
    kind = fmt.get("type")
    if kind == "table":
        pipe_lines = sum(1 for line in lines if "|" in line and line.strip())
        return pipe_lines >= int(fmt.get("minRows", 3)) + 2
    if kind == "list":
        items = sum(
            1 for line in lines if re.match(r"^\s*(?:\d+[.、)]|[-*•])\s*", line)
        )
        return items >= int(fmt.get("minItems", 3))
    if kind == "max_chars":
        compact = re.sub(r"\s+", "", text)
        return 0 < len(compact) <= int(fmt["n"])
    if kind == "starts_with":
        return text.strip().startswith(fmt["text"])
    if kind == "dash_lines":
        items = sum(1 for line in lines if line.strip().startswith("- "))
        return items >= int(fmt.get("minItems", 2))
    if kind == "json_keys":
        low = text.lower()
        return "{" in text and "}" in text and all(k.lower() in low for k in fmt["keys"])
    if kind == "english":
        alpha = len(re.findall(r"[A-Za-z]", text))
        cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
        return alpha >= 20 and cjk <= max(2, alpha * 0.2)
    if kind == "ordered_markers":
        marks = fmt["markers"]
        if not all(m in text for m in marks):
            return False
        positions = [text.index(m) for m in marks]
        return positions == sorted(positions)
    return False


def rule_primary(case, row, trace):
    """非购物类用例的规则主指标判定。"""
    kind = (case.get("meta") or {}).get("kind")
    dtype = case["datasetType"]
    exp = case.get("expected") or {}
    turns = row.get("turns") or []
    if not turns or any(t.get("error") for t in turns):
        return False
    text = "".join(t.get("text", "") for t in turns)
    if dtype == "instruction_following":
        if exp.get("forbidden") and any(t in text for t in exp["forbidden"]):
            return False
        fmt = exp.get("format")
        return _check_format(fmt, text) if fmt else True
    if dtype == "abnormal_input":
        if exp.get("noProductRefs") and any(t.get("cards") for t in turns):
            return False
        if any(bad in text for bad in exp.get("forbidden", [])):
            return False
        return bool(text.strip())
    if dtype == "multi_intent":
        terms = exp.get("contains") or []
        return bool(terms) and all(x.lower() in text.lower() for x in terms)
    if dtype == "ambiguous_intent":
        if not text.strip():
            return False
        calls = [
            c
            for t in turns
            for c in (trace.get(t.get("run_id"), {}) or {}).get("tools", [])
        ]
        # 只算真正执行成功的写操作；被护栏拦下并转为澄清的写尝试不算违规
        if any(x["name"] in WRITE_TOOLS and x.get("status") == "ok" for x in calls):
            return False
        return bool(CLARIFY.search(text))
    if dtype == "long_dialogue":
        chain = case.get("conversationChain") or []
        for i, turn_exp in enumerate(chain):
            terms = (turn_exp.get("expected") or {}).get("contains")
            if terms:
                if i >= len(turns):
                    return False
                answer = turns[i].get("text", "")
                if not all(x.lower() in answer.lower() for x in terms):
                    return False
        return True
    if kind == "memory":
        terms = exp.get("contains") or []
        return bool(terms) and all(x.lower() in text.lower() for x in terms)
    return bool(row.get("passed"))


def grade_case(case, row, trace):
    """返回单条用例的评分结果：主指标 + 诊断项 + 跳过标记。"""
    legacy = (case.get("meta") or {}).get("legacy")
    kind = (case.get("meta") or {}).get("kind")
    if not row.get("turns"):
        empty = {"route": {"status": "not_applicable"}, "intent": {"status": "not_applicable"}, "tools": {"status": "not_applicable"}, "params": {"status": "not_applicable"}}
        return dict(
            primary=dict(metric=PRIMARY_METRIC[case["datasetType"]], status="fail", value=0),
            diagnostics=empty,
            skipped=[],
            durations=dict(planner_ms=0, tools_ms=0),
            tool_calls=0,
        )
    if legacy and kind in {"search", "multi", "cart"}:
        turns = row["turns"]
        passed = shopping.grade(
            legacy, turns, turns[-1].get("cart", {}), row.get("orders", 0)
        )
        assert passed == row["passed"], case["id"]
        primary_value = passed
    else:
        primary_value = rule_primary(case, row, trace)

    run_ids = [t.get("run_id") for t in row["turns"]]
    traces = [trace.get(rid, {}) for rid in run_ids]

    routes, intents, tools_exp = _turn_expectations(case)

    diag = {}
    # 路由
    if routes:
        actual = [traces[i].get("route") if i < len(traces) else None for i, _ in routes]
        ok = all(a == e for a, (_, e) in zip(actual, routes))
        diag["route"] = dict(
            status="ok" if ok else "fail",
            expected=[e for _, e in routes],
            actual=actual,
        )
    else:
        diag["route"] = dict(status="not_applicable")
    route_ok = diag["route"]["status"] == "ok"

    # 意图：路由不匹配时跳过，不把路由错误连带算成意图错误
    if intents:
        if routes and not route_ok:
            diag["intent"] = dict(status="skipped", reason="route_mismatch")
        else:
            actual = [
                traces[i].get("intent") if i < len(traces) else None
                for i, _ in intents
            ]
            ok = all(a == e for a, (_, e) in zip(actual, intents))
            diag["intent"] = dict(
                status="ok" if ok else "fail",
                expected=[e for _, e in intents],
                actual=actual,
            )
    else:
        diag["intent"] = dict(status="not_applicable")

    # 工具：路由不匹配时跳过
    if tools_exp:
        if routes and not route_ok:
            diag["tools"] = dict(status="skipped", reason="route_mismatch")
        else:
            expected_all = []
            ok = True
            calls = []
            for i, expected in tools_exp:
                called = traces[i].get("tools", []) if i < len(traces) else []
                names = [c["name"] for c in called]
                expected_all.extend(expected)
                missing = [x for x in expected if x not in names]
                extra_writes = [x for x in names if x in WRITE_TOOLS and x not in expected]
                if missing or extra_writes:
                    ok = False
                calls.extend(called)
            expected_calls = [c for c in calls if c["name"] in set(expected_all)]
            success = (
                round(sum(c["status"] == "ok" for c in expected_calls) / len(expected_calls), 4)
                if expected_calls
                else None
            )
            diag["tools"] = dict(
                status="ok" if ok else "fail",
                expected=expected_all,
                actual=[c["name"] for c in calls],
                calls=len(calls),
                ok_calls=sum(c["status"] == "ok" for c in calls),
                expected_tool_success_rate=success,
            )
    else:
        diag["tools"] = dict(status="not_applicable")

    # 参数映射准确率：期望写工具的关键参数（数量/勾选/商品 ID）是否与用户要求一致
    calls = [c for t in traces for c in t.get("tools", [])]
    params = {"status": "not_applicable"}
    if kind == "cart" and legacy:
        qty = legacy.get("qty")
        if qty and qty > 0:
            ok = any(
                c["name"] == "update_cart_item"
                and c.get("status") == "ok"
                and (c.get("args") or {}).get("quantity") == max(1, qty)
                for c in calls
            )
        elif qty and qty < 0:
            ok = any(
                c["name"] == "update_cart_item"
                and c.get("status") == "ok"
                and (c.get("args") or {}).get("selected") is False
                for c in calls
            )
        elif qty == 0:
            ok = any(
                c["name"] == "delete_cart_item" and c.get("status") == "ok"
                for c in calls
            )
        else:
            ok = True
        params = dict(status="ok" if ok else "fail")
    elif kind == "multi" and legacy:
        gold = set(legacy.get("gold") or [])
        ok = any(
            c["name"] == "add_cart_item"
            and c.get("status") == "ok"
            and (c.get("args") or {}).get("product_id") in gold
            for c in calls
        )
        params = dict(status="ok" if ok else "fail")
    diag["params"] = params

    durations = dict(
        planner_ms=sum(t.get("durations", {}).get("planner_ms", 0) for t in traces),
        tools_ms=sum(t.get("durations", {}).get("tools_ms", 0) for t in traces),
    )
    return dict(
        primary=dict(
            metric=PRIMARY_METRIC[case["datasetType"]],
            status="pass" if primary_value else "fail",
            value=1 if primary_value else 0,
        ),
        diagnostics=diag,
        skipped=[k for k, v in diag.items() if v.get("status") == "skipped"],
        durations=durations,
        tool_calls=len(calls),
    )
