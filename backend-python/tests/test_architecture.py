"""Enforce boundaries on source imports, including imports inside functions."""

import ast
import re
from importlib.util import resolve_name
from pathlib import Path

import pytest

from app.agent.policy import ToolPolicy

ROOT = Path(__file__).resolve().parents[1] / "app"


def dependencies(path):
    package = ".".join(("app", *path.relative_to(ROOT).parts[:-1]))
    for node in ast.walk(ast.parse(path.read_text("utf8"))):
        if isinstance(node, ast.Import):
            yield from (item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                yield module + "." + item.name


def test_runtime_has_no_shop_dependency():
    for file in (ROOT / "agent/runtime").glob("*.py"):
        for name in dependencies(file):
            if name.startswith("app.agent.runtime."):
                continue
            assert not name.startswith(("app.", "fastapi", "pymysql", "httpx")), name


def test_dependency_direction():
    for path in ROOT.rglob("*.py"):
        layer = path.relative_to(ROOT).parts[0]
        for name in dependencies(path):
            if layer not in {"httpapi", "main.py"}:
                assert not name.startswith(
                    ("fastapi", "starlette", "app.httpapi.", "app.main.")
                ), (path, name)
            if layer in {
                "domain",
                "core",
                "store",
                "commerce",
                "rag",
            } and name.startswith("app."):
                allowed = {
                    "domain": {"domain"},
                    "core": {"core"},
                    "store": {"core", "store"},
                    "commerce": {"core", "store", "commerce"},
                    "rag": {
                        "core",
                        "store",
                        "rag",
                        "configcenter",
                        "retrievalconfig",
                        "objectstore",
                        "llm",
                    },
                }
                assert name.split(".")[1] in allowed[layer] | {"domain"}, (path, name)


def test_no_sql_in_routes():
    for path in (ROOT / "httpapi").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not re.match(
                    r"\s*(select\s+.+\s+from|update\s+\w+\s+set|insert into|delete from)\b",
                    node.value,
                    re.I | re.S,
                ), path


def test_tool_policy_is_per_turn():
    args = {"product_id": "p_1"}
    policy = ToolPolicy("把第一款加入购物车")
    with pytest.raises(ValueError, match="确认商品"):
        policy.check("add_cart_item", args, [])
    policy.check("add_cart_item", args, ["p_1"])
    with pytest.raises(ValueError, match="重复"):
        policy.check("add_cart_item", args, ["p_1"])
    ToolPolicy("把第一款加入购物车").check("add_cart_item", args, ["p_1"])
    for _ in range(4):
        policy.check("search_products", {}, [])
    with pytest.raises(ValueError, match="上限"):
        policy.check("search_products", {}, [])
