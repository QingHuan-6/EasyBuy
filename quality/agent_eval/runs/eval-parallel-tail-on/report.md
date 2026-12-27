# 统一评测报告 · parallel-tail-on

来源运行：`.local/bench/runs/parallel-tail-on/final.jsonl`；通过判定复用 `shopping.grade`（与旧 `report.py` 口径一致）。

## 质量

| 数据集 | 用例 | 通过 | 通过率（主指标） | 主指标 |
|---|---:|---:|---:|---|
| basic_skill | 20 | 20 | 100.0% | task_completion |
| multi_turn | 10 | 10 | 100.0% | multi_turn_completion |

场景通过率：

- guide_search：10/10（100.0%）
- cart_edit：10/10（100.0%）
- multi_turn_add_cart：10/10（100.0%）

## 成本

- 模型调用：217 次（平均每轮 5.42 次）
- Token：140473；记录费用：0.09944 元

## 性能

| 指标 | 样本 | 均值 ms | P95 ms |
|---|---:|---:|---:|
| 首正文等待 ttft | 40 | 4135 | 7047 |
| 整轮结束 message_end | 40 | 7406 | 13000 |
| 正文结束→message_end | 40 | 1699 | 2187 |

## 模块级指标

待接入：路由/意图/工具等模块级指标待接入 Trace（需要 MySQL）

## 局限

- 本次只覆盖 `parallel-tail-on` 运行中的 30 条（20 基础技能 + 10 多轮）；其余用例（应答/图片/无库存/意图/知识/故障注入）待 runner 接入。
- 成本中的 `recorded_cny` 只统计返回了费用字段的调用。
