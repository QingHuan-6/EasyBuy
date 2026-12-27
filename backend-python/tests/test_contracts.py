"""Cross-language contracts and validation at the HTTP and tool boundaries."""

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import domain
from app.agent.intent import RouteDecision
from app.agent.memory.references import MemoryDecision
from app.agent.policy import writes
from app.agent.runtime import Agent
from app.agent.tools.registry import REGISTRY, SKILLS, TOOLS, bind
from app.core.settings import ROOT, defaults
from app.main import app


def test_go_type_and_field_contract():
    source = (ROOT / "backend/src/domain/types.go").read_text("utf8")
    assert set(domain.__all__) == set(re.findall(r"^type (\w+) ", source, re.M))
    for name, body in re.findall(r"type (\w+) struct \{(.*?)\n\}", source, re.S):
        model = getattr(domain, name)
        wire = set()
        for line in body.strip().splitlines():
            tokens = line.split()
            if len(tokens) == 1:
                parent = getattr(domain, tokens[0])
                assert issubclass(model, parent)
                wire.update(parent.model_json_schema()["properties"])
            else:
                tag = re.search(r'json:"([^",]+)', line)
                wire.add(tag[1] if tag else tokens[0])
        schema = model.model_json_schema()
        if "$ref" in schema:
            schema = schema["$defs"][schema["$ref"].split("/")[-1]]
        assert wire == set(schema["properties"]), name
    for enum in [domain.AccountRole, domain.RunStatus]:
        assert {v.value for v in enum} == set(
            re.findall(rf'\s{enum.__name__}\s*=\s*"([^"]+)"', source)
        )


def test_policy_and_tool_names():
    assert TOOLS.keys() == defaults["tools"].keys()
    assert SKILLS.keys() == defaults["skills"].keys()
    assert writes.keys() <= TOOLS.keys()
    policy = json.loads(
        defaults["prompts"]["agent.prompt.intent_tool_policy"]["content"]
    )
    for spec in policy.values():
        assert set(spec.get("tools", [])) <= TOOLS.keys()
        assert set(spec.get("skills", [])) <= SKILLS.keys()
    for name, definition in REGISTRY.items():
        assert definition.schema.model_json_schema()["type"] == "object", name


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("pay_order", {}),
        ("delete_cart_item", {"cart_item_id": " "}),
        ("add_cart_item", {"quantity": 2}),
        ("update_cart_item", {"cart_item_id": "c"}),
        ("create_product_review", {"order_id": "o", "order_item_id": "i", "rating": 6}),
        ("search_products", {"query": "手机", "negative": {"brands": "苹果"}}),
    ],
)
def test_invalid_calls_never_reach_handler(name, args):
    def unexpected(*a):
        pytest.fail("tool side effect before validation")

    agent = Agent(None, bind([name], unexpected))
    result = asyncio.run(agent.execute({"tool": name, "arguments": args}))
    assert result["content"]["ok"] is False


def test_invalid_llm_output():
    with pytest.raises(ValidationError):
        RouteDecision.model_validate({"route": "checkout"})
    with pytest.raises(ValidationError):
        MemoryDecision.model_validate({"referenced_product_ids": "p_1"})


def test_http_contract():
    client = TestClient(app)
    for data, code in [
        (b'{"username":[]}', 400),
        (b"{", 400),
        (b" " * (2**21 + 1), 413),
    ]:
        response = client.post(
            "/api/v1/auth/login",
            content=data,
            headers={"content-type": "application/json"},
        )
        assert response.status_code == code
        assert {"request_id", "message", "code"} == response.json().keys()
    spec = app.openapi()
    assert "requestBody" in spec["paths"]["/api/v1/cart/items"]["post"]
    assert "productId" in spec["components"]["schemas"]["ProductCard"]["properties"]
    assert "order_id" in spec["components"]["schemas"]["Order"]["properties"]
