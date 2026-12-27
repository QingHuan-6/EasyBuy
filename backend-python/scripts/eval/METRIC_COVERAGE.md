# 指标覆盖表（对照阿里《AI Agent 应用精细化评测》）

状态：✅ 统一评测已覆盖 ｜ 🟡 部分覆盖/专项报告有但未并入 ｜ ⏸ 搁置 ｜ ❌ 离线不做

## 端到端（6 项）

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| 任务完成率（北极星） | ✅ | 购物类规则：`parallel-tail-on` 30/30（`basic_skill` 20/20 + `multi_turn` 10/10）；开放题 Judge：`live-knowledge-02` 抽样 30 条 `task_completion` pass 24 / fail 6，人工校准 10/10 |
| 多轮对话完成率 | ✅ | 规则：`multi_turn` 10/10（`parallel-tail-on`）；记忆 4 条因 100 件库商品依赖未随 5000 库跑 |
| 指令遵循能力 | ✅ | `instruction_following` 10 条（表格/分点/字数/开头/JSON/英文/顺序/禁用词）：`live-instruction-01` **8/10**（失败：if-01 只找到一款面霜凑不齐表格三行、if-02 未分三点） |
| 幻觉率（忠实性） | ✅ | Judge `faithfulness`：`live-knowledge-02` 30 条 pass 5 / fail 24 / unknown 1，人工校准 8/9 = 88.9%（评委偏严，见 [JUDGE.md](JUDGE.md)） |
| 异常输入处理率 | ✅ | 规则：`abnormal_input` 20/20（`live-phase2-01`） |
| 用户满意度 | ❌ | 线上反馈项，离线不做 |

## 感知模块（6 项）

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| 意图识别准确率 | ✅ | `eval-intent-01`：131 条 **93.89%**（8 条错：coupon→navigation 2、order→cart 1、no_brand→complex 2、open_explore→其他 3） |
| 意图识别召回率 | ✅ | 宏平均 **94.18%**（coupon_service 0.667、open_explore 0.625 最低） |
| 意图识别精确率 | ✅ | 宏平均 **94.87%** |
| 多意图识别率 | ✅ | 规则 12/20 + Judge `multi_intent_coverage` 12 pass / 7 fail / 1 unknown（`live-phase2-01`，人工 10/11 = 90.9%） |
| 模糊意图澄清率 | ✅ | 规则 20/20（`live-ambiguous-03`，含目标澄清 + 含糊动词澄清）；Judge 对修复前回答 14 pass / 6 fail（人工 12/12） |
| 降级触发准确率 | ✅ | `eval-intent-01`：chitchat/unsupported 10 条全部 route=non_guide 且未误路由到业务技能 = **10/10** |

## 规划模块（4 项）

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| 路由决策准确率 | ✅ | `parallel-tail-on` 30/30；`eval-intent-01` 路由 100% |
| 工具调用决策准确率 | ✅ | `parallel-tail-on` 30/30（缺工具/多写工具均判错） |
| 知识库检索决策准确率 | 🟡 | 无专门“该不该查知识库”标注；异常输入 20/20 不乱推商品、超范围 10/10 不误路由可间接参考 |
| 规划路径评分 | ❌ | 需领域专家人工评估，离线未做 |

## 记忆模块（4 项）

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| 短期记忆保留率 | ✅/🟡 | 长对话 10 组第 3/4/5 轮早期事实保留 6/10（`live-phase2-01`）；旧 [memory/V2](../bench/memory/V2.md) 24 条合成用例专项（未并入统一 runner） |
| 长期记忆检索精确率 | 🟡 | 旧 [memory/RESULTS_V2](../bench/memory/RESULTS_V2.md)、[PERSISTENCE](../bench/memory/PERSISTENCE.md) 专项报告有，未并入统一 runner |
| 长期记忆检索召回率 | 🟡 | 同上 |
| 记忆衰减曲线 | 🟡 | 长对话第 3/4/5 轮抽样（6/10），未做完整多轮曲线 |

## 工具模块（5 项）

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| MCP & Skills 加载成功率 | ⏸ | 暂无 MCP，按用户要求搁置 |
| 工具调用准确率 | ✅ | `parallel-tail-on` 30/30；留出集 30/30；固定 32 项故障诊断断言通过 |
| 工具调用成功率 | ✅ | `parallel-tail-on` 44/44 次调用成功；回执虚报 7→0（[RECEIPT_VERIFY](../bench/RECEIPT_VERIFY.md)） |
| 参数映射准确率 | ✅ | `parallel-tail-on` 20/20（购物车改数量/勾选/删除参数、多轮加购 product_id 与预期一致）；留出集 Trace 4/4 选对 `cart_item_id` |
| 热更新生效延迟 | ⏸ | 无 MCP，搁置 |

## 成本（4 项）与性能

| 阿里指标 | 状态 | 我们的证据 |
|---|---|---|
| 平均模型调用次数 | ✅ | `parallel-tail-on` 217 次 / 40 轮 = 5.42 次/轮 |
| 平均工具调用次数 | ✅ | `parallel-tail-on` 56 次 / 40 轮 = 1.4 次/轮 |
| 平均输入 / 输出 Token | ✅/🟡 | 总 Token 140,473 已报；输入/输出未拆分 |
| 首 Token 延迟 | ✅ | ttft 均值 4135ms / P95 7047ms |
| 端到端响应延迟 | ✅ | message_end 7406/13000ms；正文结束→结束 1699/2187ms |
| 模块级延迟 | ✅ | `parallel-tail-on`：规划/路由 planner 均值 1344.7ms / P95 2125ms；工具调用 tools 均值 342.4ms / P95 890ms（Trace 汇总） |

## 覆盖统计（31 项）

✅ 已覆盖 21 项 ｜ 🟡 部分覆盖 6 项（短期记忆、长期记忆精确/召回、记忆衰减、知识库检索决策、输入/输出 Token 拆分）｜ ⏸ 搁置 2 项（MCP 加载成功率、热更新延迟）｜ ❌ 离线不做 2 项（用户满意度、规划路径人工评分）

## 待补优先级

1. 长期记忆精确率/召回率并入统一 runner；知识库检索决策专门标注
2. 输入/输出 Token 拆分、规划路径人工抽样评分
3. 忠实性评委口径区分“常识性解释”与“无依据的具体信息”
