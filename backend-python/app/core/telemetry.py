"""将请求级追踪回调传到异步子任务和 asyncio.to_thread 的检索线程。"""

import logging
from contextvars import ContextVar
from time import monotonic

current_trace = ContextVar("current_trace", default=None)


def elapsed(start):
    return int((monotonic() - start) * 1000)


async def record(stage, event, meta, ms=0, **details):
    if sink := current_trace.get():
        try:
            await sink(stage, event, meta, ms, **details)
        except Exception:
            logging.getLogger(__name__).warning(
                "追踪写入失败 stage=%s event=%s", stage, event
            )
