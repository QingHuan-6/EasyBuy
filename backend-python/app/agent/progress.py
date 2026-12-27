"""面向客户端的执行记录，只展示实际发生的事件，不下发模型原文或工具参数。"""

from collections import deque

from app.domain.agent import ThoughtStep


_LABELS = {
    "search_products": "搜索商品",
    "search_image_products": "以图搜商品",
    "search_knowledge": "查询知识库",
    "get_cart": "查看购物车",
    "add_cart_item": "加入购物车",
    "update_cart_item": "更新购物车",
    "delete_cart_item": "移出购物车",
    "checkout": "结算",
    "list_orders": "查询订单",
    "cancel_order": "取消订单",
    "pay_order": "支付订单",
    "confirm_receipt": "确认收货",
    "claim_coupon": "领取优惠券",
    "create_product_review": "提交评价",
}


class ExecutionProgress:
    """每个请求独立维护最近四条记录。SSE 和会话存储使用同一份快照。"""

    def __init__(self, send):
        self.send = send
        self.lines = deque(maxlen=4)
        self.failed = False
        self.pending = 0
        self.waiting = False

    async def _publish(self, line, status):
        self.lines.append(line)
        self.waiting = status == "running"
        step = ThoughtStep(
            id="retrieve",
            title="执行记录",
            order=2,
            summary="\n".join(self.lines),
            status=status,
        )
        await self.send("thinking_delta", step=step.wire(), snapshot=True)

    async def turn(self, number):
        action = "分析任务" if number == 1 else "结合工具结果继续处理"
        await self._publish(f"第 {number} 轮 · {action}", "running")

    async def start(self, name):
        self.pending += 1
        await self._publish("正在" + _LABELS.get(name, "调用工具"), "running")

    async def finish(self, name, result, ms):
        self.pending = max(0, self.pending - 1)
        label = _LABELS.get(name, "工具调用")
        if not result["ok"]:
            self.failed = True
            # 未知异常可能含内部信息，只展示已知的业务原因。
            reason = result.get("message")
            detail = {
                "缺少当前操作授权": "未识别到明确授权，未执行",
                "检索次数已达上限": "已达本轮检索上限",
                "操作重复": "重复操作，已拦截",
                "请先确认商品": "需要先确认商品",
                "本轮仅允许查询": "当前仅允许查询",
                "请说明要操作哪件商品（可提供商品名称或序号）。": "目标不明确，需先确认商品",
                "请问您具体想怎么操作？可以说明商品名称或要做的事（如改数量、删除、取消勾选、结算）。": "动作不明确，需先确认需求",
            }.get(str(reason), "未完成，请核对结果")
            await self._publish(
                f"{label} · {detail}", "running" if self.pending else "failed"
            )
            return
        detail = "完成"
        if name in {"search_products", "search_image_products", "search_knowledge"}:
            items = result.get("result", {}).get("items")
            if isinstance(items, list):
                detail = f"返回 {len(items)} 条候选"
        await self._publish(
            f"{label} · {detail}（{ms} ms）",
            "running" if self.pending else ("failed" if self.failed else "done"),
        )

    async def close(self):
        if self.waiting or self.failed:
            await self._publish(
                "有步骤未完成，请核对回复" if self.failed else "本轮处理结束",
                "failed" if self.failed else "done",
            )
