"""按订阅顺序派发运行时事件，支持同步和异步回调。"""

import inspect


async def call(fn, *args):
    """调用钩子，仅当返回值可等待时才执行 await。"""
    v = fn(*args)
    return await v if inspect.isawaitable(v) else v


class EventBus:
    """每个 Agent 独立持有订阅列表。回调按序执行，异常会传回事件发送方。"""

    def __init__(self):
        self.listeners = []

    def subscribe(self, callback):
        """登记回调，返回用于移除本次订阅的函数。"""
        self.listeners.append(callback)
        return lambda: self.listeners.remove(callback)

    async def publish(self, kind, turn, **data):
        """遍历订阅快照，回调期间新增或移除的订阅从下一次派发起生效。"""
        for callback in tuple(self.listeners):
            await call(callback, dict(type=kind, turn=turn, **data))
