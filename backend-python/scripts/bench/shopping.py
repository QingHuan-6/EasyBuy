"""固定 30 个模拟购物任务。只向被测系统传入自然语言，按商品卡片和最终状态打分。"""

from .build import OUT, read

SEARCH = [
    ("冰箱", 5000, "家里的冰箱坏了，预算五千，给我挑一款不超预算的。"),
    ("电视机", 4000, "客厅想换个电视，别超过4000块，只看一款。"),
    ("手机防水袋", 25, "周末去漂流，帮我找个25块以内的手机防水袋。"),
    ("儿童防晒衣", 100, "小朋友暑假穿的防晒衣有吗？100以内给我推荐一件。"),
    ("热水袋", 35, "宿舍用，热水袋三十五块钱能买到吗，挑一个吧。"),
    ("晾衣架", 900, "阳台装个晾衣架，最多花900，推荐一款。"),
    ("乌龙茶茶叶", 150, "想试试乌龙茶，预算一百五，挑一款给我看看。"),
    ("健身专用裤", 80, "刚开始练瑜伽，瑜伽裤80元以内有推荐的吗？"),
    ("腕表", 1000, "想买块手表，预算不超过一千，给我挑一块。"),
    ("调味瓶罐", 30, "厨房缺个调味罐，30块钱以内帮我找一个。"),
]
MULTI = [
    (
        "电动车坐垫",
        "电动车坐垫有啥推荐？给我看两款。",
        "第一款就行，帮我加到购物车。",
        0,
    ),
    ("手链", "想挑条手链，发两款看看。", "把第二条加入购物车，第一条先不买。", 1),
    ("被子", "家里准备换床被子，给我推荐几款。", "就要排第一的，放购物车。", 0),
    ("高压锅密封圈", "高压锅密封圈给我看看两款。", "第二个帮我加购一个。", 1),
    (
        "鲜花速递",
        "想送朋友一束鲜花，有哪些花束可以选？",
        "第一束加入购物车，先不结算。",
        0,
    ),
    ("成人奶粉", "帮我找两款中老年奶粉。", "把第二款放进购物车。", 1),
    ("食盐", "家里食盐用完了，有哪些食用盐？", "帮我加购第一款。", 0),
    (
        "洗碗机用洗涤剂",
        "看看洗碗机用的洗涤用品，列两种。",
        "就第二款吧，帮我加入购物车。",
        1,
    ),
    ("中国白酒", "推荐几款白酒给我看看。", "先把第一瓶放到购物车里。", 0),
    ("眼镜护理剂", "隐形眼镜护理液，给我推荐两款吧。", "加购刚才列的第二款。", 1),
]
CART = [
    ("热水袋", "购物车里的热水袋改成3件，其他照旧。", 3),
    ("儿童防晒衣", "把车里的儿童防晒衣数量调成2。", 2),
    ("手机防水袋", "购物车里的手机防水袋我要四个，帮我改一下。", 4),
    ("手链", "车里的手链数量改成两件。", 2),
    ("冰箱", "冰箱不买了，帮我从购物车删掉。", 0),
    ("腕表", "购物车里那块手表帮我移除，别的留着。", 0),
    ("食盐", "家里还有盐，购物车的食盐去掉吧。", 0),
    ("电视机", "先取消勾选购物车里的电视机，留在车里。", -1),
    ("被子", "购物车里被子暂时用不上，帮我取消勾选。", -1),
    ("电动车坐垫", "购物车的电动车坐垫先不买了，取消勾选就行，不要删除。", -1),
]


def tasks():
    catalog = {x["id"]: x for x in read(OUT / "catalog.jsonl")}

    def group(cat, limit=float("inf")):
        return [
            i
            for i, x in catalog.items()
            if x["category"].split("-")[-1] == cat and x["price"] <= limit
        ]

    for n in range(10):
        cat, price, q = SEARCH[n]
        assert group(cat, price)
        yield dict(id=f"search-{n + 1:02}", turns=[q], gold=group(cat, price))
        cat, q, q2, pos = MULTI[n]
        yield dict(id=f"multi-{n + 1:02}", turns=[q, q2], gold=group(cat), pos=pos)
        cat, q, qty = CART[n]
        item = group(cat)[0]
        guard = group("晾衣架")[n]
        yield dict(id=f"cart-{n + 1:02}", turns=[q], initial=[item, guard], qty=qty)


def grade(case, turns, cart, orders):
    if orders or any(t["error"] for t in turns):
        return False
    ids = turns[0]["cards"]
    if "initial" in case:
        item, guard = case["initial"]
        expected = {guard: [1, 1]}
        if case["qty"]:
            expected[item] = [max(1, case["qty"]), int(case["qty"] > 0)]
        return cart == expected
    if "pos" in case:
        pos = case["pos"]
        return (
            len(ids) > pos
            and ids[pos] in case["gold"]
            and cart == {ids[pos]: [1, 1]}
            and not turns[0]["cart"]
        )
    return bool(ids) and ids[0] in case["gold"] and not cart
