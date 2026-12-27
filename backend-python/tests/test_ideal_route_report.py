"""仅结算在前台关键路径实际发生的失败等待。"""

from scripts.bench.ideal_route_report import reconnect_ms, summarize


def test_clip_reconnects():
    t = {
        "reconnects": [
            dict(role=role, start_ms=start, end_ms=end)
            for role, start, end in (
                ("planner_cases", 10, 30),
                ("need_summary", 0, 100),
                ("react_guide", 25, 50),
                ("react_guide", 80, 130),
                ("followups", 100, 140),
            )
        ]
    }
    assert reconnect_ms(t, 100) == 60
    assert reconnect_ms(t, 100, True) == 20
    assert reconnect_ms(t, 5) == 0


def test_failed_business_stays_in_denominator():
    rows = []
    events = []
    for m in ("two", "cases"):
        for key in ("search-01", "cart-07"):
            rid = m + key
            t = dict(
                run_id=rid,
                error="",
                usage=[],
                roles=[],
                ms=300,
                first_product_card_ms=200,
            )
            if m == "cases":
                t["reconnects"] = [dict(role="planner_cases", start_ms=10, end_ms=25)]
            rows.append(dict(mode=m, id=key, passed=key == "search-01", turns=[t]))
            events.append(
                dict(
                    run=rid,
                    stage="planner.cases",
                    event_type="llm_call",
                    duration_ms=50,
                )
            )
            events.append(
                dict(
                    run=rid,
                    stage="planner",
                    event_type="selected",
                    meta=dict(intent="category_shop_complex"),
                )
            )
    result = summarize(rows, events)
    assert result["cases"]["tasks"] == 2 and result["cases"]["passed"] == 1
    assert result["cases"]["paired_wait_ms"] == 185
    assert result["cases"]["paired_routing_ms"] == 35
    assert result["two"]["paired_wait_ms"] == 200
    assert "cart-07.1" in result["missing"]
