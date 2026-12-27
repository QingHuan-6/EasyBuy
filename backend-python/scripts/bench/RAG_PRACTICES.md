# ShopAgent 商品检索优化调研

本文记录公开实践与待验证假设。项目实测数据见[检索诊断](RAG_DIAGNOSIS.md)。下列方案尚未实施，外部指标不能写成项目收益。

## 公开实践

|团队与原文|原文证据|对本项目的启发|
|---|---|---|
|[淘宝商品搜索 MGDSPR](https://arxiv.org/abs/2106.09297)|将学习式向量召回部署为多路商品召回中的一路，开展离线评估与线上 A/B 测试。|先比较各路独有命中与固定预算下的排序效果，暂不训练召回模型。|
|[微软混合检索实验，表 2](https://techcommunity.microsoft.com/blog/azure-ai-services-blog/azure-ai-search-outperforming-vector-search-with-hybrid-retrieval-and-reranking/3929167) 与 [RRF 说明](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)|短查询中关键词优于向量，概念查询中方向相反。RRF 根据各路名次融合，再做语义重排。|现有 [SQL](../../app/store/catalog.py) 的展示顺序不能当成关键词相关性名次。先在本地计算 BM25 排名，再融合。|
|[AWS 元数据过滤](https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-knowledge-bases-now-supports-metadata-filtering-to-improve-retrieval-accuracy/) 与 [微软向量过滤](https://learn.microsoft.com/en-us/azure/search/vector-search-filters)|结构化字段可以限定检索范围，过滤发生在候选截断前后会影响召回与耗时。|明确预算上限与推测类目分开处理。前者需要可靠字段，后者先试作排序信号。|
|[Amazon COSMO](https://www.amazon.science/publications/cosmo-a-large-scale-e-commerce-common-sense-knowledge-generation-and-serving-system-at-amazon)|将电商常识用于搜索导航，连接购物需求和商品。|仅在确认场景型查询召回不足后，试验有依据的用途字段，避免凭空补充商品功效。|
|[Anthropic Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval)|为切分后的文档片段补上下文，再做稀疏与稠密检索及重排。|先核查商品索引实际包含的品牌、类目、规格字段。文档片段实验与商品检索的指标不可直接换算。|

## 本地实验顺序

固定 5000 件商品，30 条开发集选方案，120 条回归集单列结果。回归集已参与诊断。优先复用缓存，不调用付费大模型。

1. 保持候选来源、精排池上限 80、BGE 和分差阈值不变。分别取消弱品牌、弱类目以及两者的强制过滤，检查 043、069、078、095 和新增退步。再单测将弱匹配用于加分，否定范围内的词不加分。
2. 单测明确价格上限。尽可能在截断前过滤，缺少索引字段时按最新价格批量校验并补足候选。分别报告越界查询数、空结果率和预算内命中，保留原始相关性标签。“左右”不自动视为硬上限。
3. 固定相同过滤策略与精排预算，对比向量单路、原双路、BM25 单路、BM25 与向量 RRF 融合。分别记录入池正例覆盖、Hit@5、nDCG@5、低相关数。分差阈值单独调整，避免把增加返回数量当成排序改进。
4. 性能实验独立进行。[商品检索](../../app/rag/products.py) 仅批量读取缺失商品 ID，保持原顺序与可售条件。逐条校验 150 条返回 ID 及顺序一致，再用相同预热与并发条件测检索 P50、P95 和回表耗时。检索耗时与用户端首个有效结果耗时分开报告。
