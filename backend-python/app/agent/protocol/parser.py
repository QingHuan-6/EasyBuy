"""一个模型轮次只接受一个动作。写操作必须是独立、完整的标准调用。"""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.policy import writes
from app.agent.tools.registry import REGISTRY

# 恢复范围显式列举，新增工具不会自动获得宽松解析权限。
RECOVERABLE = (
    frozenset({"search_products", "search_knowledge", "get_cart"}) - writes.keys()
)


class Action(BaseModel):
    """仅验证调用外层。业务参数由当前工具自己的 Pydantic 模型验证。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["tool_call", "skill_call"]
    tool: str | None = None
    skill: str | None = None
    arguments: dict = Field(default_factory=dict)


def unique(pairs):
    """拒绝同一对象中出现重复键，防止后一个值悄悄覆盖前一个值。"""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def invalid(value):
    """禁止 JSON 标准之外的 NaN 和 Infinity。"""
    raise ValueError("non-finite number")


decoder = json.JSONDecoder(object_pairs_hook=unique, parse_constant=invalid)
# 先跳过合法字符串，防止清除商品名称中的逗号。
tokens = re.compile(r'"(?:[^"\\]|\\.)*"|,(?=\s*[\]}])')


def tagged(s):
    """仅接受完整的 Qwen 标签调用，禁止重复参数、嵌套标签和隐式补齐。"""
    m = re.fullmatch(
        r"<tool_call>\s*<function=(\w+)>\s*(.*?)\s*</function>\s*</tool_call>", s, re.S
    )
    if not m or m[1] not in RECOVERABLE:
        raise ValueError()
    args = {}
    body = m[2]
    while body:
        p = re.match(r"<parameter=(\w+)>([^<>]*)</parameter>\s*", body)
        if not p or p[1] in args:
            raise ValueError()
        value = p[2].strip()
        args[p[1]] = value if p[1] == "query" else decoder.decode(value)
        body = body[p.end() :]
    return dict(type="tool_call", tool=m[1], arguments=args)


def extract(raw):
    """按完整 JSON、标签、单候选提取、只去尾逗号的顺序尝试，不猜测参数。"""
    if len(raw) > 65536:
        raise ValueError()
    s = raw.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", s, re.S | re.I)
    if fence:
        s = fence[1]
    try:
        return decoder.decode(s), "fence" if fence else "strict"
    except json.JSONDecodeError:
        pass
    if s.startswith("<tool_call>"):
        return tagged(s), "tag"
    if re.search(r"</?(?:final|tool_call|function|parameter)\b", s, re.I):
        raise ValueError()
    start = s.find("{")
    if start < 0 or re.search(r"[\[\]}]", s[:start]):
        raise ValueError()
    candidate = s[start:]
    mode = "extract"
    try:
        obj, end = decoder.raw_decode(candidate)
    except json.JSONDecodeError:
        candidate = tokens.sub(lambda m: "" if m[0] == "," else m[0], candidate)
        obj, end = decoder.raw_decode(candidate)
        mode = "trailing_comma"
    if re.search(r"[{}\[\]]", candidate[end:]):
        raise ValueError()
    return obj, mode


def parse_action(raw, allowed):
    """解析完整的一轮输出，返回动作或终答文本以及解析方式。

    allowed 来自当前意图策略，必须同时命中工具注册表。仅白名单查询能
    走容错路径。解析通过只表示参数格式正确，授权和防重仍由 ToolPolicy 执行。
    """
    obj, mode = extract(raw)
    if not isinstance(obj, dict):
        raise ValueError()
    if obj.get("type") == "final" and mode in {"strict", "fence"}:
        text = obj.get("answer") or obj.get("content") or obj.get("text")
        if (
            not isinstance(text, str)
            or not text.strip()
            or {"tool", "skill", "arguments"} & obj.keys()
        ):
            raise ValueError()
        return text, mode
    a = Action.model_validate(obj)
    key = "tool" if a.type == "tool_call" else "skill"
    name = obj.get(key)
    if (
        not name
        or ("tool" in obj and "skill" in obj)
        or name not in allowed
        or name not in REGISTRY
    ):
        raise ValueError()
    if mode not in {"strict", "fence"} and name not in RECOVERABLE:
        raise ValueError()
    schema = REGISTRY[name].schema
    if set(a.arguments) - schema.model_fields.keys():
        raise ValueError()
    schema.model_validate(a.arguments, strict=True)
    return obj, mode
