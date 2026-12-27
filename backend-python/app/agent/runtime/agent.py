"""管理一次 Agent 执行的状态、工具调度和取消信号。"""

import asyncio
import time

from pydantic import ValidationError

from .events import EventBus, call
from .loop import run_loop
from .state import State


class Agent:
    """每次执行使用独立实例。模型流输出文本片段或工具请求字典。

    transform 负责调整上下文，convert 将消息转换为模型协议。
    before 可在调用前拒绝执行，after 可处理工具返回值。钩子支持同步或异步函数。
    """

    def __init__(
        self,
        stream,
        tools,
        *,
        max_turns=8,
        transform=lambda x: x,
        convert=lambda x: x,
        before=lambda *_: True,
        after=lambda name, result: result,
    ):
        self.stream = stream
        self.tools = {t.name: t for t in tools}
        self.state = State()
        self.max_turns = max_turns
        self.transform, self.convert = transform, convert
        self.before, self.after = before, after
        self.events = EventBus()
        self.task = None

    def subscribe(self, callback):
        """注册事件回调，返回取消该订阅的函数。"""
        return self.events.subscribe(callback)

    async def emit(self, kind, **data):
        """将事件与当前模型轮次关联，等待所有订阅者依次处理。"""
        await self.events.publish(kind, self.state.turn, **data)

    def abort(self):
        """设置停止标记，并尝试取消外部运行任务。工作线程中已开始的交易不会自动回滚。"""
        self.state.stopped.set()
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()

    def steer(self, text):
        """追加优先指令。若本轮工具尚未调度，循环会跳过这批工具并重新请求模型。"""
        self.state.steering.append(text)

    def follow_up(self, text):
        """暂存后续问题，等当前请求无需继续调用工具且没有优先指令时再处理。"""
        self.state.pending.append(text)

    def guard(self):
        """在模型与工具调用的边界检查停止标记，通过 CancelledError 退出。"""
        if self.state.stopped.is_set():
            raise asyncio.CancelledError()

    async def execute(self, action):
        """解析单个动作，校验参数并执行钩子，返回可追加到上下文的工具消息。

        参数校验失败和 ValueError 会转为失败结果。取消信号及其他未处理异常继续向上传播。
        """
        self.guard()
        name = action.get("tool") or action.get("skill") or ""
        tool = self.tools.get(name)
        start = time.monotonic()
        await self.emit("tool_execution_start", name=name)
        try:
            if not tool:
                if name == "invalid_protocol" and action.get("retry_protocol"):
                    raise ValueError(
                        "未执行操作。只返回一个已授权工具的完整 JSON 对象，核对参数类型与范围，不附带解释或其他调用。未收到成功回执不得声称操作成功。"
                    )
                raise ValueError("不可用的工具")
            args = tool.schema.model_validate(action.get("arguments", {})).model_dump(
                exclude_none=True
            )
            if not await call(self.before, name, args):
                raise ValueError("本次请求未授权该操作")
            self.guard()
            result = await call(tool.invoke, args)
            result = await call(self.after, name, result)
        except ValidationError:
            result = {"ok": False, "message": "工具参数不符合定义"}
        except ValueError as ex:
            result = {"ok": False, "message": str(ex)[:180]}
        await self.emit(
            "tool_execution_end",
            name=name,
            arguments=action.get("arguments", {}),
            result=result,
            duration_ms=int((time.monotonic() - start) * 1000),
        )
        return dict(role="tool", name=name, content=result)

    async def batch(self, actions):
        """仅当整批动作均为已注册的只读工具时并发执行，返回顺序与请求顺序一致。"""
        # 写操作可能依赖前一个动作的结果。未知工具和以 skill 字段提交的动作也走串行分支。
        if any(
            not self.tools.get(a.get("tool")) or self.tools[a["tool"]].write
            for a in actions
        ):
            return [await self.execute(a) for a in actions]
        tasks = [asyncio.create_task(self.execute(a)) for a in actions]
        try:
            return await asyncio.gather(*tasks)
        finally:
            # gather 遇到异常时其余任务可能还在运行，取消后再次等待以完成清理。
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self, messages):
        """从给定消息开始执行，返回最后一轮的回答文本。"""
        return await run_loop(self, messages)
