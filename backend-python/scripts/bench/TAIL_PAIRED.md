# 尾部并发配对实测 · 2026-12-27

验证 `SHOP_PARALLEL_TAIL=1`（追问与会话摘要并发）是否缩短“正文结束后到可以再次提问”的等待。原计划估算来自历史逐轮耗时相加，本轮按同一批任务配对实测。

## 方法

- 固定 30 个模拟购物任务、40 轮（[shopping.py](shopping.py)），隔离库 `xzxg_bench_v1` 5000 件商品，模型 qwen3.8-flash，cases 路由 + V2 + P3，本机 19533 向量服务与 18001 推理服务。
- 同机、同配置，只切换 `SHOP_PARALLEL_TAIL=0/1` 各跑一次 30 条任务；评测端直接监听 SSE，记录 `last_content_ms`（最后一次正文或商品/购物车卡片）与 `message_end_ms`，`after_content_ms = message_end_ms - last_content_ms`。
- 脚本：[tail_paired.ps1](tail_paired.ps1)（两臂启动器）、[tail_report.py](tail_report.py)（配对统计）。原始结果在 `.local/bench/runs/parallel-tail-off`、`parallel-tail-on` 与 `parallel-tail-paired.json`。

~~~powershell
.\scripts\bench\tail_paired.ps1 -Arm off
.\scripts\bench\tail_paired.ps1 -Arm on
.venv/Scripts/python.exe -X utf8 -m scripts.bench.tail_report
~~~

## 结果（40 轮配对，毫秒）

| 指标 | off（串行） | on（并发） | 配对节省均值 | 配对节省中位 | 更快/更慢 |
|---|---:|---:|---:|---:|---:|
| after_content_ms（全部 40 轮） | 2279.3 | 1699.3 | 580.0 | 468.5 | 29 / 11 |
| after_content_ms（有追问的 20 轮） | 3087.6 | 1878.9 | **1208.7** | 1164.0 | **20 / 0** |
| after_content_ms（无追问的 20 轮） | 1471.0 | 1519.8 | -48.7 | -47.0 | 9 / 11 |
| message_end_ms（全部 40 轮） | 7905.5 | 7406.4 | 499.2 | 187.5 | 22 / 18 |
| ttft（全部 40 轮） | 4020.1 | 4135.2 | -115.1 | 24.0 | 22 / 17 |

P95：after_content_ms 全部 3453 → 2187；有追问 3547 → 2187；message_end_ms 13610 → 13000；ttft 7282 → 7047。

通过率与开销：两组均 **30/30 通过、0 错误**。模型调用 215 → 217 次，token 128,356 → 140,473，记录费用 0.09932 → 0.09944 元（计费帧 175/177，合计约 0.20 元）。

## 结论与局限

- 并发只在“追问与会话摘要同时存在”的导购轮生效：20 个导购轮 20/20 变快，平均少等 1.21 秒，P95 降 1.36 秒；无追问轮次两组差异在噪声范围内（-49ms）。
- 历史估算 3.61 秒来自旧版逐轮耗时相加，本次实测为 1.21 秒，差异可能来自模型/路由/提示词版本变化和估算口径，不能直接对比。
- 单机单次配对（每臂各一次），未多轮重复；计时为评测端收到 SSE 的时间，不含手机网络与绘制。
