# 购物车写入保护与执行回执 · 2026-12-22

接续[故障诊断](TOOL_DIAGNOSIS.md)。此次修改 Python 后端，未修改 Go 与日常商城数据。诊断脚本固定路由和模型分片，使用隔离 MySQL、真实协议解析、工具执行及 SSE。原始输出来自历史记录或故障注入，不消耗云端模型额度。

## 七类问题的前后对照

|场景|此前|修复后|
|---|---|---|
|wrong 要删盐却提交晾衣机 ID|错删晾衣机|两条记录均保留，要求确认|
|quantity / field 指定 2 件却传 8，或选中夹带改量|均变成 8 件|均保持原数量 1|
|original / missing / bad_args 无调用、无效目标、数量为零|模型成功文案直接发出|首段正文明确未执行，未写入成功回执|
|negative 长距离否定、路由误判 remove|实际删除|拒绝变更|
|partial 删除两件只成功一件|声称全部完成|逐项给出已删和未删商品，第一笔保留|
|different_body / changed 同键异参、同轮擅自改量|复用错误答案或覆盖数量|同键异参返回 HTTP 409，第二次改量被拒，保留 2 件|
|lost / lost_replay 提交后丢响应|删除已生效但 run 失败|读取唯一已提交回执，首次回复和重发一致，无重复写入|

## 实现与取舍

- [购物车约束](../../app/agent/cart_guard.py)依据本轮 get_cart 返回的条目 ID、顺序、名称和用户原话，复核删除、选中和数量。无法确认时拒绝。名称匹配和中文数量解析使用有限规则，复杂别名、多个规格和复合指令仍可能误拦或误判。[授权策略](../../app/agent/policy.py)同时保留短距离跨标点否定和同分句长距离否定识别。
- [Agent 执行](../../app/agent/orchestrator.py)对购物车 ReAct 文本延后放行，已识别的写意图由后端汇总工具结果。读请求另有成功话术检查，不能保证覆盖任意自然语言。状态与卡片仍可即时推送。首正文可能变慢，未测在线延迟。多商品逐项提交，不保证全有或全无。Trace 新增 tools.grounding 和 tools.recovery，判定业务结果应看 confirmed、pending、uncertain 和数据库终态。
- [消息去重](../../app/conversation/sessions.py)在账号和会话内核对去掉首尾空白的正文及附件。相同客户端消息 ID 携带不同内容返回 message_conflict。[事务回执](../../app/store/receipts.py)用账号、run、操作类型与目标派生操作键，对规范化参数计算指纹。同一条购物车记录的改删共用一个操作键。首次事务写入按需建 agent_write_receipts 表，需要建表权限。回执保存结果快照，需考虑存储增长和访问控制。新消息 ID 不会自动判作重试。
- [重发恢复](../../app/conversation/streaming.py)在结果未知时按账号和 run 回查，恢复已确认的购物车快照。提交超时不重试写入，核验失败提示用户先核对。仅对同一个 MySQL 事务的写入提供此保证，未验证外部支付、跨库操作或进程崩溃后仍处于 running 的请求。

## 复现与验证

使用 [tool_diagnosis.py](tool_diagnosis.py) 的原 17 场景、3 次重发及 10 条正常改量、删除、取消勾选。30 次请求均符合断言。limit 仍按预期在 6 轮后失败。另有 [16 项专项测试](../../tests/test_write_receipts.py)，包括并发加购只增一次、回执插入失败回滚、附件冲突、未确认后重发恢复和模型提前结束。全套 Python 测试 249 通过、20 跳过（19 项本地演示集成及 1 项付费记忆测试）、2 个依赖弃用警告。没有测真实模型准确率或线上故障率。

在 backend-python 下，使用原诊断所需本地数据、历史 Trace 和专用 13306 项目库。测试保留合成账号与回执。

```powershell
$env:SHOP_DB='xzxg_bench_v1'
$env:SHOP_TOOL_MYSQL_TEST='1'
$env:SHOP_MEMORY_MYSQL_TEST='1'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.tool_diagnosis
.venv/Scripts/python.exe -X utf8 -m pytest -q -p no:cacheprovider
```

本地结果位于 .local/bench/runs/tool-diagnosis-01/。基线 audit_1797942905354366900627a14ce5e.json，修复后 audit_1797943565973949700250a28fb5d.json。当前脚本已加入修复后断言，旧版结果仅供比较。

## 上线与回退

随 Python 代码启用。首次写入前也可由具备权限的账号提前执行建表。回退时先停止接收写入并核对进行中请求，再整体恢复上一版 Python 服务，保留回执表用于对账。不要在运行中删表或重放结果未知的交易。
