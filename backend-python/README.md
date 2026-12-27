# ShopAgent Python 后端

[简历与面试材料](resume/README.md) · [ShopAgent 项目 LaTeX](resume/ShopAgent-2026-12-18.tex)

从[二开变更记录](CHANGELOG.md)查看已做改动、代码位置、验证结果和局限。后续工作见[迭代计划](scripts/bench/ITERATIONS.md)。

与 ../backend 的 Go 服务并行运行。Python 直接连接 MySQL、本地推理服务、Milvus 和 S3 兼容存储。运行时不转发到 Go。复用 Android 和 Web 客户端的 /api/v1 接口。

## Qwen3.8-Flash 路由

本机推理服务与数据库就绪后，在 backend-python 目录运行 `./start.ps1 -UseDmxApi`。默认使用 V2 协议和购物车 P3 提示词。若已有 .local/case-router/bge-m3.json 则使用动态案例路由，索引缺失时使用两级路由。使用项目环境运行 python -m scripts.build_case_index 可从本机 BGE-M3 服务构建索引。设置 $env:SHOP_ROUTING='two' 后重启可单独回退路由。显式 SHOP_PROTOCOL 和 SHOP_CART_PROMPT 优先。详见[全量对照](scripts/bench/CASE_FULL.md)。

## 本机运行

在 backend-python 目录执行 PowerShell 命令。当前电脑已经有虚拟环境和独立演示库。重启电脑后，先运行已有的 xzxg-local 启动脚本。它也会启动 Go 和 Web。

~~~powershell
Push-Location
try { & ..\..\xzxg-local\start.ps1 } finally { Pop-Location }
.\start.ps1
Invoke-RestMethod http://127.0.0.1:8081/api/v1/health
~~~

