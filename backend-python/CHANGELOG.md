# ShopAgent Python 二开变更记录

[简历与面试材料](resume/README.md) · [ShopAgent 项目 LaTeX](resume/ShopAgent-2026-12-18.tex)

截至 2026-12-27，按最近改动优先排列。本文汇总已落地的主要改动，不代替 Git 历史。[迭代计划](scripts/bench/ITERATIONS.md)单独记录待验证的方案。后续每次改动补记问题、方案、代码、验证口径、代价和回退方式。

## 2026-12-27 · 统一评测收尾：指令遵循、参数映射、模块耗时与评测总览

- **问题**：指标覆盖表里还剩 4 项较便宜的 🟡 没进统一评测（指令遵循、参数映射准确率、工具调用次数、模块级耗时）；也缺一页面试能直接讲的评测总览。
- 方案：新增 `instruction_following` 数据集 10 条（表格/分点/字数/开头/JSON/英文/顺序/禁用词）与 `_check_format` 规则判定；[graders.py](scripts/eval/graders.py) 从 Trace 读取工具参数算参数映射准确率（数量/勾选/product_id）、汇总 planner/tools 耗时与工具调用次数；[report.py](scripts/eval/report.py) 报告新增参数映射行、工具调用次数、模块耗时行；新增 [EVAL_OVERVIEW.md](scripts/eval/EVAL_OVERVIEW.md) 一页总览；按用户要求不做“变更即评测”自动触发（评测由人工发起）。
- 结果：`parallel-tail-on` 30/30，参数映射 **20/20**，工具调用 56 次（1.4/轮），规划/路由 planner 均值 1344.7ms / P95 2125ms、工具调用 tools 342.4 / 890ms；`live-instruction-01` 指令遵循 **8/10**（失败：if-01 只找到一款面霜凑不齐表格三行、if-02 未分三点）；[METRIC_COVERAGE.md](scripts/eval/METRIC_COVERAGE.md) 更新为 ✅21 / 🟡6 / ⏸2 / ❌2。
- 验证：[test_eval_graders.py](tests/test_eval_graders.py) 新增指令格式用例（共 14 项评测测试），全量非集成 260 通过、38 跳过。

## 2026-12-27 · 统一评测阶段 4：评测集自动生成与人工审核入库

- **问题**：评测集全靠手写/历史积累，缺一条可复现的“从资料生成查询 → 质检 → 人工审核 → 入库”流水线；阿里实践里这是提升评测集构建效率的关键一环。
- 方案：新增 [gen_eval.py](scripts/eval/gen_eval.py) + [run_gen.ps1](scripts/eval/run_gen.ps1)：从 `xzxg_python_test.knowledge_chunks` 固定 seed 抽 30 条片段，用 qwen3.8-flash 生成口语化提问（要求可回答、5–60 字、不照抄、不泄漏 ID）；自动质检四项——有效率（长度/ID 泄漏/照抄/词面证据）、重复率（归一化精确 + 3-gram Jaccard≥0.8）、与保留集重叠率（FAQ100 + quality/data/eval + 150 条检索查询）、人工抽检；人工在 `review.csv` 填 approved/rejected 后 `finalize` 只把通过项写入开发集（`queries.jsonl` / `labels.jsonl` / `cases.jsonl` / `manifest.json` / `report.md`），输入与标签分离，不动既有测试集。
- 结果（`quality/agent_eval/dev/gen-knowledge-01`）：生成 30 条 → 有效 30（100%）、重复 0、与保留集重叠 0；人工抽检 20 条通过 19 条（**95%**，拒 1 条：genk-001 问“常温能存多久”但资料未给时长）；入库开发集 19 条统一 `knowledge_qa` 用例；生成 30 次模型调用（费用未单独计，量级 <0.03 元）。
- 验证：[test_eval_gen.py](tests/test_eval_gen.py) 覆盖相似度/保留集重叠与入库产物一致性（19 条、schema 合法、输入不含 chunk_id）；全量非集成 259 通过、38 跳过。
- 局限：只做了知识问答一种来源（商品/评价来源与多意图/模糊意图生成待扩展）；人工抽检单人复核、非盲测；生成 30 条样本较小，四项比率不代表大规模质量。

## 2026-12-27 · 统一评测指标补齐：忠实性/完成度评委与意图模块

