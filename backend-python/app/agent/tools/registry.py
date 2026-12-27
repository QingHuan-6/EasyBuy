"""把业务工具与内置技能绑定到当前请求的运行时。"""

from functools import partial

from app.agent.policy import writes
from app.agent.runtime import Tool
from app.agent.skills import SKILLS
from app.store import receipts
from app.store.mysql import db

from . import cart, order, promotion, search

TOOLS = {**search.TOOLS, **cart.TOOLS, **order.TOOLS, **promotion.TOOLS}
REGISTRY = {**TOOLS, **SKILLS}


def bind(names, invoke):
    """仅绑定允许的名称。运行时先按 schema 校验参数，再调用绑定了工具名的回调。"""
    return [
        Tool(name, partial(invoke, name), REGISTRY[name].schema, name in writes)
        for name in sorted(names)
    ]


def execute(name, args, account, files):
    """按工具定义注入数据库连接与账号 ID，或直接传入登录账号和本轮附件。"""
    definition = REGISTRY[name]
    if not definition.transactional:
        return definition.handler(account, files, args)
    if name in writes and account.get("_run_id"):
        return receipts.execute(account, name, args, definition.handler)
    # 每次调用独立打开事务。账号身份始终取自服务端登录信息。
    with db() as d:
        return definition.handler(d, account["account_id"], args)
