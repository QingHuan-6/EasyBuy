# ShopAgent 记忆专项 01

## 源码与 Trace

[Go 记忆模块](../../../../backend/src/agent/memory.go) 和 [Python 历史读取](../../../app/conversation/sessions.py) 都按账号和会话隔离，默认窗口 24 小时、5 轮。Go 在检索提示中按时间正序给出商品序号、卡片与时间，单条问题默认截到 400 字符，助手回答 1200 字符。Python 逆序保存候选与展示 ID，截断回答至 1200 字符，问题没有同等截断。动态案例路由只看最近三条用户输入的末尾各 160 字符，上一轮边界和本轮 keep 还会缩短可用历史。

两版均使用旧摘要与最近问答生成增量会话摘要，Go 最多 260 字符，Python 最多 200 字符。Python 的 previous_summary 用于更新摘要和并发检查，会话列表支持搜索摘要，未发现它进入下一轮商品指代检索。旧工具完整返回没有通过该历史读取路径逐轮追加。现有样本不足以证实 Token 膨胀，暂不新增压缩模型。

[历史审计](../memory_audit.py)复核原路由 30 项 40 轮。10 次记忆提取都只有一条历史，规则 ID、应用 ID 和最终购物车一致，平均检索 4940 ms，中位 4296 ms。尾部摘要 40 条 Trace，平均 4614 ms，与追问并行，不能计作首张购物车等待。已有 187 条用量回执共 135539 输入 Token，检索 10 条 7440，摘要 39 条 11839。回执不完整，导出事件缺少各消息的 Token 明细，无法据此计算工具结果占比。

## 加购的对照实验

[配对报告](PAIRED.md)覆盖 10 对第二轮序号加购，平均等待 8.314 → 4.650 秒，下降 44.1%，9 对变快，1 对变慢。当前默认启用 SHOP_MEMORY_ORDINAL，可设 0 回退。只在明确加购、路由序号与单轮展示列表一致时跳过记忆模型，仍经授权、数量校验和真实加购工具。另修复第12款被截成第一款的规则错误。两组都含序号修复，未观察到修复前发生真实误写。

## 记忆组件测试

[30 条合成用例](cases.jsonl) 经 SQLite 模拟历史读取，真实调用 BGE 与 Qwen3.8-Flash 做案例路由和记忆提取。仅预置用户发言、模拟助手简答和商品列表，未模拟此前各轮的 keep 边界。结果见[逐题证据](EVIDENCE.md)。5 条序号解析、5 条追加约束、5 条预算更新均保留目标信息，未验证最终商品是否满足条件。长距离 1/5，跨会话 0/5，冲突 3/5。跨会话 0/5 符合原有隔离策略。长距离 5 轮时存储层能读到尺码但路由丢弃，10、20、30 轮已超窗口。冲突题两次仅保留亲友信息。

[实验性原话回查](../../../app/agent/memory/preferences.py)复用相同路由判定，15 道个人偏好题中 14 道获得与目标一致且可逐字核验的引文，另 1 道无案例路由结果，沿用原提取结果。没有训练或持久化新画像。上述比例是组件证据覆盖，不能写成问答正确率。长距离五题复用同一事实，样本量小且已用于开发。

SHOP_MEMORY_PREFERENCES=1 开启同会话回问，限近 24 小时最近 30 条已完成记录。再设 SHOP_MEMORY_CROSS_SESSION=1 才读取同账号近 30 天最近 30 条。两者默认关闭。仅适用于动态案例路由的个人追问，按规则排除部分敏感内容后会向配置的模型传递历史用户原话。过滤并非完备脱敏，尚无用户级授权界面，暂仅供隔离测试。证据可能脱离上下文，不能用于交易授权。

## 复核

在 backend-python 下运行以下命令，均不发起云端请求。

```powershell
.\.venv\Scripts\python.exe -m scripts.bench.memory_audit
.\.venv\Scripts\python.exe -m scripts.bench.memory.probes
.\.venv\Scripts\python.exe -m scripts.bench.memory.evidence
.\.venv\Scripts\python.exe -m scripts.bench.memory.compare
```

原始数据在 .local/bench/runs/memory-ordinal-01。live.py、model_probe.py 和 preferences_eval.py 分别为加购回放、记忆提取和引文消融入口，需要模型凭据。旧结果保留时会跳过已有编号。回放采用项目隔离评测库，未进入用户日常商城。

[Mem0、Letta、LangMem、Pi 源码对照与实验顺序](SOURCE_REVIEW.md)

[第二轮实验、技术选型与复盘](V2.md) · [逐题结果](RESULTS_V2.md)

[长期记忆 MySQL 持久化与 14 项专项验证](PERSISTENCE.md)