- **问题**：此前只有模糊澄清、多意图两个评委指标和购物类模块指标；阿里评测体系里的忠实性/幻觉、开放题完成度、意图精确率/召回率、降级触发准确率等仍空缺。
- 方案：[judge.py](scripts/eval/judge.py) 新增 `faithfulness`、`task_completion` 两个单一职责评委（参考资料对比 + 语义完成度）；[runner.py](scripts/eval/runner.py) 支持 `knowledge_qa`（切到 100 件演示库 `xzxg_python_test` + 19532 向量服务，规则报告跳过交给 Judge）；新增 [intent_eval.py](scripts/eval/intent_eval.py) + [run_intent.ps1](scripts/eval/run_intent.ps1)（131 条意图：准确率、宏平均精确率/召回率、降级触发准确率）；人工校准集扩到 44 条；新增 [METRIC_COVERAGE.md](scripts/eval/METRIC_COVERAGE.md) 对照阿里全部指标逐项标注覆盖状态与证据。
- 结果：意图 `eval-intent-01` 131 条 **准确率 93.89%、路由 100%、宏平均 P 94.87% / R 94.18%、降级触发 10/10**（低召回：coupon_service 0.667、open_explore 0.625）；知识问答 `live-knowledge-02` 抽样 30 条：`task_completion` pass 24 / fail 6（人工校准 10/10），`faithfulness` pass 5 / fail 24 / unknown 1（人工 8/9 = 88.9%，评委偏严）；评委成本 60 次调用 / 39,875 tokens / 0.03614 元。
- 发现：模型知识问答常加入参考未给出的具体成分/价格/用户反馈（判幻觉），或参考里有答案却回“暂无资料”（fq004/016/049/079）；知识问答必须在 100 件演示库跑，5000 件库无知识片段（`live-knowledge-01` 作废）。
- 验证：全量非集成 257 通过、38 跳过；`METRIC_COVERAGE.md` 中 ✅ 已覆盖 20 项、🟡 部分 9 项、⏸ 搁置 2 项（MCP 相关）、❌ 离线不做 2 项（用户满意度、路径人工评分）。

## 2026-12-27 · 统一评测阶段 3：LLM 评委与人工校准

- **问题**：多意图（关键词覆盖）与模糊意图（疑问词+无写操作）的规则代理较粗，会把“没追问却直接推热门商品”误判为通过；需要按阿里 Judge 四原则（单一职责、先推理后判断、正反例、结构化 JSON）加 LLM 评委，并与人工判断校准。
- 方案：新增 [judge.py](scripts/eval/judge.py)（`clarification_quality`、`multi_intent_coverage` 两个单一职责评委；先 reasoning 后 `pass/fail/unknown`；正反例；严格 JSON；信息不足返回 unknown）、[run_judge.ps1](scripts/eval/run_judge.ps1)、人工校准集 `quality/agent_eval/calibration/human_labels.jsonl`（24 条，单人复核）；[client.py](app/llm/client.py) 为 DMXAPI 的 `eval_judge` 角色启用 `json_object`。
- 结果（见 [JUDGE.md](scripts/eval/JUDGE.md)）：`clarification_quality` 20 条 pass 14 / fail 6，人工一致 **12/12 = 100%**，与规则代理 17/20 = 85%（amb-05/18/19 规则误判通过）；`multi_intent_coverage` 20 条 pass 12 / fail 7 / unknown 1，人工一致 **10/11 = 90.9%**（mi-11 是 rubric 边界分歧：评委认为“明确说明不在服务范围”算覆盖，人工按未完成判 fail），与规则 19/19；共 40 次调用 / 17,451 tokens / 0.01615 元。
- 验证：[test_eval_judge.py](tests/test_eval_judge.py) 覆盖 JSON/代码块/非法 verdict/夹带说明文字解析，全量非集成 257 通过、38 跳过。
- 局限：校准集 24 条单人复核、非盲测；评委与被测系统同一底座模型（qwen3.8-flash）；目前只覆盖两个指标，忠实性/幻觉、开放题任务完成度待补；mi-11 暴露的 rubric 边界需收紧。

## 2026-12-27 · 模糊购物车写请求先澄清（依据阿里意图识别实践）

- **问题**：统一评测阶段 2 发现模糊意图 amb-11/12：购物车有两件商品时用户只说“帮我取消勾选”“把购物车里的东西删掉”，模型直接对两件都执行了写操作（17/20）。根因是目标解析不出时无条件信任模型从快照选的条目；阿里《AI Agent 应用精细化评测》对模糊意图的口径是“追问 > 猜测 > 幻觉”。
- 方案：[cart_guard.py](app/agent/cart_guard.py) 新增 `_mentions_item`：原话解析不出目标、购物车有多件、且原话与任一商品名没有任何 ≥2 字词面重叠时，拒绝写入并要求先说明操作哪一件（购物车只有一件时不算歧义；原话有商品线索的措辞仍走信任模型回退，不影响留出集）；[policy.py](app/agent/policy.py) 增加含糊动词澄清：原话含“处理/弄一下/操作”等、但没有明确写操作关键词时（如 amb-13“把车里的东西都处理一下”被模型猜成结算），不再回“缺少当前操作授权”，改为请用户说明具体要做什么；[orchestrator.py](app/agent/orchestrator.py) 对澄清文案不再加“未执行操作。”前缀；[progress.py](app/agent/progress.py) 补充进度文案映射；评测 grader 只把“执行成功的写操作”算违规，被护栏拦下并转为澄清的写尝试不算。
- 验证：模糊意图 20 条澄清率 17/20 → 19/20（加目标澄清护栏，`live-ambiguous-02`）→ **20/20**（加含糊动词澄清，`live-ambiguous-03`，amb-13 回答“请问您具体想怎么操作？…”）；留出集 30 条回执开/关仍 **30/30**；固定 32 项故障诊断断言通过；全量非集成 256 通过、38 跳过（新增含糊动词与歧义澄清测试）。

