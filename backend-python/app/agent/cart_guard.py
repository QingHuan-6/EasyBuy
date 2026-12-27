"""以用户原话和本轮购物车快照限制写入范围，模型槽位只能收紧权限。"""

import re

from app.agent.policy import writes

EDIT = {"delete_cart_item", "update_cart_item"}
NUMBERS = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
NUMBER = r"(?:[0-9]+|[一二两三四五六七八九十]+)"


def number(s):
    if s.isdecimal():
        return int(s)
    return NUMBERS.get(s)


def quantity(q):
    found = re.findall(
        r"(?:改为|改成|调为|调成|设为|设成|变为|数量为|数量到|要|留)\s*("
        + NUMBER
        + r")|(?<!第)("
        + NUMBER
        + r")\s*(?:件|份|个|袋|盒|包|瓶|双|条|套)",
        q,
    )
    nums = {number(a or b) for a, b in found}
    if len(nums) == 1:
        return nums.pop()


_BOUNDARY = re.compile(
    r"购物车(?:里|中|里面)?的?|车里(?:的)?|帮我|请把|那块|那个|这个|"
    r"取消勾选|取消选中|去掉勾选|勾选|选中|数量|我要|改成|调成|改为|调为|设为|"
    r"暂时用不上|先不买|不买了|不要了|删掉|删除|移除|去掉|拿掉|清掉|"
    r"一起|以及|还有|[把将和都只、，,。；;\s]"
)


def _matches(word, name):
    if word in name:
        return True
    if word == "电视机" and "彩电" in name:
        return True
    # 标题可能在品类与子类之间插入品牌或规格。两段均须按序命中。
    return any(
        word[:i] in name and word[i:] in name.split(word[:i], 1)[1]
        for i in range(2, len(word) - 1)
    )


def resolve(q, items):
    """解析原话中的目标条目。返回 (ids, parsed)。

    parsed=False 表示措辞无法解析出任何目标（词表未覆盖），与“命中多个候选”
    的歧义（parsed=True、ids 为空）区分开，后者仍拒绝执行。
    """
    result = set()
    for ordinal in re.findall("第(" + NUMBER + ")(?:件|个|款|条|项)", q):
        pos = number(ordinal)
        if not pos or pos > len(items):
            return set(), True
        result.add(items[pos - 1]["cartItemId"])
    for phrase in _BOUNDARY.split(q):
        if (
            len(phrase) < 2
            or len(phrase) > 64
            or re.fullmatch(NUMBER + "(?:件|个|份)?", phrase)
        ):
            continue
        matches = {
            item["cartItemId"] for item in items if _matches(phrase, item["name"])
        }
        if len(matches) > 1:
            return set(), True
        result.update(matches)
    return result, bool(result)


def targets(q, items):
    """只认明确的序号或唯一商品名称片段，重名或多种规格不能猜。"""
    return resolve(q, items)[0]


def _mentions_item(q, items):
    """原话与任一商品名有至少 2 字的词面重叠，视为存在目标线索。"""
    text = "".join(item["name"].lower() for item in items)
    q = q.lower()
    return any(q[i : i + 2] in text for i in range(len(q) - 1))


def check(q, action, name, args, items):
    if name not in EDIT:
        return
    cid = args["cart_item_id"]
    snapshot = {item["cartItemId"] for item in items}
    if cid not in snapshot:
        raise ValueError("无法唯一确认目标，请说明购物车商品名称或序号。")
    ids, parsed = resolve(q, items)
    if not parsed and len(snapshot) > 1 and not _mentions_item(q, items):
        # 购物车有多件、原话又没提到任何商品线索（如“帮我取消勾选/删掉”）：
        # 按“追问 > 猜测”的口径先澄清，不替用户决定操作哪一件。
        raise ValueError("请说明要操作哪件商品（可提供商品名称或序号）。")
    if parsed and (
        cid not in ids
        or (
            len(ids) > 1
            and (
                not re.search("都|一起|和|、|以及", q)
                or re.search("不|别|留|除外|或者", q)
            )
        )
    ):
        raise ValueError("无法唯一确认目标，请说明购物车商品名称或序号。")
    # parsed=False 时原话超出词表，信任模型从本轮购物车快照中选择的条目，
    # 仍须通过下面的动作、字段与数量校验；命中多个候选仍拒绝。
    if name == "delete_cart_item":
        if action not in (None, "remove") or re.search("勾选|选中", q):
            raise ValueError("未授权删除")
        return
    if parsed and len(ids) != 1:
        raise ValueError("请逐件确认要修改的商品。")
    deselect = bool(re.search("取消(?:勾选|选中)|去掉勾选|(?:勾选|选中)去掉", q))
    select = bool(re.search("勾选|选中", q))
    if select:
        if (
            action not in (None, "deselect" if deselect else "select", "update")
            or args.get("selected") is not (not deselect)
            or "quantity" in args
        ):
            raise ValueError("本次只允许指定的勾选操作。")
    elif (
        action not in (None, "update")
        or "selected" in args
        or "quantity" not in args
        or args["quantity"] != quantity(q)
    ):
        raise ValueError("请确认要修改的商品数量。")


def needs_receipt(intent, q, action):
    if intent == "cart_service":
        return action in {
            "add",
            "remove",
            "select",
            "deselect",
            "update",
            "checkout",
        } or bool(
            re.search(
                "删|去掉|拿掉|不要了|移除|勾选|选中|加购|加入|改成|调成|改为|修改|结算|清空",
                q,
            )
        )
    return (
        intent in {"order_service", "coupon_service", "review_service"}
        and action not in {"view", "track", "none"}
        and any(re.search(p, q) for k, p in writes.items() if k not in EDIT)
    )


def claims_change(text):
    return bool(
        re.search(
            r"(?:已|成功|帮你|帮您).{0,60}(?:删除|移除|加入|加购|勾选|修改|调整|改为|改成|清空|下单|支付|结算)|(?:删除|加购|移除|修改|勾选|下单|支付|结算)(?:完成|成功|好了)",
            text,
        )
    )


def summary(name, args, items, result):
    target = next(
        (x["name"] for x in items if x["cartItemId"] == args.get("cart_item_id")), ""
    )
    if name == "delete_cart_item":
        return f"已删除「{target}」。"
    if name == "update_cart_item":
        if "quantity" in args:
            return f"已将「{target}」改为{args['quantity']}件。"
        return ("已勾选" if args["selected"] else "已取消勾选") + f"「{target}」。"
    if name == "checkout":
        return f"已创建 {len(result['items'])} 个待支付订单。"
    return {
        "add_cart_item": "已加入购物车。",
        "pay_order": "已支付。",
        "cancel_order": "已取消订单。",
        "confirm_receipt": "已确认收货。",
        "claim_coupon": "已领取优惠券。",
        "create_product_review": "已提交评价。",
    }[name]
