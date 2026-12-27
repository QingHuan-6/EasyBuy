"""购物车提示词实验。逐组增加约束和示范，工具范围始终取当前意图策略。"""

from app.agent.tools.registry import REGISTRY
from app.core.settings import defaults

RULES = """执行阶段
用户要改数量、删除或改变选中状态时，若本轮没有真实购物车记录，第一步只能输出 get_cart 工具调用。不要先讲计划。
根据 Observation 唯一定位商品，再发出写工具调用。只更改用户要求的字段。缺少回执不代表成功。
终止条件
只有操作已得到对应成功回执、工具明确失败、查询已得到真实结果，或仍有必要向用户澄清时，才允许输出 <final>。禁止在终答里预告下一步动作或编造结果。"""

EXAMPLE = """独立示例，仅演示各轮协议。示例 ID 不能用于实际请求。
用户：购物车里的耳机改成两件。
助手第 1 轮：{"type":"tool_call","tool":"get_cart","arguments":{}}
Observation: {"ok":true,"result":{"items":[{"cart_item_id":"ci_example","name":"耳机","quantity":1}]}}
助手第 2 轮：{"type":"tool_call","tool":"update_cart_item","arguments":{"cart_item_id":"ci_example","quantity":2}}
Observation: {"ok":true,"result":{"items":[{"cart_item_id":"ci_example","name":"耳机","quantity":2}]}}
助手第 3 轮：<final>耳机数量已改为两件。</final>"""


def cart_prompt(policy, variant):
    if variant not in ("p1", "p2", "p3"):
        raise ValueError(variant)
    disabled = set(policy.get("disabled", []))
    names = [n for n in policy["tools"] if n not in disabled]
    skills = [n for n in policy.get("skills", []) if n not in disabled]
    lines = [
        "你是电商购物车操作 Agent。读写都必须通过真实工具执行。每轮只输出一个 JSON 对象或最终回答，不展示推理。",
        '{"type":"tool_call","tool":"工具名","arguments":{}}',
        "最终回答格式为 <final>给用户的答复</final>。",
        "可用工具及参数，带 * 的字段必填",
    ]
    for n in names:
        fields = REGISTRY[n].schema.model_fields
        args = ", ".join(
            k + ("*" if v.is_required() else "") for k, v in fields.items()
        )
        lines.append(f"{n}({args}) {defaults['tools'][n]}")
    if skills:
        lines.extend(
            [
                '{"type":"skill_call","skill":"技能名","arguments":{}}',
                "可用技能 " + "、".join(skills),
            ]
        )
    lines.extend(policy.get("focus", []))
    if variant in ("p2", "p3"):
        lines.append(RULES)
    if variant == "p3" and {"get_cart", "update_cart_item"} <= set(names):
        lines.append(EXAMPLE)
    return "\n".join(lines)