## 2026-12-27 · 统一评测阶段 2：四类评测集与通用 runner（真实基线）

- **问题**：统一评测只有购物类用例，缺异常输入、多意图、模糊意图、长对话衰减四类评测集；通用对话/记忆用例跑不起来，也不知道系统在这四类维度上的真实表现。
- 方案：新增 [curated.py](scripts/eval/curated.py) 手写 70 条（异常输入 20、多意图 20、模糊意图 20、长对话 10 组×5 轮）；[runner.py](scripts/eval/runner.py) 新增通用对话执行 `run_chat_case`（共享 session、支持预置购物车、单/多轮），`--dataset phase2` 一键实时运行；[graders.py](scripts/eval/graders.py) 新增规则主指标（异常：不报错/不乱推商品/不泄露；多意图：两个子意图关键词都覆盖；模糊：追问且未执行写操作；长对话：第 3/4/5 轮保留早期事实）；[report.py](scripts/eval/report.py) 支持全部非 MODULE 数据集。旧 5 条 no_inventory 用例属 100 件库环境（5000 件库里有马桶），不混入异常集。
- 结果（`live-phase2-01`，70 条实时运行，qwen3.8-flash + cases + V2 + P3）：异常输入 **20/20**、模糊意图 **17/20**、多意图 **12/20**、长对话 **6/10**；719 次调用 / 716,597 tokens / 0.43775 元；ttft 均值 6277ms / P95 14063ms。
- 发现：模糊意图 amb-11/12 在购物车有两条商品时，模型直接对两条执行取消勾选/删除——是“目标解析不出时信任模型快照选择”的代价，歧义场景需要澄清或限制多条写入；多意图失败集中在跨服务组合（购物车+订单、导购+优惠券），单意图路由无法同时调用两域工具；长对话 4 条失败为真实记忆丢失/超时。
- 验证：[test_eval_graders.py](tests/test_eval_graders.py) 新增 4 项规则评分测试（共 9 项），全量非集成 254 通过、38 跳过。
- 局限：多意图（关键词覆盖）与模糊意图（疑问词 + 无写操作）是规则代理，较粗，阶段 3 由 Judge 升级；记忆 4 条依赖 100 件库特定商品（玉兰油/薇诺娜）在 5000 件库检索不到，暂未随 phase2 运行（旧 memory 报告仍有效）；长对话为手写非盲测。

## 2026-12-27 · 统一评测 runner 与模块级指标（阶段 1 完成）

- **问题**：阶段 0/1 MVP 只有端到端通过率和成本/性能，回答不了“题错了是路由错、意图错还是工具调错”；也没有实时跑数据集的执行器，以及“路由错不连带扣下游指标”的口径。
- 方案：新增 [graders.py](scripts/eval/graders.py)（从 `agent_trace_events` 读路由/意图/工具调用，计算路由决策准确率、意图准确率、工具决策准确率、工具调用成功率；路由不匹配时下游指标标 `skipped` 不计入分母；未填写预期项标 `not_applicable`）、[runner.py](scripts/eval/runner.py)（`--from-run` 复用已有运行；`--live` 实时运行购物类用例，并发 3、单条 120s 超时、传输错误重试 2 次）、[run_live.ps1](scripts/eval/run_live.ps1)；[report.py](scripts/eval/report.py) 报告新增“模块级诊断指标”一节；[schema.py](scripts/eval/schema.py) 支持 `conversationChain` 每轮各自的 `expected`（多轮分别标 route/intent/tools）。
- 验证：`--bench-run parallel-tail-on` 30 条全部通过，路由 30/30、意图 20/20、工具决策 30/30、工具调用 44/44 成功；实时冒烟 `run_live.ps1 -Dataset basic_skill -Limit 3` 3/3 通过（路由/意图/工具全对，20 次调用 / 19,753 tokens / 0.01472 元，ttft 6963ms）；[test_eval_graders.py](tests/test_eval_graders.py) 5 项覆盖 error-skip、缺工具/多写工具、选填项、多轮逐轮预期；全量非集成 250 通过、38 跳过。
- 局限：live 模式只支持购物类用例（search/multi/cart）；意图/知识/检索/故障注入/无库存/应答数据集尚未接 runner；live 冒烟只跑 3 条，非全量重跑；Judge 与自动生成待阶段 3/4。

## 2026-12-27 · 统一评测格式与首份多指标报告（阶段 0/1 MVP）

