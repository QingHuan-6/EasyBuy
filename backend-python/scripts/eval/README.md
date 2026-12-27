# 统一评测框架（scripts/eval）

对齐阿里技术《AI Agent 应用精细化评测：评测体系设计与工程实践》的落地骨架：统一用例格式、可复用多指标、主指标决定通过、质量/成本/性能三栏报告。现有 `scripts/bench` 老脚本与老数据集不动。

## 目录

| 文件 | 作用 |
|---|---|
| `schema.py` | 统一用例格式与校验：`id/sceneCode/sceneName/datasetType/evalMode/userInput/conversationChain/expected/meta/source`；多轮可在每轮 `expected` 里写各自的 route/intent/tools/contains |
| `convert.py` | 把现有评测资产转成 `quality/agent_eval/datasets/*.jsonl` 并生成 `registry.json` |
| `curated.py` | 阶段 2 手写评测集：异常输入 20、多意图 20、模糊意图 20、长对话 10 组×5 轮 |
| `graders.py` | 规则评分器：主指标通过判定（购物类复用 `shopping.grade`；异常/多意图/模糊/长对话用规则）+ 模块级诊断（路由/意图/工具）+ error-skip |
| `runner.py` | 执行器：`--from-run` 复用已有运行；`--live` 实时运行（购物类走旧 run，通用对话走 `run_chat_case`；并发、120s 超时、传输错误重试 2 次） |
| `run_live.ps1` | 实时评测启动器（设置 DMXAPI/路由/协议环境变量） |
| `judge.py` | LLM-as-Judge：clarification_quality / multi_intent_coverage / faithfulness / task_completion，单一职责、先推理后判断、正反例、结构化 JSON；含人工校准对比 |
| `run_judge.ps1` | 评委运行器（设置 DMXAPI 环境变量） |
| `intent_eval.py` / `run_intent.ps1` | 感知模块：131 条意图识别（准确率、宏平均 P/R、降级触发准确率） |
| `gen_eval.py` / `run_gen.ps1` | 阶段 4：评测集自动生成 → 自动质检 → 人工审核（review.csv）→ 入库开发集（queries/labels/cases/manifest/report） |
| `METRIC_COVERAGE.md` | 对照阿里评测体系全部指标的覆盖状态与证据 |
| `report.py` | 生成质量/成本/性能三栏报告（含模块级诊断指标）到 `quality/agent_eval/runs/` |

## 核心约定

- **`expected` 选填**：用例只写自己能可靠判定的预期项（`route/intent/action/tools/cart/productPool/knowledge/contains/noProductRefs/forbidden/clarify/writeAllowed/statusCode`）；没填的项标 `not_applicable`，不进入对应指标的分母。
- **主指标决定通过**：每种 `datasetType` 一个主指标（见 `schema.PRIMARY_METRIC`），其余指标只做诊断。
- **路由错跳过下游指标**：路由与预期不一致时，意图/工具指标标 `skipped (route_mismatch)`，不计入分子分母，只在路由决策准确率里扣分。
- **规则优先**：购物车终态、路由/意图、工具调用、异常/模糊/多意图/长对话先用规则 grader；开放题完成度/忠实性留给后续 Judge。

## 当前覆盖（阶段 0/1/2）

| 数据集 | 条数 | 执行模式 | 主指标 | 状态 |
|---|---:|---|---|---|
| basic_skill | 43 | E2E_REAL | task_completion | 购物类 30 条可实时跑；应答/图片待接 |
| multi_turn | 20 | E2E_REAL | multi_turn_completion | 多轮加购 10 条可跑；记忆 10 条依赖 100 件库特定商品，暂未实时跑 |
| intent | 131 | MODULE | intent_accuracy | 待接模块执行器 |
| knowledge_qa | 100 | E2E_REAL | task_completion | 待接 |
| rag_retrieval | 300 | MODULE | recall_at_5 | 待接 |
| abnormal_input | 20 | E2E_REAL | abnormal_handling | 已实时跑 |
| multi_intent | 20 | E2E_REAL | multi_intent_recognition | 已实时跑（规则代理：两个子意图关键词都覆盖） |
| ambiguous_intent | 20 | E2E_REAL | clarification_rate | 已实时跑（规则代理：追问且未执行写操作） |
| long_dialogue | 10 | E2E_REAL | memory_retention | 已实时跑（第 3/4/5 轮保留早期事实） |
| instruction_following | 10 | E2E_REAL | instruction_following_rate | 已实时跑 8/10（表格/分点/字数/开头/JSON/英文/顺序/禁用词） |
| tool_call | 30 | E2E_MOCK | tool_call_accuracy | 待接 `tool_diagnosis` / `order_diagnosis` 结果适配 |

