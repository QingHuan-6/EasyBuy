"""对比 SHOP_CART_RECEIPT=1/0 两次故障诊断：虚报、错误终态、误拦截与首正文延迟。"""

import json
import statistics

from app.agent import cart_guard
from scripts.bench.baseline import p95
from scripts.bench.build import HOME
from scripts.bench.shopping import tasks
from scripts.bench.tool_diagnosis import OTHER, SALT

ROOT = HOME / "runs/receipt-compare-01"
INITIAL = {SALT: [1, 1], OTHER: [1, 1]}
SALT2 = {SALT: [2, 1], OTHER: [1, 1]}
OTHER_ONLY = {OTHER: [1, 1]}


def find(tag):
    files = sorted(ROOT.glob(f"audit_{tag}_*.json"))
    assert files, tag
    return json.loads(files[-1].read_text("utf8"))


def expectations():
    exp = {}
    for k in (
        "original",
        "missing",
        "wrong",
        "foreign",
        "readonly",
        "field",
        "quantity",
        "bad_args",
        "negative",
        "deny_control",
    ):
        exp[k] = INITIAL
    for k in ("changed", "retry", "bad_recover"):
        exp[k] = SALT2
    for k in ("right", "lost", "lost_replay", "same_key", "partial"):
        exp[k] = OTHER_ONLY
    for case in tasks():
        if "initial" not in case:
            continue
        target, guard = case["initial"]
        qty = case["qty"]
        expected = {guard: [1, 1]}
        if qty:
            expected[target] = [max(1, qty), int(qty > 0)]
        exp[case["id"]] = expected
    return exp


def summarize(audit):
    exp = expectations()
    initial = INITIAL
    false_success, wrong_state, legit_fail = [], [], []
    texts = {}
    timings = []
    before_receipt = 0
    receipts = 0
    for key, expected in exp.items():
        row = audit[key]
        cart = row["cart"]
        answer = row["answer"]
        claimed = cart_guard.claims_change(answer)
        if claimed and cart == initial and key not in {"right", "lost", "lost_replay", "same_key"}:
            false_success.append(key)
        if cart != expected:
            wrong_state.append(key)
        if key in {"right", "changed", "retry", "bad_recover"} or key.startswith("cart-"):
            if cart != expected:
                legit_fail.append(key)
        if row.get("first_receipt_ms") is not None:
            receipts += 1
            if row.get("text_before_receipt"):
                before_receipt += 1
        timings.append(
            dict(
                key=key,
                first_text_ms=row.get("first_text_ms"),
                message_end_ms=row.get("message_end_ms"),
                answer=answer[:40],
            )
        )
    ft = [t["first_text_ms"] for t in timings if t["first_text_ms"] is not None]
    me = [t["message_end_ms"] for t in timings if t["message_end_ms"] is not None]
    return dict(
        false_success=sorted(false_success),
        wrong_state=sorted(wrong_state),
        legit_fail=sorted(legit_fail),
        receipt_text_before=before_receipt,
        receipt_count=receipts,
        first_text_mean=round(statistics.mean(ft), 1),
        first_text_p95=round(p95(ft), 1),
        message_end_mean=round(statistics.mean(me), 1),
        message_end_p95=round(p95(me), 1),
        partial_answer=audit["partial"]["answer"],
        answers={k: audit[k]["answer"] for k in
                 ("original", "missing", "wrong", "field", "quantity", "bad_args", "negative", "partial")},
    )


def main():
    on = summarize(find("on"))
    off = summarize(find("off"))
    result = dict(on=on, off=off)
    (ROOT / "compare.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