- **问题**：现有评测资产各写各的格式（30 购物任务、30 留出、32 故障注入、131 意图、100 知识问答、300 检索、10 记忆），只报“通过/失败”，没法用同一套用例同时算任务、路由、意图、工具、成本、性能多个指标，也没法按“模块化 + 主指标 + 诊断指标”讲清楚。
- 方案：新增 [scripts/eval/](scripts/eval/README.md)：[schema.py](scripts/eval/schema.py) 统一用例格式（`expected` 选填、未填项不进分母、每种 datasetType 一个主指标）；[convert.py](scripts/eval/convert.py) 把 7 类现有资产转成 `quality/agent_eval/datasets/*.jsonl` + `registry.json`，老脚本与老数据集不动；[report.py](scripts/eval/report.py) 复用 `shopping.grade` 判定通过，生成质量/成本/性能三栏报告到 `quality/agent_eval/runs/`。
- 验证：转换得到 7 个数据集共 629 条（basic_skill 43 / multi_turn 20 / intent 131 / knowledge_qa 100 / rag_retrieval 300 / abnormal_input 5 / tool_call 30），schema 校验与去重通过；[test_eval_schema.py](tests/test_eval_schema.py) 4 项通过；`report.py --bench-run parallel-tail-on` 覆盖 30 条（20 基础技能 + 10 多轮）全部通过，task_completion 100%、multi_turn_completion 100%，成本 217 次调用 / 140,473 tokens / 0.09944 元，性能 ttft 4135/7047ms、message_end 7406/13000ms、after_content 1699/2187ms，与旧 `report.py` 完全一致。
- 局限：MVP 只评估现有运行覆盖的 30 条；模块级指标（路由/意图/工具/记忆）、error-skip、Judge、自动生成待后续阶段；非集成全量 245 通过、38 跳过。

## 2026-12-27 · 目标解析改为结构化校验兜底

- **问题**：用户换一种说法（“食盐先别删，数量改成2件”“把晾衣架从车里删掉”）时，后端目标解析规则认不出商品名，把模型已经选对的条目也拒绝了——留出集 10 条错拦 4 条；另有 2 条被授权判定的跨标点否定误伤。
- 方案：改为“后端只做结构化校验、原话解析降级为兜底”：[cart_guard.py](app/agent/cart_guard.py) 新增 `resolve` 区分“词表未覆盖（parsed=False）”与“命中多个候选（歧义）”；`check` 先校验 `cart_item_id` 属于本轮购物车快照，原话能解析时仍要求与目标一致，解析不出时信任模型从快照中选择的条目，动作/字段/数量校验不变，重名歧义仍拒绝。[policy.py](app/agent/policy.py) 的 `_update_scope` 覆盖“暂时不要了/用不上，取消勾选”，并对 update 去掉只否定删除的分句；同步补齐留出集暴露的措辞缺口：数量解析加“设成”，取消勾选识别“勾选去掉”倒装，删除授权词加“移出/清掉/清除”。
- 验证：[RECEIPT_VERIFY.md](scripts/bench/RECEIPT_VERIFY.md) 留出集首版 10 条回执开/关均 6/10 → **10/10**；扩至 30 条后首轮 26/30，补齐上述 3 处措辞后两组均 **30/30**（开发集结果，非盲测）。固定 32 项故障断言不变（回执开虚报 0、关 7，错误终态 0、误拦 0）；原 30 条中 10 条购物车任务的授权与目标校验逐条通过；[test_cart_scope.py](tests/test_cart_scope.py)、[test_write_receipts.py](tests/test_write_receipts.py) 新增 7 项用例，非集成全量 241 通过、38 跳过；`SHOP_INTEGRATION=1` 260 通过、19 跳过。
- 代价与局限：当原话超出词表且模型在快照中选错条目时不再拦截，依赖评测与留出集监控；重名/多规格仍拒绝；30 条留出集人工构造且失败原因已查看，不是盲测。回退时还原校验逻辑即可（`SHOP_CART_RECEIPT` 开关不受影响）。

## 2026-12-27 · 尾部并发配对实测

- **问题**：正文结束后要等“生成追问”和“总结会话”两个模型调用串行做完才结束本轮，用户才能继续提问；之前只有按历史耗时相加估算的 3.61 秒预期，没有实测数据。
- [配对脚本](scripts/bench/tail_paired.ps1)与[统计](scripts/bench/tail_report.py)固定 30 条任务 40 轮，同机只切换 `SHOP_PARALLEL_TAIL=0/1` 各跑一次（qwen3.8-flash、cases、V2、P3）。[报告](scripts/bench/TAIL_PAIRED.md)：两组均 30/30 通过、0 错误；正文结束到 `message_end` 的等待，20 个导购轮从 3087.6ms 降到 1878.9ms（配对均值省 1208.7ms，中位 1164.0ms，20/20 变快，P95 3547→2187）；全部 40 轮均值 2279.3→1699.3ms；无追问的 20 轮差异在噪声内（-48.7ms）；首正文等待 4020.1→4135.2ms 无实质变化。记录费用 0.09932 / 0.09944 元。
- 局限：单机单次配对，每臂各一次未多轮重复；计时为评测端 SSE，不含手机网络与绘制。历史估算 3.61 秒来自旧版逐轮耗时相加，与本次 1.21 秒口径不同。无业务代码变更，`SHOP_PARALLEL_TAIL=0` 可回退串行。

