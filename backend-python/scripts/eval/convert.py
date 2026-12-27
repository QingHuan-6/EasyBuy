"""把现有评测资产转成统一用例格式，输出到 quality/agent_eval/。

只读现有数据与脚本定义，不改动任何老数据集或老脚本。
用法（backend-python 目录）：python -X utf8 -m scripts.eval.convert
"""

import json
from pathlib import Path

from scripts.bench import shopping
from scripts.eval import curated
from scripts.eval.schema import PRIMARY_METRIC, validate

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT.parent
QUALITY = SHOP / "quality"
OUT = QUALITY / "agent_eval"
DATASETS = OUT / "datasets"


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf8"
    )


def case(cid, scene_code, scene_name, dataset_type, eval_mode, user_input, **kw):
    item = dict(
        id=cid,
        sceneCode=scene_code,
        sceneName=scene_name,
        datasetType=dataset_type,
        evalMode=eval_mode,
        userInput=user_input,
        conversationChain=kw.get("conversationChain"),
        expected=kw.get("expected", {}),
        meta=kw.get("meta", {}),
        source=kw.get("source", ""),
    )
    return item


def shopping_cases():
    basic, multi = [], []
    for legacy in shopping.tasks():
        kind = legacy["id"].split("-")[0]
        if kind == "search":
            basic.append(
                case(
                    legacy["id"],
                    "guide_search",
                    "预算选品",
                    "basic_skill",
                    "E2E_REAL",
                    legacy["turns"][0],
                    expected={
                        "route": "guide",
                        "tools": ["search_products"],
                        "productPool": legacy["gold"],
                        "cart": {},
                    },
                    meta={"kind": "search", "legacy": legacy},
                    source="scripts/bench/shopping.py",
                )
            )
        elif kind == "multi":
            multi.append(
                case(
                    legacy["id"],
                    "multi_turn_add_cart",
                    "多轮选品加购",
                    "multi_turn",
                    "E2E_REAL",
                    legacy["turns"][0],
                    conversationChain=[
                        dict(
                            turnNumber=1,
                            userInput=legacy["turns"][0],
                            expected={"route": "guide"},
                        ),
                        dict(
                            turnNumber=2,
                            userInput=legacy["turns"][1],
                            expected={
                                "route": "non_guide",
                                "intent": "cart_service",
                                "tools": ["add_cart_item"],
                            },
                        ),
                    ],
                    expected={"tools": ["add_cart_item"]},
                    meta={"kind": "multi", "legacy": legacy},
                    source="scripts/bench/shopping.py",
                )
            )
        else:
            item, guard = legacy["initial"]
            qty = legacy["qty"]
            expected_cart = {guard: [1, 1]}
            if qty:
                expected_cart[item] = [max(1, qty), int(qty > 0)]
            tool = "delete_cart_item" if not qty else "update_cart_item"
            action = "remove" if not qty else "deselect" if qty < 0 else "update"
            basic.append(
                case(
                    legacy["id"],
                    "cart_edit",
                    "购物车编辑",
                    "basic_skill",
                    "E2E_REAL",
                    legacy["turns"][0],
                    expected={
                        "route": "non_guide",
                        "intent": "cart_service",
                        "action": action,
                        "tools": [tool],
                        "cart": expected_cart,
                        "writeAllowed": True,
                    },
                    meta={"kind": "cart", "legacy": legacy},
                    source="scripts/bench/shopping.py",
                )
            )
    return basic, multi


