# 写操作回执与工具可靠性边界验证 · 2026-12-27

对应 [ITERATIONS.md](ITERATIONS.md) 第三阶段与工具可靠性“下一步”。包含四组：固定分片故障对照（回执开/关）、真实模型 30 条任务（回执开/关）、额外留出集 10 条、订单与支付边界 10 场景。

## 实验开关

[orchestrator.py](../../app/agent/orchestrator.py) 增加 `SHOP_CART_RECEIPT`（默认 `1`）：设为 `0` 时关闭回执文案校验（`grounded`/`buffer_cart` 及写工具触发置位），复现“加入回执检查前”模型文案直出的行为。目标、数量、字段校验（`cart_guard`）与权限策略不受该开关影响。生产默认行为不变。

## 一、固定分片故障对照

[tool_diagnosis.py](tool_diagnosis.py) 原有 32 项（20 故障/对照/重发 + 10 正常改量/删除/取消勾选 + 2 历史归档），新增 SSE 事件时序记录后分别以 `SHOP_CART_RECEIPT=1/0` 运行一次，由 [receipt_compare.py](receipt_compare.py) 对比。原始审计在 `.local/bench/runs/receipt-compare-01/`。

~~~powershell
$env:SHOP_DB='xzxg_bench_v1'; $env:SHOP_DIAG_DIR='receipt-compare-01'; $env:SHOP_DIAG_TAG='on'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.tool_diagnosis
$env:SHOP_CART_RECEIPT='0'; $env:SHOP_DIAG_TAG='off'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.tool_diagnosis
.venv/Scripts/python.exe -X utf8 -m scripts.bench.receipt_compare
~~~

| 指标 | 回执开 | 回执关 |
|---|---:|---:|
| 虚报成功（声称变更但购物车未变） | **0** | **7**：original、missing、wrong、field、quantity、bad_args、negative |
| 部分成功回答 | 逐项说明“其余商品未删除：晾衣机” | “都删除了。” |
| 错误终态（购物车≠安全预期） | 0 | 0（cart_guard 仍在生效） |
| 误拦（4 个正常写场景 + 10 条正例） | 0 | 0 |
| 首正文等待 均值 / P95 | 338.0 / 438 ms | 303.1 / 391 ms |
| message_end 均值 / P95 | 407.8 / 547 ms | 408.0 / 516 ms |
| 首段文字早于成功回执 | 0 / 18 | 0 / 18 |

- 回执检查把 7 个“未执行却称成功”场景全部拦住，代价是首正文 +34.9ms、整轮约持平（本地桩模型，不含真实网络）。
- “首段文字早于成功回执”在这批固定分片里两组都是 0/18：脚本均为“先工具调用、后正文”，该口径在真实模型轮次中另测。

## 二、真实模型 30 条任务（回执开/关）

[tail_paired.ps1](tail_paired.ps1) `-Receipt off` 复用同一批 30 条任务、40 轮（qwen3.8-flash + cases + V2 + P3），与 `parallel-tail-on`（回执开、尾部并发开）对比；结果在 `.local/bench/runs/receipt-off-30/`。

| 指标 | 回执开 | 回执关 |
|---|---:|---:|
| 通过 | 30/30 | 30/30 |
| 错误轮次 | 0 | 0 |
| 声称变更的轮次 / 虚报 | 22 / 0 | 20 / 0 |
| 回答含“未执行/未授权/无法/不能”（误拦迹象） | 0 | 0 |
| 写轮次首文字早于成功回执 | 0/20 | 0/20 |
| 写轮次 ttft − 成功回执 均值 / 中位 | 638 / 445 ms | 427 / 352 ms |
| ttft 均值（40 轮） | 4135 ms | 4009 ms |
| 记录费用 | 0.09944 元 | 0.09633 元 |

- 当前模型与 V2 协议在 30 条任务上没有触发虚报，回执开关对通过率与首正文等待影响在百毫秒级；虚报防护的价值由上面的固定故障注入验证（7 → 0）。
- 回执开启时首段文字比成功回执晚约 0.21 秒（638 vs 427 ms 的差值）。

## 三、额外留出集（购物车写任务，后扩至 30 条）

[holdout.py](holdout.py) 单轮任务（改数量/删除/取消勾选，含“先别删”“别删”“勾选去掉”等措辞），按商品标题含关键词挑选目标，结果在 `.local/bench/runs/holdout-on`、`holdout-off`。

- 首版 10 条：修复前两组均 6/10 通过，0 虚报。4 条被目标解析拒绝：hold-03“食盐先别删，数量改成2件”、hold-08“晾衣机暂时不要了，取消勾选即可”、hold-09“不要删食盐，把它改成3件”、hold-10“把购物车里的晾衣架从车里删掉”。Trace 核对模型 4/4 都选对了 `cart_item_id`，是规则层误拦。
- 第一次修复（见 CHANGELOG“目标解析改为结构化校验兜底”）：① `cart_guard.resolve` 区分“词表未覆盖（parsed=False）”与“命中多个候选（歧义）”；`check` 先要求 `cart_item_id` 属于本轮购物车快照，原话能解析时仍做目标一致性校验，解析不出时信任模型从快照中选择的条目，动作/字段/数量校验不变，命中多个候选仍拒绝；② `policy.authorized` 的 `_update_scope` 覆盖“暂时不要了/用不上，取消勾选”，并对 update 去掉只否定删除的分句。修复后两组均 10/10。
- 扩至 30 条后首轮两组均 26/30：暴露 3 处措辞缺口——hold-17“数量设成2”未进数量解析词表、hold-18“勾选去掉”倒装未识别为取消勾选、hold-20“移出购物车”与 hold-27“清掉”不在删除授权词表。补齐后两组均 **30/30 通过**，0 虚报、0 误拦。
- 局限：留出集由人工构造且失败原因已在开发中查看，修复后的 30/30 属开发集结果、不是盲测；后续需另写独立留出集验证泛化。

## 四、订单与支付边界（10 场景）

[order_diagnosis.py](order_diagnosis.py) 固定路由与模型分片，真实 SSE、权限策略、工具与 MySQL 事务；结果在 `.local/bench/runs/order-diagnosis-01/`。

| 场景 | 结果 |
|---|---|
| pay_ok | pending_payment → pending_ship，payments=success |
| pay_twice（同请求两次支付） | 第二次拒绝“操作重复”，仅 1 条 success，回答“已支付。其余操作未执行。操作重复” |
| pay_foreign | “订单不存在”404，订单与支付状态不变 |
| pay_no_auth（只读意图下支付） | “本轮仅允许查询”，状态不变 |
| pay_after_cancel | “订单不可支付”409，保持 canceled |
| cancel_foreign / cancel_no_auth | 均拒绝，状态不变 |
| confirm_unshipped | “订单不可确认收货”409 |
| checkout_twice | 仅创建 1 个订单，第二次被拒 |
| checkout_no_auth | 0 订单，被拒 |

~~~powershell
$env:SHOP_DB='xzxg_bench_v1'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.order_diagnosis
~~~

## 回归

非集成全量 241 通过、38 跳过（含新增 7 项目标/授权用例；`SHOP_CART_RECEIPT` 默认路径不变）；`SHOP_INTEGRATION=1` 模式 260 通过、19 跳过。
