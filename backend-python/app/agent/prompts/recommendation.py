"""只在新版无品牌品类检索成功后补充当前轮的交付要求。"""

CARD_RULE = """
用户明确要求推荐或展示商品时，先展示符合原话的现货，再按需追问。用户指定的展示数量优先于默认的一款，“几款”选 2 至 3 款有差异的商品，符合条件的不足时只展示实际符合的。每款按展示顺序写一句简短理由，紧跟 <item>真实商品ID</item>，ID 必须来自本次 items。
未指定的偏好可在展示后再问。不得放宽用户明确的预算、排除条件或必需属性。没有可确认符合条件的商品时，只说明缺口或澄清，不挂卡。用户只问知识或明确不需要推荐时，不主动挂卡。"""


def recommendation_hint(observation):
    """相关性通过只代表可以选品，具体约束仍需模型对照原话核实。"""
    result = observation.get("result") or {}
    if (
        observation.get("tool") == "search_products"
        and observation.get("ok")
        and result.get("relevance_status") == "ok"
        and result.get("items")
    ):
        return CARD_RULE
    return ""