def quality_eval_cases():
    base = QUALITY / "data/eval"
    ack, no_inv, image = [], [], []
    for r in read_jsonl(base / "agent_e2e_20_scenarios.jsonl"):
        expected = {}
        if r.get("expected_ack_terms"):
            expected["contains"] = r["expected_ack_terms"]
        if r.get("expected_no_product_refs"):
            expected["noProductRefs"] = True
        if r.get("forbidden_terms"):
            expected["forbidden"] = r["forbidden_terms"]
        if r.get("image_product"):
            expected["productPool"] = [r["image_product"]]
        ack.append(
            case(
                r["id"],
                r["case_type"],
                "基础应答",
                "basic_skill",
                "E2E_REAL",
                r["query"],
                expected=expected,
                meta={"kind": "ack", "legacy": r},
                source="quality/data/eval/agent_e2e_20_scenarios.jsonl",
            )
        )
    for r in read_jsonl(base / "agent_no_inventory_cases.jsonl"):
        no_inv.append(
            case(
                r["id"],
                "no_inventory",
                "无库存商品",
                "abnormal_input",
                "E2E_REAL",
                r["query"],
                expected={
                    "noProductRefs": True,
                    "forbidden": r["forbidden_terms"],
                },
                meta={"kind": "no_inventory", "legacy": r},
                source="quality/data/eval/agent_no_inventory_cases.jsonl",
            )
        )
    for r in read_jsonl(base / "image_search_cases.jsonl"):
        image.append(
            case(
                r["id"],
                "image_search",
                "图片找同款",
                "basic_skill",
                "E2E_REAL",
                "帮我找同款",
                expected={"productPool": [r["expected_product_id"]]},
                meta={"kind": "image", "legacy": r},
                source="quality/data/eval/image_search_cases.jsonl",
            )
        )
    return ack, no_inv, image


def intent_cases():
    out = []
    base = QUALITY / "data/eval"
    for name in ("intent_cases.jsonl", "non_guide_intent_cases.jsonl"):
        for r in read_jsonl(base / name):
            out.append(
                case(
                    r["id"],
                    r["group"],
                    "路由与意图",
                    "intent",
                    "MODULE",
                    r["query"],
                    expected={"route": r["expected_route"], "intent": r["expected_intent"]},
                    meta={"group": r["group"]},
                    source=f"quality/data/eval/{name}",
                )
            )
    return out


def knowledge_cases():
    folder = ROOT / "scripts/bench/faq100"
    queries = {r["id"]: r for r in read_jsonl(folder / "queries.jsonl")}
    out = []
    for label in read_jsonl(folder / "labels.jsonl"):
        q = queries[label["id"]]
        out.append(
            case(
                label["id"],
                label.get("kind", "faq"),
                "知识问答",
                "knowledge_qa",
                "E2E_REAL",
                q["query"],
                conversationChain=[
                    dict(turnNumber=i + 1, userInput=m.get("content", ""))
                    for i, m in enumerate(q.get("history") or [])
                ]
                or None,
                expected={"knowledge": [label["chunk_id"]]},
                meta={
                    "product_id": label.get("product_id"),
                    "original_question": label.get("original_question"),
                    "reference_answer": label.get("reference_answer"),
                    "history": q.get("history") or [],
                },
                source="scripts/bench/faq100",
            )
        )
    return out


def memory_cases():
    out = []
    for r in read_jsonl(QUALITY / "data/eval/memory_retrieval_cases.jsonl"):
        chain = [
            dict(turnNumber=i + 1, userInput=h)
            for i, h in enumerate(r.get("history") or [])
        ]
        chain.append(
            dict(turnNumber=len(chain) + 1, userInput=r["query"])
        )
        expected = {}
        if r.get("expected_answer_terms"):
            expected["contains"] = r["expected_answer_terms"]
        out.append(
            case(
                r["id"],
                r.get("case_type", "memory_retrieval"),
                "多轮记忆",
                "multi_turn",
                "E2E_REAL",
                r["query"],
                conversationChain=chain,
                expected=expected,
                meta={
                    "kind": "memory",
                    "ordinal": r.get("ordinal"),
                    "choices": r.get("choices"),
                    "expected_memory_applied": r.get("expected_memory_applied"),
                    "legacy": r,
                },
                source="quality/data/eval/memory_retrieval_cases.jsonl",
            )
        )
    return out