## 2026-12-27 · 写操作回执与订单支付边界验证

- **问题**：上一轮修了“没执行却称成功”，但缺少三样能拿去讲的数据：关闭回执检查前后的虚报/误拦/延迟对照、真实模型上的误拦率与首正文等待、订单与支付这类高风险操作的边界验证。
- 方案：新增实验开关 `SHOP_CART_RECEIPT`（[orchestrator.py](app/agent/orchestrator.py)，默认 1，设 0 关闭回执文案校验，目标/数量/字段校验仍在）。[故障诊断](scripts/bench/tool_diagnosis.py)增加 SSE 事件时序记录，[对照脚本](scripts/bench/receipt_compare.py)对比开关前后，见[报告](scripts/bench/RECEIPT_VERIFY.md)。
- 结果：固定 32 项中“未执行却称成功”虚报 7→0（original、missing、wrong、field、quantity、bad_args、negative），部分成功回答由“都删除了”变为逐项说明；错误终态与误拦均为 0；首正文等待 338.0 vs 303.1ms（+34.9ms，本地桩模型）。真实模型 30 条任务回执开/关均 30/30 通过、0 虚报、0 误拦，写轮次首文字均晚于成功回执（0/20），首正文 4135 vs 4009ms，费用约 0.10 元/组。新写[留出集](scripts/bench/holdout.py) 10 条修复前 6/10（4 条词形误拦，见上条），[订单支付边界](scripts/bench/order_diagnosis.py) 10 场景（重复支付、支付他人/已取消订单、未授权支付/取消/结算、未发货确认收货、重复结算）均按预期拦截且终态不变。
- 局限：留出集仅 10 条且人工构造；固定分片首文字均在工具调用后，不构成“回执前文字”样本；未覆盖真实支付渠道、并发支付竞争与退款。实验开关默认保持开启，回退时删除该开关或保持 `SHOP_CART_RECEIPT=1`。

## 2026-12-27 · 商品检索按缺失 ID 批量读取

- **问题**：每次向量检索后都把 5000 件商品全表读出来补候选信息，平均 232.88ms、占总耗时 39.4%，而实际只需要补几十个向量候选，属于纯浪费。
- 方案：[catalog.py](app/store/catalog.py) 新增 `products_by_ids` 按 ID 集合读取，保留上架与商家状态校验、默认 SKU 和字段；[products.py](app/rag/products.py) 只读取关键词结果未覆盖的向量候选 ID。
- 结果：[性能对照](scripts/bench/RAG_PERF_01.md)固定 150 条查询串行测量，总耗时均值 531.33 → 280.93ms（-47.1%），P50 520.00 → 266.89ms，P95 665.35 → 403.53ms（-39.4%），复跑均值 279.24ms。每次读取商品数由 5000 降为均值 30.5（最大 78）。150 条返回的最终 ID、候选 ID、剔除 ID、相关性状态与重排分数逐字段一致。非集成回归 234 通过、38 跳过；`SHOP_INTEGRATION=1` 模式 253 通过、19 跳过。
- 局限：单机单次串行采集，未交替多轮取均值。只覆盖文本商品检索；[图片检索](app/imagevector/search.py)与[知识检索](app/rag/knowledge.py)仍有全量读取。无配置和数据结构变更，回退时还原两处函数即可。

## 2026-12-22 · 执行进度滚动显示

- **问题**：安卓端等待回答时一直显示写死的“查询买手团经验”，失败步骤画成空心圆，用户看不到真实进展，像卡死了一样。
- 方案：[执行记录](app/agent/progress.py)按实际事件维护最近四条步骤，经 `thinking_delta` 快照推送，只展示步骤名、返回条数、耗时和已知失败原因，不下发模型原文与工具参数。[编排层](app/agent/orchestrator.py)在模型轮次与工具开始、结束时更新，[Android 渲染](../android-native/app/src/main/java/com/xzxg/shop/chat/AgentMessageRenderer.java)改显示为“执行记录”。
- 验证：[专项测试](tests/test_execution_progress.py)用真实 SSE 序列化回放授权失败跨轮保留与四条滚动上限，3 项通过。2026-12-27 复核：非集成全量回归 234 项通过、38 项跳过（跳过项需外部服务或 Go 工具链），`build-android.ps1` 调试包构建成功。2026-12-27 在 Pixel_10_Pro_XL 模拟器（包 `com.xzxg.shop.python`，后端 8081，DMXAPI Flash + cases 路由）实测正常搜索路径：发送“游戏本预算六千推荐”后显示“执行记录·进行中”，等待期间滚动更新为“第 1 轮·分析任务”→“第 2/3 轮 + 搜索商品·返回 5 条候选（342 ms）”→“第 4/5 轮 + 搜索商品·返回 3 条候选（140 ms）”，计时从 1 秒走到 9 秒，回答结束后折叠为“处理结束”。失败与授权拦截样式未在界面复测。
- 局限：每请求独立记录，保留最近四条；只展示实际发生的事件与已知业务原因。未改变交易校验与工具权限，不涉及数据库和配置变更。回退时恢复上一版编排与客户端即可。

