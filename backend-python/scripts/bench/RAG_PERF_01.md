# 商品检索性能对照 01 · 按缺失 ID 批量读取

对应 [商品检索诊断](RAG_DIAGNOSIS.md) 的“下一轮对照建议 1”。只改性能，不改排序与过滤逻辑。

## 改动

- [catalog.py](../../app/store/catalog.py) 新增 `products_by_ids(d, ids)`：`where p.product_id in (...)`，保留上架状态校验、商家状态、默认 SKU 连接、字段集合与 `order by p.sort_order,p.product_id`。
- [products.py](../../app/rag/products.py) 关键词召回后，只对“向量召回里、关键词结果没覆盖到”的 ID 调用 `products_by_ids`，再按向量顺序拼回，替代原先无条件的 `products(d)` 全量读取。

## 方法

固定 150 条 eMCR 查询（`xzxg_bench_v1` 5000 件商品，本地 BGE-M3 + BGE 精排，19533 隔离向量服务），串行每条测一次，正式计时前预热 2 条。采集脚本 [rag_perf.py](rag_perf.py) 记录总耗时、各阶段耗时与完整返回字段；`compare` 对前后两份逐条比对。

~~~powershell
$env:SHOP_BENCH_RUN='rag-perf-01'
.venv/Scripts/python.exe -X utf8 -m scripts.bench.rag_perf run before
# 修改代码后
.venv/Scripts/python.exe -X utf8 -m scripts.bench.rag_perf run after
.venv/Scripts/python.exe -X utf8 -m scripts.bench.rag_perf compare before after
~~~

原始数据在 `.local/bench/runs/rag-perf-01/`（不进 Git）。

## 结果（毫秒）

| 指标 | 改造前 before | 改造后 after | 复跑 after2 |
|---|---:|---:|---:|
| 总耗时均值 | 531.33 | 280.93 | 279.24 |
| 总耗时 P50 | 520.00 | 266.89 | 261.09 |
| 总耗时 P95 | 665.35 | 403.53 | 409.10 |
| catalog_load 阶段均值 | 246.56 | 2.60 | 2.60 |
| 每次读取商品数 | 5000 | 均值 30.5 / 最大 78 | 均值 30.5 / 最大 78 |

改造后均值下降 250.40 ms（-47.1%），P95 下降 261.82 ms（-39.4%）。分阶段均值（before → after）：embedding 31.46 → 32.52，milvus 19.10 → 20.12，keyword_sql 56.53 → 56.38，catalog_load 246.56 → 2.60，facets 2.07 → 2.07，reranker 146.72 → 144.66，relevant 0.21 → 0.20，other 28.69 → 22.37。

## 一致性

150/150 条查询的 `product_ids`、`candidate_product_ids`、`dropped_product_ids`、`relevance_status`、`relevance_reason`、`provider`、`fallback`、`rerank` 分数逐字段完全一致（diffs: 0）；after2 复跑同样 0 差异。

回归：非集成模式 234 通过、38 跳过；`SHOP_INTEGRATION=1` 模式 253 通过、19 跳过。

## 局限

- 单机单次串行采集，改造前后各一次并复跑一次改造后，未做多轮交替取均值；绝对值受机器负载影响，但差额主要来自全量读取（246.56 → 2.60 ms）。
- 只覆盖文本商品检索。[图片检索](../../app/imagevector/search.py)和[知识检索](../../app/rag/knowledge.py)仍有全量读取，不在本次范围。
- 计时为本机服务端串行耗时，不含云端模型和客户端绘制；各阶段 P95 不能相加。
- 无配置与数据结构变更，回退时还原 `catalog.py` 新增函数与 `products.py` 两行调用即可。
