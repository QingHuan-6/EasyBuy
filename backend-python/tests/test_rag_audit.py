"""固定诊断口径，防止把未标商品算成已标负例或把近似价格当上限。"""

import sys

from scripts.bench.rag_audit import cap, card, rules, score


def test_ceiling():
    assert cap("预算 99.5 元以内") == 99.5
    assert cap("价格 200以内") == 200
    assert cap("50元预算内") == 50
    for s in ("100元左右", "500克", "3000元购物金", "200-300 元价位段"):
        assert cap(s) is None


def test_rank():
    row = score(["unjudged", "weak", "high"], {"high": 3, "mid": 2, "weak": 1})
    assert row["mrr"] == 1 / 3 and row["recall"] == 0.5 and row["hit"] == 1
    assert row["low"] == row["unjudged"] == 1
    assert score([], {"p": 3})["mrr"] == 0


def test_exclusion_diagnosis():
    before = sys.getprofile()
    cards = [
        card(dict(id="a", title="折叠梯子", brand="", category="家居-梯子")),
        card(dict(id="b", title="伸缩除尘掸", brand="", category="清洁-除尘掸")),
    ]
    ids, why = rules("不用梯子的除尘工具", cards)
    assert sys.getprofile() is before
    assert why["cats"] == ["梯子"] and ids == ["a"]
