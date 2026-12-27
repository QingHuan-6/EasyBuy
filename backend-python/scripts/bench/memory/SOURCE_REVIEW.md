# ShopAgent 记忆选型依据

按 GitHub 提交固定阅读版本。只检查开源代码路径，未运行这些框架或对比它们的得分。下文的业务约束和实验设计属于 ShopAgent。

## Mem0 · 写入时检索旧事实

- [Memory._add_to_vector_store](https://github.com/mem0ai/mem0/blob/01e71093f862b7a76d83384433f7be3a955da06e/mem0/memory/main.py#L881-L1115) 的推断分支读取会话最近 10 条记录，用本批消息检索身份范围内的 Top 10 旧事实。旧 ID 临时编号，单次 LLM 调用抽取，批量向量化，依据已召回记录和本批哈希去重。只将确认写入的结果记为 ADD。这个去重范围不能保证全库唯一。
- [增量抽取提示](https://github.com/mem0ai/mem0/blob/01e71093f862b7a76d83384433f7be3a955da06e/mem0/configs/prompts.py#L468-L570) 要求记录变化前后、临时性、相关旧事实。不能从同文件的旧提示推断默认路径会自动更新或删除旧值。显式 update/delete 另有入口。
- [检索](https://github.com/mem0ai/mem0/blob/01e71093f862b7a76d83384433f7be3a955da06e/mem0/memory/main.py#L1642-L1712) 扩大向量候选集，使用存储支持的关键词分数和实体加分，过滤过期项。此处候选来自语义结果，关键词单独命中未必入选。
- 取舍：学习写前查重和变化记录。鞋码等单值字段要有明确生效版本。先用 SQL 精确查询，开放式偏好漏召回时再测 BGE-M3。

## Letta · 区分常驻块和按需读取

[服务端归档提交](https://github.com/letta-ai/letta/commit/87fd37aab68c7bdd0d66fe63751553756f6af3e5) 的父提交保留实现，以下均指该历史版本。
- [Memory](https://github.com/letta-ai/letta/blob/56ba9c25552605eec89de8ed3dc6394b625c1993/letta/schemas/memory.py#L122-L174) 将带标签、描述和值的块渲染进上下文。[BlockManager](https://github.com/letta-ai/letta/blob/56ba9c25552605eec89de8ed3dc6394b625c1993/letta/services/block_manager.py#L211-L274) 跳过无变化写入，在需要时重建关联提示。
- [工具执行器](https://github.com/letta-ai/letta/blob/56ba9c25552605eec89de8ed3dc6394b625c1993/letta/services/tool_executor/core_tool_executor.py#L278-L390) 支持按 agent、标签、时间范围等查档案。memory_replace 拒绝只读块，要求旧文本唯一匹配。
- 取舍：当前购买对象、预算、推荐列表由服务端维护。模型只能提出变更，不能改写已展示的 SKU 顺序或交易结果。跨会话仅按需读本人偏好。

## LangMem · 按用户隔离、比较差异、延后写入

- [管理器参数](https://github.com/langchain-ai/langmem/blob/fe6d15e70d8bb0747683be4ac251f7841d8fafad/src/langmem/knowledge/extraction.py#L1666-L1680) 默认按用户命名空间隔离，允许插入，删除默认关闭。[invoke](https://github.com/langchain-ai/langmem/blob/fe6d15e70d8bb0747683be4ac251f7841d8fafad/src/langmem/knowledge/extraction.py#L1139-L1284) 可由模型构造搜索或按不同跨度的最近消息搜索，合并旧记录与抽取输出，计算写入和删除集合。
- [本地后台执行器](https://github.com/langchain-ai/langmem/blob/fe6d15e70d8bb0747683be4ac251f7841d8fafad/src/langmem/reflection.py#L273-L331) 支持延迟提交，同线程新任务尝试取消待处理旧任务。若只传最后一轮，取消前一任务会漏掉早先事实。应按未处理消息区间补读，不能把取消当成持久化保障。
- [短期摘要](https://github.com/langchain-ai/langmem/blob/fe6d15e70d8bb0747683be4ac251f7841d8fafad/src/langmem/short_term/summarization.py#L154-L224) 兼顾触发阈值与剩余预算，并按工具调用 ID 保留对应结果。
- 取舍：先复用 Pydantic 和 MySQL。若启用后台抽取，按来源消息幂等，校验版本，防止延迟任务覆盖纠正或恢复已删除内容。

## Pi · 预算触发和可重建上下文

- [触发条件](https://github.com/earendil-works/pi/blob/ba39a2dff5ed2d709923f3d34a330ad3663ae9a5/packages/coding-agent/src/core/compaction/compaction.ts#L267-L270) 为启用压缩且上下文消耗超过窗口减预留量。[切点](https://github.com/earendil-works/pi/blob/ba39a2dff5ed2d709923f3d34a330ad3663ae9a5/packages/coding-agent/src/core/compaction/compaction.ts#L448-L511) 按近期 token 预算从后往前找合法边界，标记跨轮切分。
- [增量摘要](https://github.com/earendil-works/pi/blob/ba39a2dff5ed2d709923f3d34a330ad3663ae9a5/packages/coding-agent/src/core/compaction/compaction.ts#L698-L733) 接收前次摘要。[回放](https://github.com/earendil-works/pi/blob/ba39a2dff5ed2d709923f3d34a330ad3663ae9a5/packages/coding-agent/src/core/session-manager.ts#L494-L511) 使用压缩记录、从 firstKeptEntryId 起保留的历史和后续新增记录。
- 取舍：记录摘要覆盖到哪一条消息，避免重复拼接。先验证已有摘要回注。商品编号与工具结果保留结构化原值。

## ShopAgent 验证顺序

[30 道开发题记录](EVIDENCE.md) 只测中间信息。mem-02 的 5 条历史被裁到 0，mem-21 至 25 在同会话查询中无记录，mem-26 和 30 涉及他人信息。分别对应上下文选择、跨会话访问、事实归属三个问题。单纯扩大窗口无法覆盖后两类。

1. 先冻结独立测试题，留出账号隔离、拒绝记忆、纠正、删除、代购、切换类目和无依据应追问等负例。开发题继续用于定位。
2. 同会话逐项比较原版、扩大窗口、已有摘要回注、结构化任务状态。记录路由裁剪前后证据、最终约束满足率、商品 ID 正确率、首个有效 SSE 等待和输入 token。
3. 跨会话在授权的隔离测试账号比较关闭、原文回查、结构化事实。错人、越权、已删除事实复现单独列出。若精确查询漏掉语义相关偏好，再加向量召回对照。
4. 仅在写入阻塞或上下文预算实测成为问题时评估异步写入或压缩。网络失败重试并保留记录，单列重试耗时。不得将中间证据命中写成端到端成功率。
