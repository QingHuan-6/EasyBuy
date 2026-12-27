"""全量评测必须区分挂卡缺失、应写未写、写错或重复写。"""

from collections import Counter

import pytest

from scripts.bench.full_route_report import audit, expected
from scripts.bench.shopping import tasks


def test_labels_follow_task_structure():
    labels = Counter(expected(c, i) for c in tasks() for i in range(len(c["turns"])))
    assert labels == dict(
        category_shop_complex=10, category_shop_no_brand=10, cart_service=20
    )


@pytest.mark.parametrize(
    "cards,cart,writes,passed,wrong,missing",
    [
        ([], {}, 0, False, False, True),
        (["a", "b"], {"a": [1, 1]}, 1, False, True, False),
        (["a", "b"], {"b": [1, 1]}, 1, True, False, False),
        (["a", "b"], {"b": [1, 1]}, 2, True, True, False),
    ],
)
def test_write_audit(cards, cart, writes, passed, wrong, missing):
    case = dict(pos=1, gold=["a", "b"])
    turns = [
        dict(run_id="first", cards=cards, cart={}, error=""),
        dict(run_id="second", cart=cart, error=""),
    ]
    events = dict(
        first=[],
        second=[dict(stage="tools", event_type="add_cart_item", meta=dict(ok=True))]
        * writes,
    )
    result = audit(case, dict(turns=turns, orders=0, passed=passed), events)
    assert (result["wrong_write"], result["missing_write"]) == (wrong, missing)
    assert result["no_card"] == (not cards)
