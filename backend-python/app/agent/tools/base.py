"""定义工具共用的参数约束和业务处理函数描述。"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Quantity = Annotated[int, Field(ge=1, le=999)]


class NoArgs(BaseModel):
    pass


class Limited(BaseModel):
    limit: int = Field(default=5, ge=1, le=20)


class FilteredList(Limited):
    status: str | None = None


@dataclass(frozen=True)
class Definition:
    """描述参数模型、处理函数和事务边界。

    transactional 决定注册表是否为处理函数打开数据库事务。
    它与运行时 Tool.write 的用途不同，读取购物车也需要数据库连接。
    """

    schema: type[BaseModel]
    handler: Callable
    transactional: bool = True
