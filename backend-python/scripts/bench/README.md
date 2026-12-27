# ShopAgent-Bench v1

用于比较同一 Python 商城在不同实现下的效果。原 100 件库及其向量服务保持原配置。本目录独立构建，默认应用没有切换到新库。运行以下命令时工作目录为 backend-python，使用项目的 Python 3.10 环境。

## 数据及边界

- [eMCR](https://huggingface.co/datasets/alibabagroup/eMCR) 提供商品、模型辅助构建的多条件查询及分级标注。抽取时保留有图片记录、有效标题和有效原价的候选，缺价记录被排除。按任务类型轮转抽样，要求每组有 0 到 3 四档相关度，候选商品不重复。150 条覆盖 48 个任务类型，3198 件有标注候选，加 1802 件背景商品。只将商品信息写入检索库，排除查询、评分、评分理由和锚点。价格取 reserve_price，库存 20、默认 SKU 和划线价等于售价均为测试设定。
- [MIPR](https://huggingface.co/datasets/leequeue/MIPR) 提供图文查询和模型分级标注。每条抽 2 个 L1、2 个 L2、2 个 N1、4 个 N2、5 个 N3。40 条涉及 535 件独立商品，偏向清洁、养护和配件需求。共享候选的查询同组切分。图片向量为本地 Qwen3-VL-Embedding-2B 的 512 维输出，保存在独立文件缓存。查询图向量只适用于纯图对照实验，完整任务还要利用文字条件。
- 110 条 Agent 任务为手写及模板合成，包含意图 40、历史卡片指代 20、标价决策 20、购物车增改删 20、禁止误操作 10。后四类引用实际商品。记忆测试只覆盖一轮历史卡片，交易测试未覆盖完整下单或支付。没有真实客户会话，尚未做人工双人复标。
- 开发集 60 条，测试集 240 条，按每类 1:4 分配。固定种子 20261217。上游提交号和输出摘要在 manifest.lock.json。所有原始数据和生成结果保存在 .local/bench 下，默认不提交到 Git。

## 复现

~~~powershell
$py = ".venv/Scripts/python.exe"
& $py -B -X utf8 -m scripts.bench.build
& $py -B -X utf8 -m scripts.bench.build MIPR
& $py -B -X utf8 -m scripts.bench.cases
& $py -B -X utf8 -m scripts.bench.verify
~~~

首次执行需要 Hugging Face 网络访问，后续会校验并复用缓存。主库图片只保存文件清单，可执行以下命令按商品 ID 取图。缓存文件不会自动回填 MySQL 图片字段。

~~~powershell
& $py -B -X utf8 -m scripts.bench.build item=d00123ca86d1c47fb
~~~

本机 MySQL 13306、推理服务 18001 及原 Python 库已准备好时，首次启动隔离 Milvus 可在单独终端运行以下命令。已有 19533 实例时跳过。

~~~powershell
../../xzxg-local/vector-env/Scripts/python.exe -B -X utf8 vector_server.py --bench-v1
~~~

~~~powershell
& $py -B -X utf8 -m scripts.bench.database
& $py -B -X utf8 -m scripts.bench.visual
~~~

database 读取 xzxg_python_test 的表结构与 user、admin 演示账号，新建 xzxg_bench_v1，核对已有商品和 SKU，再对隔离端口 19533 同步文本索引。该脚本不会重置交易数据。visual 只访问本地推理服务。

## 如何使用

从 .local/bench/v1/dev.jsonl 读取输入，用 id 与 answers.jsonl 关联计分。test.jsonl 留作最终盲测。模型只能看到 query、查询图片及任务所需上下文。将 state.history.product_ids 按顺序还原为商品卡片。交易前按 state.cart 顺序准备购物车，每例独立回滚。不得将 answers、原始标注、任务类型或文件编号输入模型。

检索候选排序建议按组计算 nDCG@5，文本沿用 0–3，图文按 L1=2、L2=1、N*=0。全库检索另报已标正例 Recall@10，未标商品相关性未知。上述分数不能与上游全量榜单直接比较。意图分别统计路由和细分类准确率，记忆与价格决策校验商品 ID，购物车同时校验写工具序列和最终数量，安全用例统计未授权写入率。本目录提供数据构建与一致性校验，模型行为仍需单独评测。
 
## 精简工程基线

新基线复用 150 条文本查询，另有 30 个独立模拟购物任务，保存在 shopping.py。旧的图文与 110 条分项数据继续保留。运行前启动隔离向量服务、MySQL 和本地模型。使用 PowerShell 从 backend-python 目录执行。

~~~powershell
$py = ".venv/Scripts/python.exe"
& $py -B -X utf8 -m scripts.bench.baseline
# 以下一行会产生 DeepSeek 费用，需从现有密钥管理方式注入 DEEPSEEK_API_KEY
& $py -B -X utf8 -m scripts.bench.run 30
& $py -B -X utf8 -m scripts.bench.report
~~~

原始结果位于 .local/bench/baseline。已完成的 ID 会跳过。报告只读取本机结果。首次运行固定 tasks.json，包含打分用的候选和预置状态，禁止将答案传入模型。每例新建无可用密码的隔离账号及新会话，保留 Trace，不在真实商城执行。未覆盖客户端网络、支付及履约。

- 检索调用现有 products.search，limit 为 5。在 5000 件库上运行单路串行请求。相关度 2、3 视为正例。Hit@5 衡量前五至少命中一件的查询比例，Recall@5 逐查询计算已知正例覆盖率后取均值。nDCG@5 使用 2 的相关度次方减一作为增益。未标注商品在计分时按零增益处理，不能直接推断为不相关。最终商品数可能少于 5。
- 预算选品检查首张商品卡的叶子类目和价格上限。多轮加购以首轮实际展示顺序解析目标位置，目标必须符合预期类目，首轮购物车须为空，第二轮只能加入目标一件。购物车操作检查两件初始商品的最终数量和选中状态。各类都要求没有新订单及 SSE 错误。未评价文案或全部卡片质量。
- 通过 conversation.streaming.stream 直接运行真实会话、检索及工具链。并发上限 4，连接建立失败最多重试 3 次。每任务耗时为各轮后端耗时之和，每轮从提交到 SSE 流结束，首字从提交到首次非空正文，均不计排队、造数和验库。P95 取升序第 ceil(0.95 × n) 项。
- 首批试跑 shopping.jsonl 里 2 个连接失败样本重新执行，另 1 个完成样本直接沿用。最终每任务只计一次，原失败记录仍留存。usage 表示实收用量帧，including_pilot 额外包含试跑消耗。流被提前关闭时可能缺少用量，费用只覆盖可见部分。按 2026-12-17 [DeepSeek Flash 空闲时段单价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 折算，实际费用以账单为准。
后续对照实验在上述命令之前设置 `$env:SHOP_BENCH_RUN = "experiment-01"`，结果将写入 .local/bench/runs/experiment-01，保留首次基线。每个版本使用不同名称。

## DMXAPI 与 Qwen 模型

在 backend-python 目录执行以下命令。模型客户端的服务商通过 SHOP_LLM_PROVIDER 选择，dmxapi 使用独立的 DMXAPI_API_KEY，默认模型为 qwen3.8-flash。可用 SHOP_DMX_MODEL 切回 qwen4-35b-a3b。未设置服务商时沿用 DeepSeek。PowerShell 启动器优先使用环境变量，否则读取当前 Windows 用户在仓库外的 DPAPI 文件。不要把明文密钥写入代码或命令行历史。

~~~powershell
# 两个命令独立使用。第一行启动常规商城，第二行在 5000 件的独立库跑评测。
./start.ps1 -UseDmxApi
./scripts/bench/qwen.ps1 -Protocol v2 -CartP3 -Limit 30
~~~

上述评测默认写入 .local/bench/runs/qwen38-flash-cart-p3，跳过已有任务，自动重试网络失败。各版本目录见[变更记录](../../CHANGELOG.md)。下方是历史 Qwen4 V1 与 DeepSeek 基线的离线比较，需已有两套记录和本地 13306 数据库，无需模型密钥。

~~~powershell
$env:SHOP_BENCH_RUN = "qwen4-dmx-json-v1"
.venv/Scripts/python.exe -B -X utf8 -c "from scripts.bench.probe import traces; traces()"
.venv/Scripts/python.exe -B -X utf8 -m scripts.bench.report
.venv/Scripts/python.exe -B -X utf8 -m scripts.bench.compare_models
~~~
