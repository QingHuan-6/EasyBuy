"""组装导购提示词，并在模型输出与运行时消息之间转换 ReAct 协议。"""

import os
import re

from app.agent.prompts.recommendation import recommendation_hint
from app.core.settings import defaults
from app.core.values import js
from app.llm import parse


def system(p, plan, policy):
    """按意图填入工具说明和回答规则。模板中无法识别的占位符原样保留。"""
    variant = os.getenv("SHOP_CART_PROMPT", "p0")
    if plan["intent"] == "cart_service" and variant != "p0":
        from app.agent.prompts.cart import cart_prompt

        return cart_prompt(policy, variant)
    values = dict(
        intent_brief=plan["intent"],
        tool_call_protocol=p["tool_call_protocol"],
        available_tools="\n".join(
            t + " " + defaults["tools"].get(t, "") for t in policy.get("tools", [])
        ),
        available_skills=", ".join(policy.get("skills", [])),
        tool_focus="\n".join(policy.get("focus", [])),
        final_output_rules=p[
            "final_output_rules"
            if plan["route"] == "guide"
            else "non_guide_final_output_rules"
        ],
        intent_output_rules=p.get("intent." + plan["intent"], ""),
    )
    return re.sub(
        r"\{([a-z_]+)\}", lambda m: values.get(m[1], m[0]), p["main_template"]
    )


def convert(messages, *, recommend=False):
    """将内部工具消息编码为带 Observation 前缀的用户消息，供下一轮模型读取。"""
    return [
        dict(
            role="user",
            content="Observation:\n"
            + js(m["content"])
            + (
                recommendation_hint(m["content"])
                if recommend and isinstance(m["content"], dict)
                else ""
            )
            + "\n继续。调用工具输出 JSON，回答输出 <final>...</final>。",
        )
        if m["role"] == "tool"
        else m
        for m in messages
    ]


async def react_stream(chunks, *, allowed=None, trace=None):
    """从任意长度的模型分片中解析回答文本或单次工具请求。

    遇到 <final> 后逐段输出文本。其他内容等流结束后再按完整 JSON 解析，
    避免把尚未生成完的参数交给工具。协议错误会转成不可用的工具名，由运行时反馈失败。
    """
    buf = ""
    answer = False
    async for part in chunks:
        buf += part
        if not answer:
            if not buf.lstrip().startswith("<final>"):
                continue
            answer = True
            buf = buf.split("<final>", 1)[1]
        if "</final>" in buf:
            text = buf.split("</final>", 1)[0]
            if text:
                yield text
            return
        # 保留与 </final> 等长的尾部，下一片到达时仍能识别跨分片的结束标签。
        if len(buf) > 8:
            yield buf[:-8]
            buf = buf[-8:]
    if answer:
        if buf:
            yield buf
        return
    if allowed is not None:
        # allowed 为空集也要执行 V2 校验；只有 None 才走原版解析器。
        # 不直接重放生成结果，失败时由原运行时在剩余轮次中向模型反馈。
        from app.agent.protocol.parser import parse_action

        try:
            value, mode = parse_action(buf, allowed)
        except (ValueError, RecursionError, OverflowError):
            value = {
                "tool": "invalid_protocol",
                "arguments": {},
                "retry_protocol": True,
            }
            mode = "rejected"
        if trace is not None:
            trace["parse_mode"] = mode
        yield value
        return
    try:
        x = parse(buf)
        if x.get("type") == "final":
            yield str(x.get("answer") or x.get("content") or x.get("text") or "")
        elif x.get("type") in ("tool_call", "skill_call") and isinstance(
            x.get("tool") or x.get("skill"), str
        ):
            yield x
        else:
            raise ValueError()
    except (ValueError, AttributeError):
        yield {"tool": "invalid_protocol", "arguments": {}}