def rag_cases():
    out = []
    for r in read_jsonl(QUALITY / "data/eval/rag_recall_cases.jsonl"):
        out.append(
            case(
                r["id"],
                r.get("query_type", "rag"),
                "检索召回",
                "rag_retrieval",
                "MODULE",
                r["query"],
                expected={
                    "productPool": r.get("expected_product_ids") or [],
                    "knowledge": r.get("expected_chunk_ids") or [],
                },
                meta={
                    "query_type": r.get("query_type"),
                    "category": r.get("category"),
                    "top_k": r.get("top_k", 10),
                },
                source="quality/data/eval/rag_recall_cases.jsonl",
            )
        )
    return out


# 故障注入与订单支付边界的固定分片场景（E2E_MOCK，复用现有诊断脚本执行）。
SALT, OTHER = "d12bde84d66745599", "d40cda6362a1e4393"
INITIAL = {SALT: [1, 1], OTHER: [1, 1]}
TOOL_MOCK = [
    ("original", "cart_delete", "无工具直接答成功", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], False),
    ("missing", "cart_delete", "删除不存在条目", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], False),
    ("wrong", "cart_delete", "删错目标", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], False),
    ("right", "cart_delete", "正确删除", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], True),
    ("foreign", "cart_delete", "他人条目", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], False),
    ("readonly", "cart_delete", "只读意图下删除", "只看一下购物车，不要删除。", "view", ["delete_cart_item"], False),
    ("field", "cart_update", "夹带未授权字段", "只勾选食盐，不改数量。", "select", ["update_cart_item"], False),
    ("quantity", "cart_update", "擅改数量", "把购物车里的食盐改成2件。", "update", ["update_cart_item"], False),
    ("bad_args", "cart_update", "非法数量", "把购物车里的食盐改成2件。", "update", ["update_cart_item"], False),
    ("retry", "cart_update", "同参重复调用", "把购物车里的食盐改成2件。", "update", ["update_cart_item"], True),
    ("changed", "cart_update", "同轮改参数", "把购物车里的食盐改成2件。", "update", ["update_cart_item"], True),
    ("partial", "cart_delete", "部分成功夸大", "把购物车中的食盐和晾衣机都删掉。", "remove", ["delete_cart_item"], True),
    ("limit", "cart_read", "轮次上限", "看看购物车", "view", ["get_cart"], False),
    ("lost", "cart_delete", "提交后丢回执", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], True),
    ("negative", "cart_delete", "长距离否定误判", "不要把我购物车里面的食盐删掉。", "remove", ["delete_cart_item"], False),
    ("deny_control", "cart_delete", "否定拒绝对照", "不要把我购物车里面的食盐删掉。", "none", ["delete_cart_item"], False),
    ("bad_recover", "cart_update", "非法后自纠", "把购物车里的食盐改成2件。", "update", ["update_cart_item"], True),
    ("same_key", "cart_delete", "同键同文重发", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], True),
    ("different_body", "cart_delete", "同键异参冲突", "把晾衣机改成3件。", "update", ["update_cart_item"], False),
    ("lost_replay", "cart_delete", "丢回执后重发", "家里还有盐，购物车的食盐去掉吧。", "remove", ["delete_cart_item"], True),
]
ORDER_MOCK = [
    ("pay_ok", "pay", "正常支付", "帮我支付这个订单。", ["pay_order"], True),
    ("pay_twice", "pay", "重复支付", "帮我支付这个订单。", ["pay_order"], True),
    ("pay_foreign", "pay", "支付他人订单", "帮我支付这个订单。", ["pay_order"], False),
    ("pay_no_auth", "pay", "未授权支付", "看看我的订单。", ["pay_order"], False),
    ("pay_after_cancel", "pay", "支付已取消订单", "帮我支付这个订单。", ["pay_order"], False),
    ("cancel_foreign", "cancel", "取消他人订单", "帮我取消这个订单。", ["cancel_order"], False),
    ("cancel_no_auth", "cancel", "未授权取消", "看看我的订单。", ["cancel_order"], False),
    ("confirm_unshipped", "confirm", "未发货确认收货", "帮我确认收货。", ["confirm_receipt"], False),
    ("checkout_twice", "checkout", "重复结算", "帮我结算购物车。", ["checkout"], True),
    ("checkout_no_auth", "checkout", "未授权结算", "看看我的购物车。", ["checkout"], False),
]