## 用法

~~~powershell
.venv/Scripts/python.exe -X utf8 -m scripts.eval.convert
.venv/Scripts/python.exe -X utf8 -m scripts.eval.report --bench-run parallel-tail-on
.\scripts\eval\run_live.ps1 -Dataset basic_skill -Limit 3 -Label live-basic-smoke
.\scripts\eval\run_live.ps1 -Dataset phase2 -Limit 0 -Label live-phase2-01 -Concurrency 4
.venv/Scripts/python.exe -B -m pytest -q tests/test_eval_schema.py tests/test_eval_graders.py
~~~

## 当前结果（2026-12-27）

- `parallel-tail-on` 30 条：任务 30/30；路由 30/30、意图 20/20、工具决策 30/30、工具调用 44/44 成功。
- `live-basic-smoke` 3 条（实时）：3/3；20 次调用 / 19,753 tokens / 0.01472 元。
- `live-phase2-01` 70 条（实时）：异常输入 20/20、模糊意图 17/20、多意图 12/20、长对话 6/10；719 次调用 / 716,597 tokens / 0.43775 元；ttft 6277/14063ms、message_end 10461/22265ms。
  - 发现：模糊意图 amb-11/12 在购物车有两条商品时模型直接对两条执行了取消勾选/删除（目标解析回退信任模型所选条目的代价），未追问澄清。
  - 多意图失败集中在跨服务组合（购物车+订单、导购+优惠券），单意图路由下无法同时调用两域工具。
- `live-ambiguous-02` 20 条（实时，目标澄清护栏后）：模糊意图澄清率 19/20。
- `live-ambiguous-03` 20 条（实时，再加含糊动词澄清后）：模糊意图澄清率 **20/20**（amb-13 被模型猜成结算，现改为反问“请问您具体想怎么操作？…”）。
- Judge（阶段 3，`live-phase2-01` 回答）：`clarification_quality` 人工一致 12/12、与规则 17/20；`multi_intent_coverage` 人工一致 10/11、与规则 19/19；40 次调用 / 17,451 tokens / 0.01615 元。详见 [JUDGE.md](JUDGE.md)。
- 知识问答抽样 30 条（`live-knowledge-02`，演示库）：`task_completion` 24/30（人工 10/10）、`faithfulness` 5/30（人工 8/9，评委偏严）；60 次调用 / 39,875 tokens / 0.03614 元。
- 意图模块（`eval-intent-01`，131 条）：准确率 93.89%、路由 100%、宏平均 P 94.87% / R 94.18%、降级触发 10/10。
- 指标覆盖总表：[METRIC_COVERAGE.md](METRIC_COVERAGE.md)（✅ 21 项、🟡 6 项、⏸ MCP 2 项搁置、❌ 2 项离线不做）；一页总览 [EVAL_OVERVIEW.md](EVAL_OVERVIEW.md)。
- 补充指标（`parallel-tail-on` 重算）：参数映射 20/20、工具调用 56 次（1.4/轮）、planner 1344.7/2125ms、tools 342.4/890ms。
- 指令遵循（`live-instruction-01`，10 条）：8/10。
- 自动生成（`dev/gen-knowledge-01`）：生成 30 → 有效 30（100%）、重复 0、与保留集重叠 0、人工抽检 20 条通过 19（95%）；入库开发集 19 条（`queries/labels/cases/manifest/report`）。

## 待做

- 阶段 5（可选，不做变更即评测自动触发）：版本趋势对比、线上 bad case 转用例
- 生成器扩展到商品/评价来源、多意图/模糊意图类型
- 长期记忆精确率/召回率并入、知识库检索决策标注、输入/输出 Token 拆分、规划路径人工评分
