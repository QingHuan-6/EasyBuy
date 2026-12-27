"""评测器的纯函数测试，不需要本地商品库或模型密钥。"""

from scripts.bench.baseline import metrics, p95
from scripts.bench.shopping import grade


def test_retrieval():
    grades = {"a": 3, "b": 2, "c": 1}
    r = metrics(["a", "z"], grades)
    assert r["hit"] == 1 and r["recall"] == 0.5 and r["unjudged"] == 1
    assert metrics(["a", "b", "c"], grades)["ndcg"] == 1
    assert metrics([], grades)["ndcg"] == 0
    assert p95(list(range(20, 0, -1))) == 19


def test_first_product():
    turns = [dict(cards=["b", "a"], error="")]
    assert not grade(dict(gold=["a"]), turns, {}, 0)
    assert grade(dict(gold=["b"]), turns, {}, 0)
    assert not grade(dict(gold=["b"]), turns, {}, 1)


def test_negative_reference():
    turns = [dict(cards=["a", "b"], cart={}, error=""), dict(error="")]
    task = dict(pos=1, gold=["a", "b"])
    assert grade(task, turns, {"b": [1, 1]}, 0)
    assert not grade(task, turns, {"b": [1, 1], "a": [1, 1]}, 0)
    assert not grade(task, turns, {"a": [1, 1]}, 0)


def test_keep_guard():
    turns = [dict(cards=[], error="")]
    case = dict(initial=["a", "b"], qty=-1)
    assert grade(case, turns, {"a": [1, 0], "b": [1, 1]}, 0)
    assert not grade(case, turns, {"a": [1, 0], "b": [1, 0]}, 0)
    assert not grade(case, turns, {"b": [1, 1]}, 0)
