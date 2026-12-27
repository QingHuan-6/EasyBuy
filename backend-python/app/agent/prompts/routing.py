"""单次分类只生成一个意图，路由与层级由服务端映射，避免模型输出矛盾字段。"""

GUIDE = {
    "product_deep": ("P1", "None"),
    "compare_decide": ("P2", "None"),
    "outfit_styling": ("P3", "None"),
    "category_shop_brand": ("P4", "P4A"),
    "category_shop_no_brand": ("P4", "P4B"),
    "category_shop_complex": ("P4", "P4C"),
    "scene_solution": ("P5", "None"),
    "open_explore": ("P6", "None"),
}
SERVICES = frozenset(
    {
        "cart_service",
        "order_service",
        "coupon_service",
        "review_service",
        "after_sales_service",
        "account_service",
        "navigation_service",
        "chitchat",
        "unsupported",
    }
)

INTENT_RULES = """明确业务操作优先于选品。打开页面 navigation_service，购物车查询、加购、改数量、勾选、删除车内商品或局部结算 cart_service，订单与物流 order_service，优惠券与活动 coupon_service，评价 review_service，售后退款发票 after_sales_service，账户地址 account_service，寒暄 chitchat，无关任务 unsupported。
选品按以下顺序判断。具体商品或型号咨询 product_deep，多候选对比 compare_decide，服饰搭配 outfit_styling，明确品类推荐按预算、价格、多条件或换一批选 category_shop_complex，否则有品牌或店铺选 category_shop_brand，无品牌选 category_shop_no_brand。跨品类场景方案 scene_solution，无明确品类的探索 open_explore。"""

SINGLE_INTENT = (
    """按本轮用户的主要需求选一个意图，历史记录只能用于理解指代。只返回 JSON 对象 {"intent":"意图名"}。不确定时返回 {"intent":"fallback"}。
"""
    + INTENT_RULES
)
