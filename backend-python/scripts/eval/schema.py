"""统一评测用例格式。字段是选填：用例只声明自己能被可靠判定的预期项。"""

from dataclasses import dataclass, field

DATASET_TYPES = {
    "basic_skill",
    "multi_turn",
    "tool_call",
    "knowledge_qa",
    "intent",
    "abnormal_input",
    "multi_intent",
    "ambiguous_intent",
    "long_dialogue",
    "rag_retrieval",
    "instruction_following",
}

EVAL_MODES = {"E2E_REAL", "E2E_MOCK", "MODULE"}

# 主指标决定用例是否通过；其余填写的预期项只作诊断，不参与通过判定。
PRIMARY_METRIC = {
    "basic_skill": "task_completion",
    "multi_turn": "multi_turn_completion",
    "tool_call": "tool_call_accuracy",
    "knowledge_qa": "task_completion",
    "intent": "intent_accuracy",
    "abnormal_input": "abnormal_handling",
    "multi_intent": "multi_intent_recognition",
    "ambiguous_intent": "clarification_rate",
    "long_dialogue": "memory_retention",
    "rag_retrieval": "recall_at_5",
    "instruction_following": "instruction_following_rate",
}

# expected 中允许的键。未填写的键表示该用例不考这一项（不计入该指标分母）。
EXPECTED_KEYS = {
    "route",  # 期望路由：guide / non_guide
    "intent",  # 期望意图
    "action",  # 期望动作槽位
    "tools",  # 期望调用的工具（至少包含）
    "cart",  # 期望最终购物车 {product_id: [qty, selected]}
    "productPool",  # 期望命中其中的商品 ID 集合
    "knowledge",  # 期望引用的知识片段 ID
    "contains",  # 回答中应出现的词/要点
    "noProductRefs",  # 不得引用商品
    "forbidden",  # 不得出现的文本
    "clarify",  # 应追问澄清
    "writeAllowed",  # 该写操作是否应被执行
    "statusCode",  # 期望 HTTP/业务状态码
    "format",  # 指令遵循：格式约束（table/list/max_chars/starts_with/dash_lines/json_keys/english/ordered_markers）
}

REQUIRED = ("id", "sceneCode", "sceneName", "datasetType", "evalMode", "userInput")


@dataclass
class Case:
    id: str
    sceneCode: str
    sceneName: str
    datasetType: str
    evalMode: str
    userInput: str
    conversationChain: list[dict] | None = None
    expected: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    source: str = ""

    def to_dict(self):
        return {
            "id": self.id,
            "sceneCode": self.sceneCode,
            "sceneName": self.sceneName,
            "datasetType": self.datasetType,
            "evalMode": self.evalMode,
            "userInput": self.userInput,
            "conversationChain": self.conversationChain,
            "expected": self.expected,
            "meta": self.meta,
            "source": self.source,
        }


def validate(case: dict) -> list[str]:
    """返回错误列表；空列表表示合法。"""
    errors = []
    for key in REQUIRED:
        if not isinstance(case.get(key), str) or not case[key].strip():
            errors.append(f"missing {key}")
    if case.get("datasetType") not in DATASET_TYPES:
        errors.append(f"unknown datasetType {case.get('datasetType')}")
    if case.get("evalMode") not in EVAL_MODES:
        errors.append(f"unknown evalMode {case.get('evalMode')}")
    expected = case.get("expected")
    if not isinstance(expected, dict):
        errors.append("expected must be dict")
    else:
        unknown = set(expected) - EXPECTED_KEYS
        if unknown:
            errors.append(f"unknown expected keys {sorted(unknown)}")
        if "tools" in expected and not isinstance(expected["tools"], list):
            errors.append("expected.tools must be list")
        if "cart" in expected and not isinstance(expected["cart"], dict):
            errors.append("expected.cart must be dict")
        if "contains" in expected and not isinstance(expected["contains"], list):
            errors.append("expected.contains must be list")
    chain = case.get("conversationChain")
    if chain is not None:
        if not isinstance(chain, list) or not chain:
            errors.append("conversationChain must be non-empty list")
        else:
            for i, turn in enumerate(chain, 1):
                if not isinstance(turn, dict) or not turn.get("userInput"):
                    errors.append(f"turn {i} missing userInput")
                exp = turn.get("expected")
                if exp is not None:
                    if not isinstance(exp, dict):
                        errors.append(f"turn {i} expected must be dict")
                    elif set(exp) - EXPECTED_KEYS:
                        errors.append(f"turn {i} unknown expected keys {sorted(set(exp) - EXPECTED_KEYS)}")
    return errors
