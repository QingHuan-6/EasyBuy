# 动态案例路由实验

参考[阿里技术对上海地铁智能体的复盘](https://news.qq.com/rain/a/20250805A020W500)。本项目独立实现，未引入外部运行框架。沿用原版两级路由作为基线。

更新见[全量验证与默认启动配置](CASE_FULL.md)。当前 start.ps1 -UseDmxApi 对有索引的 Qwen3.8-Flash 默认启用 cases。若需回退，显式设 SHOP_ROUTING=two。

## 请求流程

1. 将最近最多三轮用户发言按时间正序拼接，再附加最新问题。同时编码当前单句，两路结果交替去重取四条，降低刚切换话题时的历史干扰。87 条人工示例覆盖 17 个意图，每类至少五条。使用 BGE-M3 的 1024 维归一化向量在内存精确检索，与商品向量库分开。
2. 模型读取全量意图定义和四个案例，一次输出 intent、slots、keep。Pydantic 校验参数，keep 限定相关历史后再运行既有记忆流程。仍可能有记忆、ReAct 和摘要调用。只对两个固定问法做整句直答，跳过分类、记忆模型和尾部摘要。
3. 最近成功轮的 planner.cases/context 事件保存边界，下一轮只读取该轮及其保留的历史。没有对应事件就使用原窗口。原消息保留。上轮任务是否结束由模型结合用户发言判断，未建立独立任务状态机。Trace 缺失可能使旧上下文重新进入窗口。
4. 商品序号由历史商品列表解析。快捷加购数量需与原文一致，冲突时澄清。只读或否定槽位禁止写工具。其他槽位不授予新权限。图片、索引异常或结构不合规时走原流程。云端连接错误保留给调用方和评测重试机制。

## 启动和回退

在 backend-python 目录中，先按原流程启动本地推理服务，确认 18001 上的 BGE-M3 可用。当前机器已生成本地索引。换机器或更新案例后重新构建并重启 Python 服务。

~~~powershell
.venv/Scripts/python.exe -m scripts.build_case_index
$env:SHOP_ROUTING='cases'
./start.ps1 -UseDmxApi
~~~

也可在配置好本机模型依赖的 Python 环境中用 python -m scripts.build_case_index --offline 直接从本机模型目录构建。索引保存在 .local/case-router/bge-m3.json，未纳入 Git。将 SHOP_ROUTING 设成 two 后重启即可回退。

## 2026-12-18 验证

- 运行 python -m scripts.bench.case_recall 读取本机已有的 49 条测试分区缓存。与案例最新问句按标准化文本核对，无完全相同项。未排除语义近似。前 1、2、4 条案例中至少包含一次正确意图分别为 29、32、40 条。无法从该数据推断联合分类或交易成功率。
- 用本机 GPU 环境运行 python -m scripts.bench.case_smoke prepare 缓存四条自编对话的真实 BGE 向量。在已配置 DMXAPI、SHOP_ROUTING=cases、SHOP_LLM_PROVIDER=dmxapi 的项目环境运行 python -m scripts.bench.case_smoke run。读取本地向量，真实调用 qwen3.8-flash。日志在 .local/case-router/probe-results.jsonl，复跑续接失败项。未记录计费，未调用交易工具。
- 首条遇到 5 次连接失败，其中 3 次在受限环境，另 2 次在开放网络后，均保留。成功请求分别耗时 3.343、3.938、4.438、6.422 秒。四条均符合预设断言，分别覆盖预算补全、序号和数量、切换品类、否定删除。时长不含向量编码、失败尝试、退避或下游执行，不能代表用户等待。
- 复现时在原有隔离评测环境设置 SHOP_ROUTE_VARIANT=cases 和新的 SHOP_BENCH_RUN=route-pilot-cases-01，依次运行 python -m scripts.bench.route_pilot 与 python -m scripts.bench.route_report。脚本沿用 6 条任务 8 轮配对、交换顺序和失败重试。检查 attempts.jsonl 中所有失败成本，报告的配对时间仅取最终尝试。重点看首张商品卡、目标购物车状态、数据库结果和回退次数。已完成[首次配对评测](CASE_PILOT.md)，本次理想网络统计使用 scripts.bench.ideal_route_report。

