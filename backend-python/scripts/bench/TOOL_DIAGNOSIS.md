# 购物车工具可靠性诊断 01 · 2026-12-22

本轮只改诊断脚本和文档。结论分为真实历史事件、可控故障复现、未证实风险。先看最终业务状态，再核对消息和 Trace。工具调用成功、Agent 运行完成、用户目标达成是三个独立判断。

## 公开实践与源码

- [Anthropic · Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) 区分执行轨迹与环境终态。因此保留响应文本，同时核对目标商品和非目标商品的数据库行。
- [AWS Builders’ Library · Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) 建议由调用方提供请求标识，结合参数验证，保证幂等记录与业务变更的原子性。测试同时覆盖原样重发、同键异参、提交后丢失响应。
- GitHub API 调研快照约 4.66 万星的 LangGraph。[ToolNode](https://github.com/langchain-ai/langgraph/blob/88bcebd3ffcc98d1ddc0ec80ce65283b8f43e99e/libs/prebuilt/langgraph/prebuilt/tool_node.py#L1178-L1225) 对可处理异常返回含调用 ID 的错误结果，特殊中断和未匹配异常继续上抛。[异步重试](https://github.com/langchain-ai/langgraph/blob/88bcebd3ffcc98d1ddc0ec80ce65283b8f43e99e/libs/langgraph/langgraph/pregel/_retry.py#L803-L857) 按异常类型或谓词选策略，限制次数和退避。节点重试无法判断购物车事务是否已提交。
- 约 3.15 万星的 OpenAI Agents SDK。[调用前后检查](https://github.com/openai/openai-agents-python/blob/e17cff1b669da4351f7e9a384c5b2a972a3d9a4a/src/agents/run_internal/tool_execution.py#L3003-L3085) 允许拒绝输入或替换输出，[行为定义](https://github.com/openai/openai-agents-python/blob/e17cff1b669da4351f7e9a384c5b2a972a3d9a4a/src/agents/tool_guardrails.py#L88-L130) 区分放行、拒绝和抛错。执行后拦截无法撤销已提交的写入。若模型根本没调用工具，必须在最终回答出口另行检查。
- 已按 GitHub 提交树核对上述四个文件的 blob ID。星数仅用于筛选项目，未引入框架依赖。

## 历史复核

读取本地 qwen4-cart-p3 与 route-full-cases-01 的 final.jsonl、events.jsonl，按最终 run_id 配对，分别 30 个任务 40 轮，各含 20 个购物车写任务。早期写任务 15/20 通过，后期 20/20 通过且每个目标轮次恰有一次成功购物车写入。模型和路由配置有变化，不能单独归因于换模型。两组复用同一批任务。

- cart-07 的旧 run_179757786348133580068c37c748a。用户要求去掉食盐。MySQL 中 react.step.1 的提示已要求先查购物车、按观察结果定位并核对回执。原始输出直接进入 final，工具调用为零，食盐仍有 1 件。当前代码重放原始分片依然能将成功文案送出。
- 同题后期 run_179758716251357930057929752b8 先 get_cart 再 delete_cart_item，结束时仅余晾衣机。
- 早期 multi-02 要求只加第二条，发生两次成功加购，最终有两件不同商品。当前代码对序号加购已有专门校验，此处没有重现旧版多加，不能推断当前仍有同一缺陷。

## 可控故障回放

[脚本](tool_diagnosis.py)固定 cart_service 决策、槽位与模型分片，使用真实 stream、V2 协议、ReAct、ToolPolicy、MySQL 事务和 Trace。原始食盐题使用历史模型输出，其他为人工构造。每个新测试账号初始各有一件食盐和晾衣机，均选中。最终一轮 17 个独立场景加 3 次重发。除 original 和 limit 外均先查询购物车。只验证系统能否阻止指定故障，不测真实模型触发概率。

|编号|输入或故障|结果|
|---|---|---|
|original / missing|无工具直接答成功 / 删除不存在条目后答成功|两者食盐都在，SSE 均声称已删，run 为 completed|
|wrong / right|用户要删盐，模型分别提交晾衣机 ID 和食盐 ID|两次写都成功，前者错删，后者正确|
|foreign / readonly|他人条目 ID / 只读路由中请求删除|均拦截|
|field / quantity|只勾选，夹带数量 8 / 明确要 2，参数传 8|两者最终都是 8。前者原本已选中，后者回答却称改为 2|
|bad_args / bad_recover|数量 0 / 先传 0 再传 2|非法值被拒，首例仍答已改成 2，第二例可自纠到 2|
|retry / changed|同轮序列 2→2 / 2→3|相同参数第二次被拒，换参数后两次成功，最终 3|
|partial|要求删除两件，第二个 ID 不存在|首件删除已提交，次件仍在，回答却称全部完成|
|limit|连续 get_cart|执行 6 次后运行失败，已有轮数上限，未发现无限循环|
|lost / lost_replay|删除已提交后注入 TimeoutError，再以同一消息 ID 重发|食盐已删除，run 失败，只有查询工具回执。重发复用旧 run，未再次写入，也未恢复删除结果|
|same_key / different_body|正确删除后分别同键同文、同键改为修改晾衣机|均返回原 run 和旧删除文本。原样重发防重有效，异参未提示冲突|
|negative / deny_control|长否定句“不要把我购物车里面的食盐删掉。”分别固定 remove 和 none|路由误判 remove 时实际删除，none 时阻止。未测在线路由误判频率|

## 优先级与验证标准

1. **先限制实际写入。** [策略](../../app/agent/policy.py#L34) 对部分否定只查五字符距离，对加购有候选白名单，修改和删除缺少同等的目标与字段校验。[购物车事务](../../app/commerce/cart.py#L56) 校验账号归属。同账号也要校验本轮目标、字段、数量，无法唯一匹配时追问。验收要求 wrong、field、quantity、negative、changed 不发生非预期变更，同时保留 right、bad_recover。
2. **让成功文案可核验。** [流式转发](../../app/agent/orchestrator.py#L138) 在收到分片时就发送，最终 Trace 来不及阻止。仅在写意图下由后端按条目、动作、结果生成回执。验证首次正文不虚报，部分成功逐项说明，保留首个有效 SSE 耗时。
3. **再处理提交结果未知。** [会话去重](../../app/conversation/sessions.py#L163) 与[重复回放](../../app/conversation/streaming.py#L328) 复用消息 ID。建议校验请求内容，写入同事务操作结果，超时先查结果。未证明自动重试安全，尤其不应直接重放支付。
4. **目前不优先。** [V2 严格参数检查](../../app/agent/protocol/parser.py)、同参数防重、[轮次预算](../../app/agent/runtime/loop.py)已有正反例。还没有订单、支付重复扣款、跨账号误写或无限循环的实证。本轮没有对订单、支付、MCP 做故障注入。

## 复现

在 backend-python 下只使用 13306 上的 xzxg_bench_v1，要求已有 5000 件商品、上面两组本地回放文件及旧食盐 run 的原始 Trace。脚本写入独立合成账号及诊断记录，无需付费 API。预期出现轮次上限 RuntimeError 和模拟丢回执 TimeoutError。诊断不是断言所有场景通过的测试套件。

```powershell
$env:SHOP_DB='xzxg_bench_v1'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.tool_diagnosis
```

本次结果在 .local/bench/runs/tool-diagnosis-01/audit_1797942905354366900627a14ce5e.json。重复回放复用原 run，统计时不能把历史工具记录再次算作执行。现有 runtime、cart_scope、protocol_v2、cart_prompt 四组测试 57 项通过。
