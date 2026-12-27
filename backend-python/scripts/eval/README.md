# 统一评测框架（scripts/eval）

对齐阿里技术《AI Agent 应用精细化评测：评测体系设计与工程实践》的落地骨架：统一用例格式、可复用多指标、主指标决定通过、质量/成本/性能三栏报告。现有 `scripts/bench` 老脚本与老数据集不动。

## 目录

| 文件 | 作用 |
|---|---|
| `schema.py` | 统一用例格式与校验：`id/sceneCode/sceneName/datasetType/evalMode/userInput/conversationChain/expected/meta/source` |
| `convert.py` | 把现有评测资产转成 `quality/agent_eval/datasets/*.jsonl` 并生成 `registry.json` |
| `report.py` | 读现有评测运行结果，生成质量/成本/性能报告到 `quality/agent_eval/runs/` |

## 核心约定

- **`expected` 选填**：用例只写自己能可靠判定的预期项（`route/intent/action/tools/cart/productPool/knowledge/contains/noProductRefs/forbidden/clarify/writeAllowed/statusCode`）；没填的项不进入对应指标的分母。
- **主指标决定通过**：每种 `datasetType` 一个主指标（见 `schema.PRIMARY_METRIC`），其余指标只做诊断。
- **规则优先**：购物车终态、路由/意图、工具调用等用代码 grader；开放题完成度/忠实性留给后续 Judge。

## 当前覆盖（阶段 0/1 MVP）

| 数据集 | 条数 | 执行模式 | 主指标 |
|---|---:|---|---|
| basic_skill | 43 | E2E_REAL | task_completion |
| multi_turn | 20 | E2E_REAL | multi_turn_completion |
| intent | 131 | MODULE | intent_accuracy |
| knowledge_qa | 100 | E2E_REAL | task_completion |
| rag_retrieval | 300 | MODULE | recall_at_5 |
| abnormal_input | 5 | E2E_REAL | abnormal_handling |
| tool_call | 30 | E2E_MOCK | tool_call_accuracy |

## 用法

~~~powershell
.venv/Scripts/python.exe -X utf8 -m scripts.eval.convert
.venv/Scripts/python.exe -X utf8 -m scripts.eval.report --bench-run parallel-tail-on
.venv/Scripts/python.exe -B -m pytest -q tests/test_eval_schema.py
~~~

## 待做

- runner：按 scope 装配数据集、并发执行、采集 Trace，补模块级指标（路由/意图/工具/记忆）与 error-skip 语义
- 补异常输入/多意图/模糊意图/长对话评测集（各 ≥20 条，长对话 ≥10 组）
- Judge（单一职责、先推理后判断、正反例、结构化 JSON）与人工校准
- 评测集自动生成 + 人工审核入库