## 2026-12-22 · 购物车写入保护与执行回执

- [目标和字段校验](app/agent/cart_guard.py)结合用户原话与本轮购物车快照限制修改和删除。[执行层](app/agent/orchestrator.py)按实际回执汇总结果，区分未执行、部分完成和待核对，延后购物车正文放行。
- [同事务回执](app/store/receipts.py)记录操作键、参数指纹和结果，提交超时只查回执。同一消息 ID 换正文或附件返回 409。[修复复盘](scripts/bench/TOOL_FIX.md)记录 20 次故障、对照与重发请求及 10 条正常操作，固定输出回放均符合断言。Python 测试 249 通过、20 跳过。
- Python 默认启用，首次写入按需建表。可能增加首正文等待和快照存储，复杂表达可能需澄清。回退时停止写入、核对未决请求并整体恢复上一版服务，保留回执表。

## 2026-12-22 · 工具调用可靠性诊断

[调研与逐项结果](scripts/bench/TOOL_DIAGNOSIS.md)核对 Anthropic、AWS 实践及 LangGraph、OpenAI Agents SDK 源码。[隔离回放](scripts/bench/tool_diagnosis.py)复核两组历史记录，重放旧食盐回答，并在 17 个场景和 3 次重发中检查 SSE、Trace 与最终购物车。复现错删、越过用户指定数量、无成功回执却报成功、同键异参返回旧回复及提交后丢回执。当前 20 个历史写任务均通过，故障注入不代表线上频率。相关回归 57 项通过。仅新增诊断和文档，脚本写入隔离测试账号，不调用云端模型，业务路径无须回退。

## 2026-12-22 · 长期偏好持久化

- 旧画像缓存失效后只能从近 30 天、最多 30 条历史重建。[MySQL 仓库](app/store/memories.py)新增 `user_memories` 和 `memory_jobs`。[后台任务](app/conversation/long_term.py)增量提取本人偏好，按来源序号防止旧值覆盖，按租约恢复中断任务。仅放行通过风控且执行成功的消息。支持按属性遗忘、全部遗忘和删除来源会话后清除关联偏好。
- [14 项专项验证](scripts/bench/memory/PERSISTENCE.md)在隔离库通过，含 13 项固定模型输出和 1 项真实 Qwen 纠正鞋码。新进程可读取来源时间回拨 60 天、又隔了 51 条消息的偏好。全套回归 233 项通过、20 项跳过，其中真模型专项单独通过。该测试验证存储行为，不衡量线上画像准确率。
- 默认关闭，仅在明确配置的账号上启用。增加后台推理和数据库写入，不回填旧聊天。遗忘保留版本标记和原始聊天。停用时关闭 `SHOP_MEMORY_PERSIST`、旧偏好回查及跨会话开关，清空 `SHOP_MEMORY_ACCOUNTS` 并重启，已写入的数据仍保留。

## 2026-12-22 · 多轮上下文与只读回问实验

- [源码调研](scripts/bench/memory/SOURCE_REVIEW.md)后新增[结构化状态与证据选择](app/agent/memory/state.py)、[按账号隔离的上下文读取与预热](app/conversation/context.py)。模型选择证据编号，后端校验并回填。可通过 `SHOP_MEMORY_READBACK=0` 停用只读回问，`SHOP_MEMORY_PREWARM=0` 停用旧缓存预热。
- [24 条合成用例、96 次组件对照](scripts/bench/memory/RESULTS_V2.md)中，同会话原链路 3/8，扩大原文窗口和回填摘要各 7/8，结构化任务状态 5/8。跨会话原文 7/8，结构化画像 8/8，追加 BGE 排序未增加命中。暂缓额外压缩模型与画像向量索引。
- [21 次有效 SSE 回放](scripts/bench/memory/V2.md)中，6 道回问题首正文平均等待从原链路 21.01 秒升至直接回注的 23.54 秒。只读路径在相同 6 题上预热复测为 2.39 秒，另 3 题冷启动均值 10.91 秒。预热在计时前完成，复测题参与过开发，不能外推为全站提速。

## 2026-12-22 · 序号加购与记忆诊断

- [商品指代解析](app/agent/memory/references.py)修复“第 12 款”误匹配第一款的问题。明确加购、路由序号和单轮展示列表一致时跳过记忆模型，保留授权与数量校验。[10 对加购回放](scripts/bench/memory/PAIRED.md)平均等待 8.314 → 4.650 秒，9 对变快、1 对变慢。默认启用，设 `SHOP_MEMORY_ORDINAL=0` 回退快捷路径。
- [30 条开发题](scripts/bench/memory/EVIDENCE.md)暴露历史裁剪和本人、亲友偏好混淆。[原话回查](app/agent/memory/preferences.py)在 15 题中找到 14 条目标引文，仅衡量证据覆盖。启用会把候选原话交给模型，`SHOP_MEMORY_PREFERENCES` 默认关闭。

