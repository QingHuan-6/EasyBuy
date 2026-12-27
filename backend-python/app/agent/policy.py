"""限制单条用户消息内的写操作和检索次数，覆盖该消息触发的所有模型轮次。"""

import re

from app.core.values import js

# 新增写工具时在此声明触发词。注册表也用这份清单决定批次是否串行执行。
writes = {
    "add_cart_item": "加购|加到|加入|放进|放到|放车|放购物车|拿.*车|再来",
    "update_cart_item": "改|调|选|件|份|结算|数量|再来|留|勾",
    "delete_cart_item": "删|移除|移出|清掉|清除|不要了|去掉|拿掉",
    "checkout": "结算|提交订单|下单|结账",
    "pay_order": "付款|支付",
    "cancel_order": "取消|撤单",
    "confirm_receipt": "确认收货",
    "claim_coupon": "领",
    "create_product_review": "评价|晒单|好评|差评",
}


_DESELECT = re.compile(r"取消(?:勾选|选中)|去掉勾选|(?:勾选|选中)去掉")
_DENY = r"不要|别|不想|不用|不必|先不|不能|不许|能否|怎么|如何|能不能"
# 含糊动作词：没有明确写操作关键词时，不猜具体动作，先请用户说明。
_VAGUE = re.compile(r"处理|弄一下|弄一弄|弄下|搞一下|搞下|操作|安排|整一下|整整")
CLARIFY_VAGUE = (
    "请问您具体想怎么操作？可以说明商品名称或要做的事（如改数量、删除、取消勾选、结算）。"
)


def _vague_request(q):
    return bool(_VAGUE.search(q))


def _update_scope(q):
    """只消除紧邻明确取消勾选指令的购买否定，不放宽删除、支付等操作。"""
    return re.sub(
        r"(?:暂时|先)?(?:不买了?|不要了|用不上了?)[，,。；;]\s*(?=(?:请|帮我)?(?:取消(?:勾选|选中)|去掉勾选))",
        "，",
        q,
    )


def authorized(name, q):
    """先排除否定、疑问等表达，再匹配写操作关键词。调用方应传入本轮用户原文。"""
    if name not in writes:
        return True
    if name in ("delete_cart_item", "cancel_order"):
        # “去掉勾选”和“取消勾选”本身都不表示删商品或撤销订单。
        q = _DESELECT.sub("", q)
    if name == "update_cart_item" and _DESELECT.search(q):
        q = _update_scope(q)
        # 同一分句内的否定不受商品名长度影响。
        if re.search(rf"(?:{_DENY})[^，,。；;！？!?\n]*(?:{_DESELECT.pattern})", q):
            return False
    if name == "update_cart_item":
        # “先别删，数量改成2件”只否定删除，不否定同一消息里的修改数量。
        q = re.sub(
            r"(?:先|暂时)?(?:不要|别|不用|不必)删(?:除|掉)?[^，,。；;！？!?\n]*[，,。；;]\s*",
            "",
            q,
        )
    if re.search(
        rf"({_DENY})(?:.{{0,5}}|[^，,。；;！？!?\n]*)(?:" + writes[name] + ")",
        q,
    ):
        return False
    if re.search(
        r"吗|么[？?]?$|[？?]|是否|什么|为何|为什么|有没|啥意思|能否|需要登录|失败|没成功",
        q,
    ):
        return False
    return bool(re.search(writes[name], q))


class ToolPolicy:
    """单次请求共享的策略状态。创建新请求时重新计数，跨请求防重由会话层处理。"""

    def __init__(self, query: str):
        self.query = query
        self.done = set()
        self.searches = 0
        self.read_only = False

    def check(self, name: str, args: dict, product_ids: list[str]) -> None:
        """校验调用并登记本次尝试，拒绝时抛出 ValueError。

        加购要求商品 ID 在本轮解析结果中。结算、支付各自最多尝试一次，
        其他写操作按工具名和序列化参数去重。所有检索工具共用四次调用额度。
        """
        if name in writes:
            if self.read_only:
                raise ValueError("本轮仅允许查询")
            key = (name, js(args))
            if not authorized(name, self.query):
                if _vague_request(self.query):
                    raise ValueError(CLARIFY_VAGUE)
                raise ValueError("缺少当前操作授权")
            if key in self.done:
                raise ValueError("操作重复")
            if name == "update_cart_item" and _DESELECT.search(self.query):
                # 对取消勾选只放行明确的布尔写入，复合操作需拆开确认。
                if args.get("selected") is not False:
                    raise ValueError("仅授权取消勾选")
                if args.get("quantity") is not None:
                    raise ValueError("未授权修改数量")
            if name == "add_cart_item" and args.get("product_id") not in product_ids:
                raise ValueError("请先确认商品")
            if name in ("checkout", "pay_order") and any(
                k[0] == name for k in self.done
            ):
                raise ValueError("已执行")
            # 在实际调用前登记。即使下游超时，也不自动重试可能已提交的写操作。
            self.done.add(key)
        if name.startswith("search_"):
            self.searches += 1
            if self.searches > 4:
                raise ValueError("检索次数已达上限")
