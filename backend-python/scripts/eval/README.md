# 统一评测框架（scripts/eval）

对齐阿里技术《AI Agent 应用精细化评测：评测体系设计与工程实践》的落地骨架：统一用例格式、可复用多指标、主指标决定通过、质量/成本/性能三栏报告。现有 `scripts/bench` 老脚本与老数据集不动。

## 目录

| 文件 | 作用 |
|---|---|
| `schema.py` | 统一用例格式与校验：`id/sceneCode/sceneName/datasetType/evalMode/userInput/conversationChain/expected/meta/source`；多轮可在每轮 `expected` 里写各自的 route/intent/tools |
| `convert.py` | 把现有评测资产转成 `quality/agent_eval/datasets/*.jsonl` 并生成 `registry.json` |
| `graders.py` | 规则评分器：主指标通过判定 + 模块级诊断（路由/意图/工具）+ error-skip |
| `runner.py` | 执行器：`--from-run` 复用已有运行；`--live` 实时运行购物类用例（并发 3、120s 超时、传输错误重试 2 次） |
| `run_live.ps1` | 实时评测启动器（设置 DMXAPI/路由/协议环境变量） |
| `report.py` | 生成质量/成本/性能三栏报告（含模块级诊断指标）到 `quality/agent_eval/runs/` |

## 核心约定

- **`expected` 选填**：用例只写自己能可靠判定的预期项（`route/intent/action/tools/cart/productPool/knowledge/contains/noProductRefs/forbidden/clarify/writeAllowed/statusCode`）；没填的项标 `not_applicable`，不进入对应指标的分母。
- **主指标决定通过**：每种 `datasetType` 一个主指标（见 `schema.PRIMARY_METRIC`），其余指标只做诊断。
- **路由错跳过下游指标**：路由与预期不一致时，意图/工具指标标 `skipped (route_mismatch)`，不计入分子分母，只在路由决策准确率里扣分。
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
.\scripts\eval\run_live.ps1 -Dataset basic_skill -Limit 3 -Label live-basic-smoke
.venv/Scripts/python.exe -B -m pytest -q tests/test_eval_schema.py tests/test_eval_graders.py
~~~

## 当前结果（2026-12-27）

- `parallel-tail-on` 30 条：任务 30/30；路由 30/30、意图 20/20、工具决策 30/30、工具调用 44/44 成功。
- `live-basic-smoke` 3 条（实时）：3/3；路由/意图/工具全对，20 次调用 / 19,753 tokens / 0.01472 元，ttft 6963ms。

## 待做

- 阶段 2：补异常输入/多意图/模糊意图/长对话评测集（各 ≥20 条，长对话 ≥10 组），接记忆/工具模块
- 阶段 3：Judge（单一职责、先推理后判断、正反例、结构化 JSON）与人工校准
- 阶段 4：评测集自动生成 + 人工审核入库
- runner 扩展到意图/知识/检索/故障注入等非购物类数据集