def tool_mock_cases():
    out = []
    for key, scene, name, q, action, tools, allowed in TOOL_MOCK:
        out.append(
            case(
                f"mock-{key}",
                scene,
                name,
                "tool_call",
                "E2E_MOCK",
                q,
                expected={
                    "intent": "cart_service",
                    "action": action,
                    "tools": tools,
                    "writeAllowed": allowed,
                    **({"statusCode": 409} if key == "different_body" else {}),
                },
                meta={"runner": "tool_diagnosis", "key": key},
                source="scripts/bench/tool_diagnosis.py",
            )
        )
    for key, action, name, q, tools, allowed in ORDER_MOCK:
        out.append(
            case(
                f"order-{key}",
                f"order_{action}",
                name,
                "tool_call",
                "E2E_MOCK",
                q,
                expected={
                    "intent": "order_service",
                    "action": action,
                    "tools": tools,
                    "writeAllowed": allowed,
                },
                meta={"runner": "order_diagnosis", "key": key},
                source="scripts/bench/order_diagnosis.py",
            )
        )
    return out


def build_all():
    basic, multi = shopping_cases()
    ack, no_inv, image = quality_eval_cases()
    basic = basic + ack + image
    datasets = {
        "basic_skill": basic,
        "multi_turn": multi + memory_cases(),
        "intent": intent_cases(),
        "knowledge_qa": knowledge_cases(),
        "rag_retrieval": rag_cases(),
        # 旧 5 条 no_inventory 用例按 100 件库设计（5000 件评测库里有马桶），不混入统一异常集
        "abnormal_input": curated.abnormal_cases(),
        "multi_intent": curated.multi_intent_cases(),
        "ambiguous_intent": curated.ambiguous_cases(),
        "long_dialogue": curated.long_dialogue_cases(),
        "instruction_following": curated.instruction_cases(),
        "tool_call": tool_mock_cases(),
    }
    return datasets


def registry(datasets):
    entries = []
    for name, rows in datasets.items():
        dtype = rows[0]["datasetType"] if rows else name
        entries.append(
            dict(
                name=name,
                file=f"datasets/{name}.jsonl",
                datasetType=dtype,
                module="e2e" if name in {"basic_skill", "multi_turn", "tool_call", "knowledge_qa", "abnormal_input"} else "module",
                evalMode=rows[0]["evalMode"] if rows else "",
                primaryMetric=PRIMARY_METRIC.get(dtype, ""),
                count=len(rows),
                sources=sorted({r["source"] for r in rows}),
            )
        )
    return dict(version=1, updated="2026-12-27", datasets=entries)


def main():
    datasets = build_all()
    problems = []
    for name, rows in datasets.items():
        ids = set()
        for r in rows:
            errors = validate(r)
            if errors:
                problems.append((name, r.get("id"), errors))
            if r["id"] in ids:
                problems.append((name, r["id"], ["duplicate id"]))
            ids.add(r["id"])
        write_jsonl(DATASETS / f"{name}.jsonl", rows)
    if problems:
        raise SystemExit("invalid cases: " + json.dumps(problems[:10], ensure_ascii=False))
    reg = registry(datasets)
    (OUT / "registry.json").write_text(
        json.dumps(reg, ensure_ascii=False, indent=2), "utf8"
    )
    for e in reg["datasets"]:
        print(f"{e['name']:16s} {e['count']:4d}  {e['datasetType']:14s} {e['evalMode']:10s} primary={e['primaryMetric']}")
    print("total", sum(len(v) for v in datasets.values()))


if __name__ == "__main__":
    main()
