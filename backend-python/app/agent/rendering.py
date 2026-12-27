"""将模型的结构化标签解析为文本、商品卡片和其他客户端内容块。"""

import json
import re


class AnswerRenderer:
    """同一次回答共享候选商品和已发送 ID，防止模型重复输出同一张商品卡片。"""

    def __init__(self, send):
        self.send = send
        self.cards = {}
        self.emitted = set()
        self.buffer = ""
        self.visible_text = []

    async def text(self, value):
        """同时发送结构化文本和纯文本增量。会话层只从 text_delta 累积正文。"""
        if value:
            self.visible_text.append(value)
            await self.send("content_delta", part=dict(type="text", content=value))
            await self.send("text_delta", delta=value)

    async def render(self, chunk, last=False):
        """消费一个文本分片，暂存尚未闭合的标签。

        一次分片可能只有半个标签，也可能包含多个内容块。模型消息结束时传入
        last=True，丢弃残缺标签，防止内部标记进入下一轮的回答。
        """
        self.buffer += chunk
        while self.buffer:
            i = self.buffer.find("<")
            if i < 0:
                await self.text(self.buffer)
                self.buffer = ""
                break
            if i:
                await self.text(self.buffer[:i])
                self.buffer = self.buffer[i:]
            tag = re.match(r"<([^>]+)>", self.buffer)
            if not tag:
                if last:
                    self.buffer = ""
                break
            name = tag[1].strip().lower()
            titles = {
                "coupon_list": "优惠券",
                "discount_preview": "优惠试算",
                "review_summary": "评价摘要",
                "after_sales_policy": "售后规则",
                "navigation_action": "页面入口",
            }
            if name not in titles and name not in ("item", "buyer"):
                self.buffer = self.buffer[tag.end() :]
                continue
            end = re.search(r"</" + name + r">", self.buffer, re.I)
            if not end:
                if last:
                    self.buffer = ""
                break
            body = self.buffer[tag.end() : end.start()].strip()
            self.buffer = self.buffer[end.end() :]
            # 商品详情只从本次工具返回的候选中取。buyer 标签及其内容会被消费但不展示。
            if name == "item":
                if body in self.cards and body not in self.emitted:
                    self.emitted.add(body)
                    await self.send(
                        "content_delta",
                        part=dict(type="product_card", product=self.cards[body]),
                    )
            elif name in titles:
                try:
                    obj = json.loads(body)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    block = {
                        k: obj[k]
                        for k in ("items", "summary", "action", "message")
                        if obj.get(k)
                    }
                    await self.send(
                        "block_delta",
                        block=dict(
                            block, type=name, title=obj.get("title") or titles[name]
                        ),
                    )
