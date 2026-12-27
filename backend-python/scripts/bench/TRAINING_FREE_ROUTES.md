# 免训练路由对照

本次只评估分类，商城运行路径不变。没有训练、校准、规则自动拟合、工具执行或云端请求。沿用已有 BGE-M3 向量与分组，128 条作语义示例，另有 42 条验证、49 条测试和 40 轮购物探针。测试与示例无同文或同组重叠。此前已分析过部分评测题，商城规则由人工配置，结果用于技术筛选，不能视作盲测。

## 两个项目分别验证

- [Aurelio IndexedRouter](https://github.com/aurelio-labs/semantic-router/blob/ec0bc63c5e295babf3bed6b627098b25fb6ef0d5/semantic_router/routers/indexed.py) 使用全局最相似的 5 条示例。按意图分组，分别计算均值、最大值或和，取最高分。未拟合校准器，分数不是概率。依赖安装审批因额度未完成，使用已有 Python 环境加载官方本地索引和路由模块，跳过其他云服务 SDK 的批量导入，以标准日志和缓存向量替代外部依赖。三种实现各对照 131 条，Top-1 全部与官方一致。
- vLLM Semantic Router 参考 [关键词匹配](https://github.com/vllm-project/semantic-router/blob/ebebc40baf71a94084b19f2fd598ec3378b56c0f/src/semantic-router/pkg/classification/keyword_classifier_match.go) 与 [优先级决策](https://github.com/vllm-project/semantic-router/blob/ebebc40baf71a94084b19f2fd598ec3378b56c0f/src/semantic-router/pkg/decision/engine.go)，Python 实现 OR 正向信号与 NOR 排除信号的合取，按优先级选择，未命中则拒判。词表和优先级取自商城业务定义并人工编排，未部署完整 Go 网关。
- [旧版 Embedding 信号](https://github.com/vllm-project/semantic-router/blob/ebebc40baf71a94084b19f2fd598ec3378b56c0f/website/versioned_docs/version-v0.1/tutorials/intelligent-route/embedding-routing.md) 单列。按 any 方式，任一同类示例余弦相似度达到门槛即触发，冲突时取商城配置的优先级。主分支[迁移代码](https://github.com/vllm-project/semantic-router/blob/ebebc40baf71a94084b19f2fd598ec3378b56c0f/src/semantic-router/pkg/config/config_forms_application.go)已说明旧信号被移除。未同关键词或 Aurelio 拼接。

## 17 类意图

|方法|验证正确 / 接受（共 42）|测试正确 / 接受（共 49）|测试误判|测试拒判|
|---|---:|---:|---:|---:|
|Aurelio mean 默认|19/42|20/49|29|0|
|Aurelio max|21/42|25/49|24|0|
|Aurelio sum|22/42|28/49|21|0|
|vLLM 关键词与优先级|23/27|33/36|3|13|
|旧版 any，0.70|10/21|13/25|12|24|

0.70、0.75、0.80、0.85 均保留逐条结果，不以测试集选阈值。关键词规则测试覆盖 73.47%，已接受请求准确率 91.67%，全体直接答对 67.35%。拒判没有调用 LLM 补分。品牌推荐两次被识别为普通品类，另有一条不支持请求误入账户服务。验证集中另有收货地址被判订单。Aurelio 默认把“推荐一款手机”判作商品对比；语义相关不足以确定动作。

## 40 轮购物请求

只核对是否进入正确业务域。20 轮导购接受任一导购子类，另外 20 轮需命中 cart_service。按单条用户原文路由，未注入历史。不能与端到端成功率比较。

|方法|正确导购|正确购物车|总误判|拒判|
|---|---:|---:|---:|---:|
|Aurelio mean|16/20|17/20|7|0|
|Aurelio max|17/20|19/20|4|0|
|Aurelio sum|18/20|20/20|2|0|
|vLLM 关键词与优先级|16/20|20/20|0|4|
|旧版 any，0.70|1/20|12/20|3|24|

优先考虑把关键词规则用于业务域分流。分类不能授予交易权限。当前没有端到端时延数据，不调整默认路由。

## 复现

在 backend-python 目录，使用已有 .local/bench/local-router-v1/features.jsonl 和 NumPy 环境执行以下命令。若 .local/upstream/aurelio 存在，将同时核对上游实现，需 Pydantic 2。缺少缓存时可先在项目虚拟环境中运行 scripts.bench.router_data，需已有本机 BGE-M3 服务与评测数据。

~~~powershell
D:/miniconda/envs/new/python.exe -B -X utf8 -m scripts.bench.router_comparison
~~~

汇总与逐条输出位于 .local/bench/router-comparison/summary.json 和 predictions.json。