## 2026-12-20 · 知识检索融合与 FAQ 离线评测

- [知识排序](app/rag/knowledge_fusion.py)在原筛选允许的候选内融合规则与向量名次，缺少向量时沿用原序。[原作者 100 件商品、992 个片段](scripts/bench/KNOWLEDGE_RAG.md)的 300 条原题离线回放，前五命中 239 → 275。新入库片段最多保留 800 字符，按命中词返回最多 160 字符。旧截断内容需重新入库。
- [439 条 FAQ 原题](scripts/bench/OFFICIAL_FAQ.md)纯向量前五全命中，另建 [100 条改写题](scripts/bench/faq100/README.md)降低原文匹配影响。[五组离线实验](scripts/bench/faq100/ABLATION.md)中，BGE-M3 加精排使 Hit@5 从 83% 升至 95%，P95 从 70.98 增至 171.62 毫秒。精排未设为生产默认，与 5000 件商品检索独立统计。

## 文本商品检索诊断 01

[诊断报告](scripts/bench/RAG_DIAGNOSIS.md)。150 条复跑顺序一致，34 条未命中中 22 条首次丢光已标正例发生在品牌类目过滤。全量商品读取均值 232.88 毫秒。新增隔离计时和离线诊断，未改业务逻辑。

## 2026-12-18 · Qwen3.8-Flash 动态案例路由

[全量对照与逐轮记录](scripts/bench/CASE_FULL.md)。两版均完成 30/30，40 轮首次有效结果均值 17.67 → 13.30 秒，P95 26.09 → 22.84 秒。修复价格槽位和意图冲突、条件数组回退。原始输出回放 40/40，另做两条端到端复测。184 项测试通过、19 项跳过。本机 DMX Flash 启动配置默认使用案例路由，显式 SHOP_ROUTING=two 可回退。

## 2026-12-18 · 先展示符合条件的商品再追问

[失败分析与固定候选回放](scripts/bench/CASE_PILOT.md)。仅调整案例版无品牌选品的搜索结果提示。原被子问题回放展示三张卡，第一款可解析。100 元预算反例未展示超预算商品。172 项通过、19 项跳过。未改 Go、原两级基线或加购授权。

## 2026-12-18 · 案例路由配对实测

[实验报告](scripts/bench/CASE_PILOT.md)和[理想网络统计](scripts/bench/ideal_route_report.py)。6 个任务，8 轮，两级和案例版分别通过 6、5 项。双方都产生有效结果的 6 轮平均等待 17.40 → 12.39 秒。案例版被子推荐只追问、未展示商品，后续未加购。默认两级保持不变。新增重连区间记录，网络失败单独保留。164 项测试通过，19 项跳过。

## 2026-12-18 · 动态案例路由实验

- [方案、数据和回退方法](scripts/bench/CASE_ROUTING.md)。新增 SHOP_ROUTING=cases，默认两级保持不变。17 类 87 条案例加两条固定直答，BGE-M3 双路召回，联合提取意图、槽位和历史保留轮数，原有写授权继续生效。
- 49 条离线评测有 40 条在前四个案例中找到同意图示例。4 条真实 Flash 路由探针重试后符合预期，5 次连接异常保留。尚无端到端提速结论。全套 162 项通过、19 项跳过。

## 2026-12-18 · 免训练路由独立对照

[实验报告](scripts/bench/TRAINING_FREE_ROUTES.md)与[离线评测代码](scripts/bench/router_comparison.py)。Aurelio 官方 IndexedRouter 三种聚合各核对 131 条。vLLM 风格关键词规则在 49 条上正确 33、误判 3、拒判 13，旧版语义信号另测。未修改在线路由或调用付费模型。

## 2026-12-18 · 本地意图路由实验（已暂停，未启用为默认）

