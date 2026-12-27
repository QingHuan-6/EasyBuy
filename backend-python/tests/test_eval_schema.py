"""统一评测格式与转换结果校验。"""

import json
from pathlib import Path

from scripts.eval.schema import PRIMARY_METRIC, validate

ROOT = Path(__file__).resolve().parents[1]
EVAL_ROOT = ROOT.parent / "quality/agent_eval"
EXPECTED_COUNTS = {
    "basic_skill": 43,
    "multi_turn": 20,
    "intent": 131,
    "knowledge_qa": 100,
    "rag_retrieval": 300,
    "abnormal_input": 20,
    "multi_intent": 20,
    "ambiguous_intent": 20,
    "long_dialogue": 10,
    "instruction_following": 10,
    "tool_call": 30,
}


def read_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text("utf8").splitlines() if l.strip()]


def test_converted_datasets_valid():
    reg = json.loads((EVAL_ROOT / "registry.json").read_text("utf8"))
    counts = {e["name"]: e["count"] for e in reg["datasets"]}
    assert counts == EXPECTED_COUNTS
    for entry in reg["datasets"]:
        rows = read_jsonl(EVAL_ROOT / entry["file"])
        assert len(rows) == entry["count"]
        ids = [r["id"] for r in rows]
        assert len(ids) == len(set(ids))
        for r in rows:
            assert validate(r) == [], (entry["name"], r["id"], validate(r))
            assert r["datasetType"] == entry["datasetType"]
            assert PRIMARY_METRIC[r["datasetType"]] == entry["primaryMetric"]


def test_shopping_case_fields():
    rows = {r["id"]: r for r in read_jsonl(EVAL_ROOT / "datasets/basic_skill.jsonl")}
    cart = rows["cart-01"]
    item, guard = cart["meta"]["legacy"]["initial"]
    assert cart["expected"]["cart"] == {guard: [1, 1], item: [3, 1]}
    assert cart["expected"]["intent"] == "cart_service"
    assert cart["expected"]["tools"] == ["update_cart_item"]
    search = rows["search-01"]
    assert search["expected"]["route"] == "guide"
    assert search["expected"]["productPool"] == search["meta"]["legacy"]["gold"]
    multi = {r["id"]: r for r in read_jsonl(EVAL_ROOT / "datasets/multi_turn.jsonl")}["multi-01"]
    assert [t["turnNumber"] for t in multi["conversationChain"]] == [1, 2]
    assert multi["expected"]["tools"] == ["add_cart_item"]


def test_validate_rejects_bad_cases():
    good = dict(
        id="x", sceneCode="s", sceneName="n", datasetType="basic_skill",
        evalMode="E2E_REAL", userInput="你好", expected={},
    )
    assert validate(good) == []
    bad = [
        dict(good, id=""),
        dict(good, datasetType="unknown"),
        dict(good, evalMode="LIVE"),
        dict(good, expected={"unknownKey": 1}),
        dict(good, expected={"tools": "search_products"}),
        dict(good, conversationChain=[]),
        dict(good, conversationChain=[{"turnNumber": 1}]),
    ]
    for case in bad:
        assert validate(case), case


def test_expected_is_optional_per_case():
    # 有的用例只测一个方面：例如意图题只填 route/intent，不填工具/购物车。
    intent = read_jsonl(EVAL_ROOT / "datasets/intent.jsonl")[0]
    assert set(intent["expected"]) == {"route", "intent"}
    rag = read_jsonl(EVAL_ROOT / "datasets/rag_retrieval.jsonl")[0]
    assert "cart" not in rag["expected"]
    mock = {r["id"]: r for r in read_jsonl(EVAL_ROOT / "datasets/tool_call.jsonl")}
    assert mock["mock-wrong"]["expected"]["writeAllowed"] is False
    assert mock["order-pay_ok"]["expected"]["writeAllowed"] is True
