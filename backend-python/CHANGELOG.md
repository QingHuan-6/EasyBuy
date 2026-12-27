# ShopAgent Python 二开变更记录

[简历与面试材料](resume/README.md) · [ShopAgent 项目 LaTeX](resume/ShopAgent-2026-12-18.tex)

截至 2026-12-22，按最近改动优先排列。本文汇总已落地的主要改动，不代替 Git 历史。[迭代计划](scripts/bench/ITERATIONS.md)单独记录待验证的方案。后续每次改动补记问题、方案、代码、验证口径、代价和回退方式。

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



