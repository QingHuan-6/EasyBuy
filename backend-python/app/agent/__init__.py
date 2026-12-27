"""导购 Agent 的阅读入口。

从 orchestrator.ShopAgent.respond 查看一次请求如何分流。
模型需要连续调用工具时，进入 runtime.loop.run_loop。
对话的持久化、取消和 SSE 推送由 app.conversation.streaming 管理。
"""
