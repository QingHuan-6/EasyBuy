# 统一评测体系总览（面试一页版）

依据：阿里技术《AI Agent 应用精细化评测：评测体系设计与工程实践》+《AI 智能体实战：100+次迭代后的意图识别提升之道》；具体指标覆盖见 [METRIC_COVERAGE.md](METRIC_COVERAGE.md)，评委细节见 [JUDGE.md](JUDGE.md)。

## 1. 数据资产（10 个统一数据集，704 条）

| 数据集 | 条数 | 模式 | 主指标 | 来源 |
|---|---:|---|---|---|
| basic_skill | 43 | E2E_REAL | task_completion | 购物 30（搜索/购物车）+ 应答 20 + 图片 3 |
| multi_turn | 20 | E2E_REAL | multi_turn_completion | 多轮加购 10 + 记忆 10 |
| intent | 131 | MODULE | intent_accuracy | 意图 101 + 非导购 30 |
| knowledge_qa | 100 | E2E_REAL | task_completion | FAQ100 |
| rag_retrieval | 300 | MODULE | recall_at_5 | 300 条检索标注 |
| abnormal_input | 20 | E2E_REAL | abnormal_handling | 手写：乱码/超长/注入/超范围 |
| multi_intent | 20 | E2E_REAL | multi_intent_recognition | 手写：一句话两件事 |
| ambiguous_intent | 20 | E2E_REAL | clarification_rate | 手写：缺商品/品类/上下文/对象 |
| long_dialogue | 10 | E2E_REAL | memory_retention | 手写：5 轮×10 组，第 3/4/5 轮考记忆 |
| instruction_following | 10 | E2E_REAL | instruction_following_rate | 手写：表格/分点/字数/JSON/英文/顺序 |
| tool_call | 30 | E2E_MOCK | tool_call_accuracy | 故障注入 20 + 订单支付 10 |

`expected` 选填：用例只写自己能可靠判定的预期项，未填项不进分母；主指标决定通过；路由不匹配时下游指标标 skipped。

## 2. 关键结果

| 维度 | 结果 |
|---|---|
| 购物任务（30 条/40 轮） | 30/30；路由 30/30、意图 20/20、工具决策 30/30、工具调用 44/44、参数映射 20/20 |
| 成本/性能 | 217 次模型调用（5.42/轮）、56 次工具调用（1.4/轮）、140,473 tokens、0.09944 元；ttft 4135/7047ms；整轮 7406/13000ms；规划 1344.7/2125ms；工具 342.4/890ms |
| 意图识别（131 条） | 准确率 93.89%、路由 100%、宏平均 P 94.87% / R 94.18%、降级触发 10/10 |
| 异常输入 | 20/20 |
| 模糊意图澄清 | 20/20（加“目标澄清 + 含糊动词澄清”护栏后，17→19→20） |
| 多意图覆盖 | 规则 12/20；Judge 12 pass / 7 fail / 1 unknown（人工一致 10/11） |
| 长对话记忆 | 6/10（第 3/4/5 轮保留早期事实） |
| 指令遵循 | 8/10 |
| 知识问答（FAQ100 抽样 30） | task_completion 24/30（人工一致 10/10）；faithfulness 5/30（人工一致 8/9，评委偏严） |
| 工具可靠性 | 留出集 30/30；回执虚报 7→0；订单支付边界 10/10；故障注入断言 32 项通过 |

## 3. LLM-as-Judge（4 个，44 条人工校准）

- 单一职责：clarification_quality / multi_intent_coverage / faithfulness / task_completion
- 四条原则：先 reasoning 后 verdict、正反例、严格 JSON、信息不足给 unknown
- 人工一致率：clarification 12/12；multi_intent 10/11；faithfulness 8/9；task_completion 10/10
- 评委成本：100 次调用 / 57,326 tokens / 0.05229 元

## 4. 评测集自动生成（阶段 4）

`gen_eval.py`：从知识片段抽 30 条 → Flash 生成提问 → 自动质检（有效 30/30、重复 0、与保留集重叠 0）→ 人工审核 20 条通过 19（95%）→ 入库开发集 19 条（输入与标签分离，不动测试集）。

## 5. 一键命令

~~~powershell
.venv/Scripts/python.exe -X utf8 -m scripts.eval.convert
.venv/Scripts/python.exe -X utf8 -m scripts.eval.report --bench-run parallel-tail-on
.\scripts\eval\run_live.ps1 -Dataset phase2 -Limit 0 -Label live-phase2-01 -Concurrency 4
.\scripts\eval\run_live.ps1 -Dataset instruction_following -Limit 0 -Label live-instruction-01
.\scripts\eval\run_intent.ps1 -Label eval-intent-01
.\scripts\eval\run_judge.ps1 -RunDir "..\quality\agent_eval\runs\live-phase2-01"
.\scripts\eval\run_gen.ps1 -Name gen-knowledge-01 -N 30 -Sample 20
.venv/Scripts/python.exe -B -m pytest -q
~~~

## 6. 边界（面试要主动讲）

- 多数为手写/模拟数据，非真实用户；留出集/校准集为单人复核、非盲测
- 知识问答必须在 100 件演示库（992 知识片段）跑；购物/多意图等在 5000 件评测库跑
- 忠实性评委口径偏严（一般性解释补充也会判 fail）；评委与被测同一底座模型
- 用户满意度（线上项）、规划路径人工评分离线不做；MCP 相关指标搁置；长期记忆专项报告未并入统一 runner
- 不做“变更即评测”自动触发，评测由人工发起
