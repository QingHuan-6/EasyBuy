"""LLM 评委输出解析测试（不调用模型）。"""

from scripts.eval.judge import parse_verdict


def test_parse_verdict_variants():
    assert parse_verdict('{"reasoning":"追问了","verdict":"pass"}') == {
        "reasoning": "追问了",
        "verdict": "pass",
    }
    assert parse_verdict('```json\n{"reasoning":"漏了一个","verdict":"FAIL"}\n```')[
        "verdict"
    ] == "fail"
    assert parse_verdict('{"reasoning":"不确定","verdict":"unknown"}')["verdict"] == "unknown"
    # 非法/缺失 verdict 统一降级为 unknown
    assert parse_verdict('{"reasoning":"x","verdict":"maybe"}')["verdict"] == "unknown"
    assert parse_verdict("不是 JSON")["verdict"] == "unknown"
    # 前后有说明文字时提取 JSON
    assert parse_verdict('结论如下：{"reasoning":"r","verdict":"pass"} 以上')["verdict"] == "pass"
