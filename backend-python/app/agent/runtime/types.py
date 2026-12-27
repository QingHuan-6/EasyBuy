"""定义通用运行时与业务工具之间的调用约定。"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel


@dataclass(frozen=True)
class Tool:
    """schema 校验模型参数，invoke 接收校验后的字典，write 决定批次是否需要串行执行。"""

    name: str
    invoke: Callable
    schema: type[BaseModel]
    write: bool = False
