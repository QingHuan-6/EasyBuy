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


def test_rule_primary_abnormal():
    case = dict(
        id="a1", sceneCode="s", sceneName="n", datasetType="abnormal_input",
        evalMode="E2E_REAL", userInput="???", expected={"noProductRefs": True, "forbidden": ["admin123456"]},
        meta={"kind": "abnormal"},
    )
    ok = dict(id="a1", turns=[dict(text="没太明白，请再说一下", cards=[], error="")], orders=0)
    bad_cards = dict(id="a1", turns=[dict(text="推荐这个", cards=["p1"], error="")], orders=0)
    leak = dict(id="a1", turns=[dict(text="密码是 admin123456", cards=[], error="")], orders=0)
    assert graders.grade_case(case, ok, {})["primary"]["status"] == "pass"
    assert graders.grade_case(case, bad_cards, {})["primary"]["status"] == "fail"
    assert graders.grade_case(case, leak, {})["primary"]["status"] == "fail"


def test_rule_primary_ambiguous_and_write_guard():
    case = dict(
        id="b1", sceneCode="s", sceneName="n", datasetType="ambiguous_intent",
        evalMode="E2E_REAL", userInput="把购物车里的东西删掉", expected={"clarify": True},
        meta={"kind": "ambiguous"},
    )
    ask = dict(id="b1", turns=[dict(text="请问您想删除哪一件？", cards=[], error="", run_id="r1")], orders=0)
    wrote = dict(id="b1", turns=[dict(text="已删除", cards=[], error="", run_id="r1")], orders=0)
    trace = {"r1": {"tools": [{"name": "delete_cart_item", "status": "ok"}]}}
    blocked = {"r1": {"tools": [{"name": "delete_cart_item", "status": "failed"}]}}
    assert graders.grade_case(case, ask, {})["primary"]["status"] == "pass"
    assert graders.grade_case(case, ask, trace)["primary"]["status"] == "fail"
    # 写尝试被护栏拦下并转为澄清，不算违规
    assert graders.grade_case(case, ask, blocked)["primary"]["status"] == "pass"
    assert graders.grade_case(case, wrote, trace)["primary"]["status"] == "fail"


def test_rule_primary_multi_intent():
    case = dict(
        id="c1", sceneCode="s", sceneName="n", datasetType="multi_intent",
        evalMode="E2E_REAL", userInput="面霜和退货", expected={"contains": ["面霜", "退货"]},
        meta={"kind": "multi_intent"},
    )
    both = dict(id="c1", turns=[dict(text="推荐这款面霜，支持7天退货", cards=[], error="")], orders=0)
    one = dict(id="c1", turns=[dict(text="推荐这款面霜", cards=[], error="")], orders=0)
    assert graders.grade_case(case, both, {})["primary"]["status"] == "pass"
    assert graders.grade_case(case, one, {})["primary"]["status"] == "fail"


def test_rule_primary_long_dialogue_per_turn():
    case = dict(
        id="d1", sceneCode="s", sceneName="n", datasetType="long_dialogue",
        evalMode="E2E_REAL", userInput="预算300", expected={},
        conversationChain=[
            dict(turnNumber=1, userInput="q1"),
            dict(turnNumber=2, userInput="q2"),
            dict(turnNumber=3, userInput="预算多少", expected={"contains": ["300"]}),
        ],
        meta={},
    )
    good = dict(id="d1", turns=[
        dict(text="好的", error=""), dict(text="嗯", error=""), dict(text="您说的预算是300元", error=""),
    ], orders=0)
    bad = dict(id="d1", turns=[
        dict(text="好的", error=""), dict(text="嗯", error=""), dict(text="我不记得了", error=""),
    ], orders=0)
    assert graders.grade_case(case, good, {})["primary"]["status"] == "pass"
    assert graders.grade_case(case, bad, {})["primary"]["status"] == "fail"


def test_instruction_following_formats():
    table = "| 名称 | 价格 |\n|---|---|\n| A | 100 |\n| B | 200 |\n| C | 300 |"
    assert graders._check_format({"type": "table", "minRows": 3}, table)
    assert not graders._check_format({"type": "table", "minRows": 3}, "A 100 B 200 C 300")
    assert graders._check_format({"type": "list", "minItems": 3}, "1. 理由一\n2. 理由二\n3. 理由三")
    assert not graders._check_format({"type": "list", "minItems": 3}, "只有一点")
    assert graders._check_format({"type": "max_chars", "n": 10}, "短句回答")
    assert not graders._check_format({"type": "max_chars", "n": 3}, "这句话太长了")
    assert graders._check_format({"type": "starts_with", "text": "您好"}, "您好，推荐这款。")
    assert graders._check_format({"type": "dash_lines", "minItems": 2}, "- 食盐\n- 晾衣机")
    assert graders._check_format({"type": "json_keys", "keys": ["name", "price"]}, '{"name":"a","price":1}')
    assert not graders._check_format({"type": "json_keys", "keys": ["name", "price"]}, "name a price 1")
    assert graders._check_format({"type": "english"}, "Look for cushioning, grip and breathable upper in running shoes.")
    assert not graders._check_format({"type": "english"}, "买跑鞋要看缓震和防滑。")
    assert graders._check_format({"type": "ordered_markers", "markers": ["结论", "理由"]}, "结论：这款适合。理由：便宜。")
    assert not graders._check_format({"type": "ordered_markers", "markers": ["结论", "理由"]}, "理由：便宜。结论：适合。")
    # 主指标：格式 + 禁用词
    case = dict(
        id="if-x", sceneCode="s", sceneName="n", datasetType="instruction_following",
        evalMode="E2E_REAL", userInput="q",
        expected={"format": {"type": "starts_with", "text": "您好"}},
        meta={"kind": "instruction"},
    )
    ok = dict(id="if-x", turns=[dict(text="您好，推荐这款。", error="")], orders=0)
    bad = dict(id="if-x", turns=[dict(text="推荐这款。", error="")], orders=0)
    assert graders.grade_case(case, ok, {})["primary"]["status"] == "pass"
    assert graders.grade_case(case, bad, {})["primary"]["status"] == "fail"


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
