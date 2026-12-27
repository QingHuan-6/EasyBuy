"""验证实验变量边界，不访问模型或数据库。"""

import json

from app.agent.model import system
from app.agent.prompts.cart import EXAMPLE, RULES, cart_prompt
from app.core.settings import defaults

p = {
    k.removeprefix("agent.prompt."): v["content"]
    for k, v in defaults["prompts"].items()
}
policies = json.loads(p["intent_tool_policy"])
cart = policies["cart_service"]


def test_prompt_ladder():
    p1, p2, p3 = [cart_prompt(cart, g) for g in ("p1", "p2", "p3")]
    assert p2 == p1 + "\n" + RULES
    assert p3 == p2 + "\n" + EXAMPLE
    assert "get_cart()" in p1 and "cart_item_id*" in p1
    assert "search_products" not in p3


def test_prompt_isolation(monkeypatch):
    plan = dict(route="guide", intent="category_shop_complex")
    original = system(p, plan, policies[plan["intent"]])
    monkeypatch.setenv("SHOP_CART_PROMPT", "p3")
    assert original == system(p, plan, policies[plan["intent"]])
    assert EXAMPLE in system(p, dict(route="non_guide", intent="cart_service"), cart)
    monkeypatch.delenv("SHOP_CART_PROMPT")
    assert EXAMPLE not in system(
        p, dict(route="non_guide", intent="cart_service"), cart
    )


def test_disabled_tool_has_no_example():
    assert EXAMPLE not in cart_prompt(dict(cart, disabled=["update_cart_item"]), "p3")