打开 [接口文档](http://127.0.0.1:8081/docs)。默认只监听回环地址。Android 调试版可在登录页或高级设置中的「测试后端」保存 http://10.0.2.2:8081/api/v1 并重新登录。切回 Go 使用 http://10.0.2.2:8080/api/v1。两个库的登录令牌、购物车、订单和聊天记录独立。测试账号沿用 Go 演示账号。商家账号只管理自己的店铺，100 件数据集商品归另一家店。

默认启动会移除子进程中的 DeepSeek 密钥。此时使用本地意图规则、检索和交易工具。要体验完整的模型规划、多轮记忆、追问及摘要，先等进行中的请求结束，再切换模式。

~~~powershell
.\stop.ps1
.\start.ps1 -UseDeepSeek
~~~

该模式优先读取 DEEPSEEK_API_KEY，否则读取本机当前 Windows 用户加密保存的 deepseek.dpapi。密钥不会写入代码。对话可能触发多次付费调用，模型会收到查询和相关历史、工具结果。可通过 SHOP_MODEL 覆盖默认模型。停止脚本检查进程归属后终止对应服务，不停止其他组件。

### 首次在其他环境安装

本项目针对当前本地服务布局。Python 3.10 环境下执行以下命令。create_demo.py 只用于第一次创建 xzxg_python_test，已有同名库会报错退出。默认源库是 xzxg_eval100_v1，可通过 SHOP_SOURCE_DB 指定。复制表结构、商品、SKU、商家、知识、优惠数据和演示账号，跳过令牌、订单和会话。MySQL 的 CREATE TABLE LIKE 不复制外键。需要事先准备源库、本地模型和 ../../xzxg-local/vector-env 虚拟环境。启动脚本会通过 vectors.ps1 运行 vector_server.py，复用 ../deployments/local-ai 的实现，独立创建向量库。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe create_demo.py
~~~

MySQL 使用本机 13306 端口，配置项为 SHOP_PORT_DB、SHOP_USER_DB、SHOP_DB、SHOP_DB_PASSWORD。数据库密码和本地推理令牌默认分别读取 ../../xzxg-local 下的 db.key 和 local.key。SHOP_LOCAL_TOKEN 可以覆盖令牌。请勿将 SHOP_DB 指向需要保留的业务库，服务每分钟会检查超时订单。

| 组件 | 端口 | 用途 |
|---|---|---|
| 本地模型 | 18001 | BGE-M3、Qwen3-VL-Embedding-2B、BGE-Reranker-v2-m3 |
| 向量检索 | 19532 | Python 独立的 Milvus Lite，数据在 .vectors/shop.db，Go 仍使用 19531 |
| SenseVoiceSmall | 18004 | 接收 16 kHz PCM 音频 |
| S3 兼容存储 | 19000 | 上传文件与读取 |

## 从 Go 找到 Python 实现

Python 服务的入口为 [app/main.py](app/main.py)，启动命令使用 `app.main:app`。现有 PowerShell 启停命令和 Android、Web 的 /api/v1 地址不变。旧版 Python 的 shop 包已退出运行路径，引用内部模块的脚本需要迁移到 app。

| Go 目录 | Python 对应入口 | 主要职责 |
|---|---|---|
| src/domain | [domain](app/domain/) | 51 个 Pydantic 模型、2 个枚举，沿用 Go JSON 标签和嵌入结构 |
| src/httpapi | [routers](app/httpapi/routers/)、[schemas](app/httpapi/schemas/) | HTTP 路由、请求与响应契约。middleware.py 限制 JSON 请求大小，dependencies.py 处理身份与限流 |
| src/agent | [orchestrator.py](app/agent/orchestrator.py)、[runtime](app/agent/runtime/) | 导购编排与通用异步循环 |
| src/agent | [tools](app/agent/tools/)、[skills](app/agent/skills/)、[memory](app/agent/memory/)、[prompts](app/agent/prompts/) | 工具参数与执行、内置技能、历史指代、提示词加载 |
| src/store | [store](app/store/)、[commerce](app/commerce/)、[accounts](app/accounts/)、[backoffice](app/backoffice/) | MySQL 事务、商品读取、交易、账号与管理业务。部分 SQL 与业务事务仍放在一起 |
| src/rag、src/retrievalconfig | [rag](app/rag/)、[retrievalconfig](app/retrievalconfig/) | 商品和知识检索、重排、索引同步与检索参数 |
| src/imagevector、src/ingest | [imagevector](app/imagevector/)、[ingest](app/ingest/) | 图片检索、文档解析切分 |
| src/objectstore、src/configcenter | [objectstore](app/objectstore/)、[configcenter](app/configcenter/) | MinIO、配置持久化与 Nacos |
| src/risk | [risk](app/risk/) | 对话风控 |

此外，[conversation](app/conversation/) 管理会话、消息回放、SSE 和取消，[agent/trace.py](app/agent/trace.py) 持久化执行记录，[llm](app/llm/) 和 [speech](app/speech/) 分别对接语言模型和语音服务。

### 跟读一次“把第二款加入购物车”

1. [会话路由](app/httpapi/routers/conversation.py) 接收消息，进入 [流式处理](app/conversation/streaming.py)。已有 client_message_id 可直接回放执行记录。
2. [记忆解析](app/agent/memory/references.py) 从历史商品列表解析序号。[意图识别](app/agent/intent.py) 校验路由与意图，[导购编排](app/agent/orchestrator.py) 选择快捷操作或模型循环。
3. [注册表](app/agent/tools/registry.py) 绑定每个工具的参数模型和执行函数。快捷路径与模型调用使用同一份参数定义。[工具策略](app/agent/policy.py) 校验本轮授权、商品范围和重复操作。
4. [购物车工具](app/agent/tools/cart.py) 与 [页面加购接口](app/httpapi/routers/cart.py) 共用 [change_cart](app/commerce/cart.py)，由 [Cart](app/domain/cart.py) 约束返回字段。
5. 结果进入事件队列。[渲染器](app/agent/rendering.py) 解析模型输出的结构化标签，SSE 将文本和卡片送到客户端。

通用循环参考 [Pi 的 agent-loop.ts](https://github.com/earendil-works/pi/blob/main/packages/agent/src/agent-loop.ts)。[agent.py](app/agent/runtime/agent.py) 管理单次执行、工具调用与取消，[loop.py](app/agent/runtime/loop.py) 控制轮次，[state.py](app/agent/runtime/state.py) 维护消息队列，[events.py](app/agent/runtime/events.py) 发布事件。只读批次可并发，包含写操作的批次按顺序执行。

### 维护类型与接口

[Go 类型原文](../backend/src/domain/types.go) 是两端共有字段的依据。修改 Go 类型后，在 backend-python 目录用下列命令重新生成 Python 模型。脚本支持当前 types.go 的声明形式，新增类型需要补充 GROUPS。生成时覆盖 domain 里的类型文件，公共序列化规则保留在 [base.py](app/domain/base.py)。常规运行无需 Go 工具链。

~~~powershell
.\.venv\Scripts\python.exe scripts/generate_domain.py
.\.venv\Scripts\python.exe -m pytest -q tests/test_contracts.py tests/test_architecture.py
~~~

Python 内部字段使用 snake_case，wire() 按 Go 的 JSON 名称输出。例子包括商品的 productId、订单的 order_id。HTTP 请求、领域数据和模型工具参数分开定义，避免把访问权限或数据库字段暴露给模型。账号、商品、购物车、订单等主流程已接入领域模型。管理端部分动态请求与事件载荷仍用字典。Go 的 omitempty 映射为可选字段，wire() 省略 None，空列表、零值和空字符串的省略行为可能与 Go 不同。密码散列不进入序列化结果。

新增工具时，在对应业务模块定义 schema 和 handler，更新注册表、权限策略与意图配置。[契约测试](tests/test_contracts.py) 核对 Go 类型、字段别名、工具和技能清单。[架构测试](tests/test_architecture.py) 检查模块依赖、Runtime 独立性和路由中的 SQL。

## 对照 Go 检查 Trace

[会话层](app/conversation/streaming.py) 按请求绑定追踪回调，异步任务和检索线程继承对应的上下文。[事件结构](app/agent/trace_schema.py) 沿用 Go 的 2026-06-05.v1 版本。原始字段与 summary、input、output、debug 视图共同写入 agent_trace_events.metadata_json。视图没有数据时省略。历史记录保持原样。

在 8081 端口上，使用会话所属账号请求 GET /api/v1/agent/runs/{run_id}/trace，或使用管理员账号请求 GET /api/v1/admin/agent/runs/{run_id}/trace。run_id 来自 SSE 的 message_start。请求以用户身份认证后才能访问自己的记录。追踪数据包含模型提示词、对话和工具结果，已对常见凭据模式做遮盖，仍应按私有数据管理。

- planner.route 和 planner.guide_intent 或 planner.non_guide_intent 分别对应两级模型调用。planner/selected 表示最终采用的计划。离线模式没有模型调用事件。
- react.step.N 记录模型输入、哈希、原始输出与耗时。react.final_format 记录渲染后的文案。tools 记录工具入参、返回值、候选、剔除和相关性信息。重排开启时 tools.search_products.rerank 单独记录前 20 条分数与耗时。
- memory.retrieval、memory.summary、tools.search_products.filter、thinking.need_summary 和 followups 按实际调用记录。启用 DeepSeek 后，需求摘要会并行发起一次额外模型请求，可能计费。在启动前设置 PowerShell 环境变量 $env:SHOP_NEED_SUMMARY='0' 可关闭该请求。
- [对照测试](tests/test_trace.py) 在临时目录独立编译 Go 的 trace_schema.go，用相同输入逐字段比较 11 组事件。未安装 Go 时跳过这一项。[集成测试](tests/test_shop.py) 通过模拟供应商响应和真实本地检索检查数据库回读、取消、重复消息及追踪故障。测试不调用付费 API。

## 回归测试

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_runtime.py
$env:SHOP_INTEGRATION='1'
.\.venv\Scripts\python.exe -m pytest -q
~~~

集成测试固定连接 xzxg_python_test，每个用例共用一个事务，结束后回滚。文件测试删除本次创建的对象。真实本地检索需要上述服务在线。模型规划与语音响应使用模拟数据，测试不调用 DeepSeek。路由测试对照同一仓库下的 Go 源码。

从仓库根目录运行原始知识检索评测。使用独立报告目录并保留原测试数据。

~~~powershell
$env:API_BASE_URL='http://127.0.0.1:8081/api/v1'
$env:RAG_EVAL_DELAY_MS='0'
$env:EVAL_RUN_ID='python_rag_'+(Get-Date -Format yyyyMMdd_HHmmss)
node quality/evals/run_rag_recall_eval.mjs quality/data/eval/rag_recall_cases.jsonl
.\backend-python\.venv\Scripts\python.exe backend-python/compare_rag.py ../xzxg-local/eval100-hard-01/rag_recall_cases/rag_recall_eval.json "quality/reports/$env:EVAL_RUN_ID/rag_recall_eval.json"
~~~

本机报告 python_private_20261217_030013 和 Go 基线均命中 280/300，MRR 为 0.8769。按每条查询的有序引用列表比较，288 条完全相同，12 条有差异，其中 2 条最佳命中名次不同。compare_rag.py 会检查问题和标注是否一致，并输出差异用例 ID。

### 商品检索对照

在 backend-python 目录运行，需同时启动 Go 8080 和 Python 8081。脚本为每次请求关闭 LLM 过滤，保留服务端配置。报告保存在 ../quality/reports/python_compare_*。

~~~powershell
.\.venv\Scripts\python.exe compare_products.py --rule
.\.venv\Scripts\python.exe compare_products.py
~~~

下表为目录重构前的检索基线，本轮重构后未重新跑全量评测。2026-12-17 在固定 100 件商品库上回放同一批 300 条查询。下表两列指标是两端共同的结果。商品检索核对候选 ID 顺序、最终 ID 顺序与目标名次。知识检索核对引用顺序。

| 检索方式 | 命中 | MRR | 逐条一致 | 报告目录 |
|---|---:|---:|---:|---|
| 商品规则重排 | 297/300 | 0.9700 | 300/300 | python_compare_20261217_031029 |
| 商品 BGE 重排 | 293/300 | 0.9567 | 300/300 | python_compare_20261217_030910 |
| 知识召回 | 280/300 | 0.8769 | 288/300 | python_private_20261217_030013 |

知识召回中 rag_243 和 rag_269 的最佳命中名次有差异。汇总指标相同不代表所有返回字段相同。

## Android 独立调试版

在 backend-python 目录执行。默认使用 D:\androidsdk 和 D:\androidstudio\jbr，可传入 -Sdk 和 -Jdk。脚本在 .local/android 下构建副本，原客户端保留。

~~~powershell
.\build-android.ps1
$adb='D:\androidsdk\platform-tools\adb.exe'
& $adb -e install -r .local/ShopAgent-Python-debug.apk
& $adb -e shell am start -n com.xzxg.shop.python/com.xzxg.shop.app.MainActivity
~~~

独立包 com.xzxg.shop.python 默认连接 http://10.0.2.2:8081/api/v1。在 Pixel_10_Pro_XL 模拟器上已验证两个包共存、演示账号登录、发送导购问题、接收卡片和打开商品详情。离线模式直接返回检索候选，缺少模型判断时可能出现无关商品。例如询问“保温杯材质怎么选”时首条候选是咖啡。

## 数据与兼容范围

- shop/rag/indexing.py 在启动及商品、文档变更后后台比对摘要，增量写入和删除向量。首次建库完成前结果可能不全。本机建库成功写入 100 个商品、992 个知识片段、100 个图片向量，复查新增写入为 0。
- shop/config/configuration.py 默认持久化到 .local/settings.json。按需配置 SHOP_NACOS_URL、SHOP_NACOS_NAMESPACE 和 SHOP_NACOS_GROUP，默认组 XZXG_SHOP_PYTHON。shop/backoffice/dashboard.py 支持 7 个评测工具与 8 个数据集。提示词发布写入 Python 数据库。
- 87 个方法和路径组合已登记，抽查 33 个只读接口。配置共 115 项，向量地址独立，30 条初始提示词与 Go 一致。通配路径的子操作、错误码和可选字段尚未逐项验证。
- 当前单进程运行，取消与限流状态保存在内存中。取消对话无法撤回已经提交的交易。沿用 Go 当前行为，订单取消或超时关闭均不回补库存，反复下单会改变测试基线。
- 本机 53 项测试通过。另用 16 kHz 单声道合成语音通过 WebSocket 调用本地 SenseVoiceSmall，正确识别“请帮我推荐一款手机”。三张原商品图片回查均在首位命中。真实 DeepSeek、Nacos、讯飞和豆包语音合成、设备麦克风尚未联调。未重跑全部 477 条评测。