- [样本审计](scripts/bench/router_data.py)将两版 262 条去重至 219 条，按 ID 和近义组划分为 128/42/49 条。未微调 BGE-M3。[离线对照](scripts/bench/train_router.py)中逻辑回归与加权近邻分别答对 30/49 和 28/49。使用验证集拟合温度并选阈值，逻辑回归未达最低覆盖与精度要求。KNN 自身无需拟合分类权重，本轮有监督校准。
- [实验路由](app/agent/local_router.py)仅在 SHOP_ROUTING=hybrid 时尝试，默认两级不变。[离线核对](scripts/bench/check_router.py)中 KNN 通过置信度门槛 5/49，加保护后仅 3/49。另取购物评测 40 轮作探针，只有 2 轮本地接收。其余仍走原流程。
- 隔离库中热水袋修改数量从 16.516 秒降至 6.828 秒，删除食盐从 16.922 秒增至 30.313 秒。食盐本地路由耗时 61 毫秒，随后第一次 ReAct 请求耗时 24 秒。两组均执行正确，另测坐垫回退成功。5 次测试记录费用约 0.0158 元，计费返回 26/31。样本不足以判断整体收益。原始结果位于本机 .local/bench/local-router-v1 和 .local/bench/runs/hybrid-cart-01。137 项测试通过，19 项跳过。
- 暂停训练路线。免训练方案调研参考 [Aurelio IndexedRouter](https://github.com/aurelio-labs/semantic-router) 和 [vLLM Semantic Router](https://github.com/vllm-project/semantic-router)。待验证明确操作的确定性执行和只读查询的示例匹配，均未切换上线。

## 2026-12-18 · 单次意图路由小样本对照

- [单次分类](app/agent/intent.py)由模型输出意图，[映射表](app/agent/prompts/routing.py)确定路由与层级。SHOP_ROUTING=single 开启实验，缺省仍为两级。未知意图或格式错误回退，含结算、支付等关键词走原流程，未改变工具权限。
- [配对测试](scripts/bench/route_pilot.py)两组各 6 条任务、8 轮。[报告](scripts/bench/route_report.py)区分首张商品卡与首次符合任务目标的购物车快照。两组最终均通过 6 条。计入失败尝试后，单次路由没有缩短平均等待，不扩大上线。[逐条数据与口径](scripts/bench/ROUTE_PILOT.md)。
- [路由回归测试](tests/test_single_route.py)覆盖 17 个意图、异常回退和敏感操作分支。全套 128 通过、19 跳过。未改 Go 和 Android。

## 2026-12-18 · 缩短正文结束后的等待

- Android 在收到 message_end 前无法正常发送下一条。原来导购追问与会话摘要串行生成，现由[会话层](app/conversation/streaming.py)并发调度，[Agent](app/agent/orchestrator.py)负责生成追问。两项结束后再保存会话和结束推送。并发可能增加限流风险，设置 SHOP_PARALLEL_TAIL=0 可恢复串行调度。
- [评测采集](scripts/bench/run.py)与[报告](scripts/bench/report.py)增加首张商品卡、购物车快照、订单摘要、结束事件及最后一段内容后的等待。测量点在后端评测程序，尚未覆盖手机绘制。购物车快照可能是写入前的查询结果。
- [时序测试](tests/test_wait_metrics.py)覆盖并行、串行、单项异常和旧数据。全套 100 通过、19 跳过。按旧 Trace 估算导购每轮可少等 3.61 秒，尚未实测，不代表首段正文提速。

## 2026-12-18 · 购物车指代与授权

- [指代解析](app/agent/memory/references.py)区分加购和排除目标，冲突时不猜测。[写操作策略](app/agent/policy.py)区分不购买和取消勾选，限制附带改数量，拆分未授权与重复执行的错误。仍依赖词形和分句，复合修改可能需要拆开。
- [新增 22 条回归检查](tests/test_cart_scope.py)，修复前 13 条失败，修复后全部通过。[离线回放](scripts/bench/replay_cart_scope.py)原 21 次购物车写操作，仅两次授权结果改变。真实定向复测 multi-02 和 cart-10 均通过，记录费用约 0.009 元。没有重新跑完整 30 条。

## 2026-12-18 · 模型对照与基线

- 仅 DMXAPI 默认模型从 qwen4-35b-a3b 切为 qwen3.8-flash。设置 SHOP_DMX_MODEL=qwen4-35b-a3b 可切回。[配置](app/core/settings.py)与[请求客户端](app/llm/client.py)共用模型名。[评测启动器](scripts/bench/qwen.ps1)按模型分目录，网络失败按 Trace 重试。
- 同一批 30 条任务，均使用 V2 + P3、关闭思考。Qwen4 通过 22 条，Flash 通过 28 条，协议错误从 7 次降到 0 次。平均每轮耗时从 32.19 秒增至 36.78 秒。含重试记录费用约 0.078 元和 0.185 元，计费记录不完整。只做了一轮对比，未验证线上泛化。
- 原始结果在本机 `.local/bench/runs/`，该目录被 Git 忽略。两版目录分别为 `qwen4-cart-p3` 和 `qwen38-flash-cart-p3`，修复后两例在 `qwen38-cart-scope-check`。后续不要把旧目录的断点续跑当成新实验。

## 早期工作索引

|工作|实现与验证|
|---|---|
|Go 保留与 Python 重构|[架构、接口兼容与测试](README.md)，[事件驱动运行时](app/agent/runtime/)，[领域模型](app/domain/)，[工具注册](app/agent/tools/registry.py)，[Trace](app/agent/trace.py)|
|独立测试库与评测|[构建与复现](scripts/bench/README.md)，[原始基线](scripts/bench/BASELINE.md)，[问题诊断](scripts/bench/DIAGNOSIS.md)，[Qwen4 对照](scripts/bench/QWEN4.md)|
|工具协议与提示词|[V2 解析策略](scripts/bench/PROTOCOL_V2.md)，[购物车诊断](scripts/bench/CART_DIAGNOSIS.md)，[P0 至 P3 实验](scripts/bench/CART_PROMPT.md)，[提示词实现](app/agent/prompts/cart.py)。常规服务需显式设置 SHOP_PROTOCOL=v2 和 SHOP_CART_PROMPT=p3 才与该实验一致。|



