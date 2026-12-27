"""保存运行时的消息历史、模型轮次和调度信号。"""

import asyncio
from collections import deque
from dataclasses import dataclass, field


@dataclass
class State:
    """每个实例独立创建队列和停止事件，避免不同请求共享可变状态。"""

    messages: list = field(default_factory=list)
    turn: int = 0
    running: bool = False
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    # 优先指令在下一轮开始时取出，普通追问先在 pending 中等待。
    steering: deque = field(default_factory=deque)
    pending: deque = field(default_factory=deque)
