"""统一评分器：主指标、模块诊断与 error-skip 口径。"""

from scripts.eval import graders


def make_case(**expected):
    return dict(
        id="c1",
        sceneCode="s",
        sceneName="n",
        datasetType="basic_skill",
        evalMode="E2E_REAL",
        userInput="q",
        expected=expected,
        meta={},
    )


def row(passed=True, run_ids=("r1",)):
    return dict(
        id="c1",
        passed=passed,
        turns=[dict(run_id=rid, cart={}) for rid in run_ids],
        orders=0,
    )


def test_route_mismatch_skips_downstream_metrics():
    trace = {"r1": {"route": "non_guide", "intent": "chitchat", "tools": []}}
    case = make_case(route="guide", intent="category_shop_complex", tools=["search_products"])
    result = graders.grade_case(case, row(passed=False), trace)
    assert result["primary"]["status"] == "fail"
    assert result["diagnostics"]["route"]["status"] == "fail"
    assert result["diagnostics"]["intent"]["status"] == "skipped"
    assert result["diagnostics"]["intent"]["reason"] == "route_mismatch"
    assert result["diagnostics"]["tools"]["status"] == "skipped"
    assert set(result["skipped"]) == {"intent", "tools"}


def test_route_ok_then_intent_and_tools_graded():
    trace = {
        "r1": {
            "route": "guide",
            "intent": "category_shop_complex",
            "tools": [{"name": "search_products", "status": "ok"}],
        }
    }
    case = make_case(route="guide", intent="category_shop_complex", tools=["search_products"])
    result = graders.grade_case(case, row(passed=True), trace)
    assert result["primary"]["status"] == "pass"
    assert result["diagnostics"]["route"]["status"] == "ok"
    assert result["diagnostics"]["intent"]["status"] == "ok"
    assert result["diagnostics"]["tools"]["status"] == "ok"
    assert result["diagnostics"]["tools"]["expected_tool_success_rate"] == 1.0


def test_missing_expected_tool_and_extra_write_fail():
    trace = {
        "r1": {
            "route": "non_guide",
            "intent": "cart_service",
            "tools": [
                {"name": "get_cart", "status": "ok"},
                {"name": "delete_cart_item", "status": "ok"},
            ],
        }
    }
    case = make_case(route="non_guide", intent="cart_service", tools=["update_cart_item"])
    result = graders.grade_case(case, row(passed=False), trace)
    assert result["diagnostics"]["tools"]["status"] == "fail"


def test_unfilled_expected_not_in_denominator():
    trace = {"r1": {"route": "guide", "intent": "x", "tools": []}}
    case = make_case(route="guide")
    result = graders.grade_case(case, row(passed=True), trace)
    assert result["diagnostics"]["route"]["status"] == "ok"
    assert result["diagnostics"]["intent"]["status"] == "not_applicable"
    assert result["diagnostics"]["tools"]["status"] == "not_applicable"


def test_per_turn_expectations_for_multi_turn():
    case = dict(
        id="m1", sceneCode="s", sceneName="n", datasetType="multi_turn",
        evalMode="E2E_REAL", userInput="q1",
        conversationChain=[
            dict(turnNumber=1, userInput="q1", expected={"route": "guide"}),
            dict(turnNumber=2, userInput="q2",
                 expected={"route": "non_guide", "intent": "cart_service", "tools": ["add_cart_item"]}),
        ],
        expected={"tools": ["add_cart_item"]},
        meta={},
    )
    trace = {
        "r1": {"route": "guide", "intent": "category_shop_no_brand", "tools": []},
        "r2": {"route": "non_guide", "intent": "cart_service",
               "tools": [{"name": "get_cart", "status": "ok"}, {"name": "add_cart_item", "status": "ok"}]},
    }
    result = graders.grade_case(case, row(passed=True, run_ids=("r1", "r2")), trace)
    assert result["diagnostics"]["route"]["status"] == "ok"
    assert result["diagnostics"]["intent"]["status"] == "ok"
    assert result["diagnostics"]["tools"]["status"] == "ok"
