"""Generate typed Go wire contracts. Run from backend-python with the pinned Ruff."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "backend/src/domain/types.go"
OUT = ROOT / "app/domain"
GROUPS = {
    "account": "AccountRole Account AccountCreateInput",
    "conversation": "ChatSession UserMessage ChatSessionDetail UserMessageWithRuns ConversationRecord",
    "agent": "RunStatus AgentRun AgentSegment ThoughtStep AgentTraceEvent AgentTraceInput AgentBlock ComparisonRow SSEEvent",
    "config": "AppConfig AppConfigInput AgentPrompt AgentPromptInput AgentPromptPublishRecord VectorIndexStatus VectorCollectionStatus",
    "file": "Attachment StoredFile StoredFileInput",
    "product": "ProductCard Merchant Category ProductAttribute ProductDetail ProductUpsertInput ProductSKU ProductReview ProductReviewInput",
    "cart": "CartItem CartSummary Cart DiscountLine DiscountPreview",
    "order": "OrderItem Order Payment",
    "promotion": "PromotionRule PromotionRuleInput Coupon UserCoupon",
    "knowledge": "Citation KnowledgeDocument KnowledgeDocumentInput UnstructuredIngestRequest UnstructuredIngestResult",
}
MODULE = {name: key for key, names in GROUPS.items() for name in names.split()}
TYPES = {
    "string": "str",
    "int": "int",
    "int64": "int",
    "bool": "bool",
    "time.Time": "datetime",
    "map[string]string": "dict[str,str]",
    "map[string]any": "dict[str,Any]",
    "map[string]interface{}": "dict[str,Any]",
}


def snake(name):
    name = name.replace("IDs", "Ids").replace("URLs", "Urls")
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name).lower()


def generate():
    src = SOURCE.read_text("utf8")
    structs = dict(re.findall(r"type (\w+) struct \{(.*?)\n\}", src, re.S))
    assert set(MODULE) == set(re.findall(r"^type (\w+) ", src, re.M))
    for module, names in GROUPS.items():
        head = '"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""\nfrom __future__ import annotations\n'
        imports = set()
        code = ""
        for name in names.split():
            if name not in structs:
                imports.add("from enum import Enum")
                code += f"class {name}(str,Enum):\n"
                for key, value in re.findall(
                    rf'\b{name}(\w+)\s+{name}\s*=\s*"([^"]+)"', src
                ):
                    code += f"    {snake(key).upper()} = {value!r}\n"
                continue
            parent = "DomainModel"
            fields = ""
            for row in structs[name].strip().splitlines():
                tokens = row.split()
                if len(tokens) == 1:
                    parent = tokens[0]
                    continue
                key, kind = tokens[:2]
                tag = re.search(r'json:"([^",]+)', row)
                alias = tag[1] if tag else key
                var = snake(key)
                inner = kind.removeprefix("[]").removeprefix("*")
                if inner in MODULE:
                    if MODULE[inner] != module:
                        imports.add(f"from .{MODULE[inner]} import {inner}")
                    typ = inner
                else:
                    typ = TYPES[inner]
                if "Any" in typ:
                    imports.add("from typing import Any")
                if typ == "datetime":
                    imports.add("from datetime import datetime")
                if kind.startswith("[]"):
                    typ = f"list[{typ}]"
                optional = "omitempty" in row or kind.startswith("*")
                if optional:
                    typ += " | None"
                args = ["default=None"] if optional else []
                if alias != var:
                    args.append(f'alias="{alias}"')
                if key == "PasswordHash":
                    args += ["repr=False", "exclude=True"]
                default = ""
                if args:
                    imports.add("from pydantic import Field")
                    default = " = Field(" + ",".join(args) + ")"
                fields += f"    {var}: {typ}{default}\n"
            code += f"class {name}({parent}):\n" + fields + "\n"
        imports.add("from .base import DomainModel")
        (OUT / f"{module}.py").write_text(
            head + "\n".join(sorted(imports)) + "\n\n" + code, "utf8"
        )
    exports = [
        "from ." + m + " import " + ",".join(n.split()) for m, n in GROUPS.items()
    ]
    (OUT / "__init__.py").write_text(
        "\n".join(exports) + "\n__all__=" + repr(sorted(MODULE)) + "\n", "utf8"
    )
    for args in [["check", "--select", "I", "--fix"], ["format"]]:
        subprocess.run([sys.executable, "-m", "ruff", *args, str(OUT)], check=True)


if __name__ == "__main__":
    generate()
