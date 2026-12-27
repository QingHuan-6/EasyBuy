# ShopAgent 记忆调研 01

本轮仅整理一手资料。下列外部案例不证明 ShopAgent 存在相同问题，也没有产生本地优化指标。

## 导购产品公开了什么

|一手资料|公开做法|证据边界|
|---|---|---|
|[Amazon Rufus 个性化购物](https://www.aboutamazon.com/news/retail/amazon-rufus-ai-assistant-personalized-shopping-features)|账户记忆结合购物行为与对话，影响商品搜索和回答。用户可以用对话查询、补充、纠正记忆。|产品行为可验证，文中未公开记忆表结构、冲突算法或单项收益。|
|[OpenAI Shopping Research](https://openai.com/index/chatgpt-shopping-research/)|询问预算、使用者与偏好，结合已开启的记忆，随本轮反馈调整。多约束评测按每条回答中满足用户要求的商品占比计分。|这是商品约束符合度。渲染首卡耗时、意图准确率和检索 Hit@K 各有不同含义。|

## Agent 执行框架怎么处理上下文

- [Pi 压缩文档](https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/docs/compaction.md) 与 [TypeScript 实现](https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/src/core/compaction/compaction.ts)。按上下文预算触发，保留近期原文，将前次摘要并入本次更新。切点避开工具结果，防止调用和返回分离。默认预留 16384 token，近期保留目标 20000 token，两者含义不同。它们是 Pi 的默认值，不是本项目选型。
- [Codex Agent Loop](https://openai.com/index/unrolling-the-codex-agent-loop/)。超过阈值后通过服务端 compact 接口取得更短的后续输入，包含不透明的压缩项。该接口机制不能假定在 Qwen 兼容接口上也成立。
- [Anthropic 上下文工程](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)。过度压缩可能遗漏稍后才显得关键的细节。团队建议从工具返回清理入手，在复杂轨迹上优先验证关键信息保留，再精简内容。
- [Anthropic 长任务 Harness](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)。仅靠压缩仍出现跨窗口交接不清、过早宣布任务完成。团队引入功能清单、进度文件、版本提交和端到端检查。这是软件开发案例，迁移到导购时只能借鉴任务状态与结果核验的思路。
- [OpenAI 内部数据 Agent](https://openai.com/index/inside-our-in-house-data-agent/)。针对难以从其他来源推断的纠正、筛选条件或约束，提示用户保存，允许手工编辑，并区分个人和全局作用域。结果评估比较实际查询输出。

## 依据上述资料可做的本地诊断，尚未执行

1. **短期上下文**。从真实 Trace 统计各轮实际输入 Token、旧工具结果占比、压缩触发次数与首个有效结果延迟。确认当前请求有没有接近窗口限制。若无压力，不以节省 Token 为由直接加摘要调用。
2. **任务状态**。用现有推荐列表及购物车快照核验多轮改口后的商品 ID、数量与最终写入。保留用户实际见到的卡片顺序，分别判断历史引用和工具执行是否正确。
3. **长期偏好**。固定商品库，配对回放无历史、相关偏好、临时替他人购买、用户纠正后的同一查询。按可核验字段统计满足全部明确约束的推荐商品占比，单列空结果、旧偏好误用和纠正生效率。缺少可验证字段时单列未判定，不从商品文案推测。

结果按样本数和具体失败轨迹记录。先判断哪些问题真实存在，再选择压缩、结构化状态或偏好记忆。尚未选定记忆框架。
