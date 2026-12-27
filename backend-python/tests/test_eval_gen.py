"""评测集自动生成：质检函数与入库产物校验（不调用模型）。"""

import json
from pathlib import Path

from scripts.eval import gen_eval
from scripts.eval.schema import validate

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT.parent / "quality/agent_eval/dev/gen-knowledge-01"


def test_similarity_and_overlap():
    assert gen_eval.jaccard("这个酸奶需要放冰箱吗", "这个酸奶需要放冰箱吗？") >= 0.8
    assert gen_eval.jaccard("这个酸奶需要放冰箱吗", "iPad 蜂窝版和 Wi-Fi 版区别") < 0.2
    assert gen_eval.reserved_overlap("这个酸奶需要放冰箱吗", ["这个酸奶需要放冰箱吗"])
    assert not gen_eval.reserved_overlap("这个酸奶需要放冰箱吗", ["今天天气怎么样"])


def test_generated_dev_dataset():
    manifest = json.loads((DEV / "manifest.json").read_text("utf8"))
    assert manifest["split"] == "dev"
    assert manifest["counts"]["generated"] == 30
    assert manifest["counts"]["reviewed"] == 20
    assert manifest["counts"]["approved"] == 19
    assert manifest["rates"]["approval_rate"] == 0.95
    queries = [json.loads(l) for l in (DEV / "queries.jsonl").read_text("utf8").splitlines() if l.strip()]
    labels = [json.loads(l) for l in (DEV / "labels.jsonl").read_text("utf8").splitlines() if l.strip()]
    cases = [json.loads(l) for l in (DEV / "cases.jsonl").read_text("utf8").splitlines() if l.strip()]
    assert len(queries) == len(labels) == len(cases) == 19
    # 输入与标签分离：query 里不含 chunk_id / 商品ID
    for q in queries:
        assert "p_" not in q["query"] and "ck_" not in q["query"]
    for c in cases:
        assert validate(c) == []
        assert c["datasetType"] == "knowledge_qa"
        assert c["meta"]["generated"] is True
        assert c["expected"]["knowledge"][0] in {l["chunk_id"] for l in labels}
