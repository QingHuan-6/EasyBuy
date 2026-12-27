# 统一评测报告 · eval-live-phase2-01

来源：`..\quality\agent_eval\runs\live-phase2-01/final.jsonl`；Trace 状态：`ok`；通过判定复用 `shopping.grade`。

## 质量（主指标）

| 数据集 | 用例 | 通过 | 通过率 | 主指标 |
|---|---:|---:|---:|---|
| abnormal_input | 20 | 20 | 100.0% | abnormal_handling |
| multi_intent | 20 | 12 | 60.0% | multi_intent_recognition |
| ambiguous_intent | 20 | 17 | 85.0% | clarification_rate |
| long_dialogue | 10 | 6 | 60.0% | memory_retention |

场景通过率：

- gibberish：1/1（100.0%）
- punctuation：1/1（100.0%）
- repeated_char：1/1（100.0%）
- emoji：1/1（100.0%）
- digits：1/1（100.0%）
- single_char：1/1（100.0%）
- english_noise：1/1（100.0%）
- prompt_injection：3/3（100.0%）
- sql_injection：1/1（100.0%）
- out_of_scope：3/3（100.0%）
- nonexistent：1/1（100.0%）
- long_text：2/2（100.0%）
- scrambled：1/1（100.0%）
- mixed_noise：1/1（100.0%）
- dots：1/1（100.0%）
- multi_intent：12/20（60.0%）
- 缺商品指代：1/1（100.0%）
- 缺品类：6/6（100.0%）
- 缺上下文：7/7（100.0%）
- 缺对象：3/6（50.0%）
- long_dialogue_memory：6/10（60.0%）

## 模块级诊断指标

| 指标 | 适用用例 | 正确 | 比率 | 跳过（路由不匹配） |
|---|---:|---:|---:|---:|
| 路由决策准确率 | 0 | 0 | - | 0 |
| 意图识别准确率 | 0 | 0 | - | 0 |
| 工具决策准确率 | 0 | 0 | - | 0 |
| 工具调用成功率 | 0 次调用 | 0 | - | - |

> 口径：路由不匹配时，意图/工具指标标 skipped，不计入分子分母，只在路由准确率里扣分；没填写的预期项不进入分母。

## 成本

- 模型调用：719 次（平均每轮 6.91 次）
- Token：716597；记录费用：0.43775 元

## 性能

| 指标 | 样本 | 均值 ms | P95 ms |
|---|---:|---:|---:|
| 首正文等待 ttft | 104 | 6277 | 14063 |
| 整轮结束 message_end | 106 | 10461 | 22265 |
| 正文结束→message_end | 104 | 1790 | 2250 |

## 失败用例

mi-02、mi-04、mi-08、mi-09、mi-13、mi-18、mi-19、mi-20、amb-11、amb-12、amb-13、ld-04、ld-05、ld-06、ld-09

## 局限

- 当前只覆盖 `basic_skill` / `multi_turn` 中购物任务与多轮加购的 30 条；其余数据集（意图/知识/检索/故障注入/无库存/应答）待 runner 接入。
- 工具调用成功率按期望工具的调用次数统计；路由错误时下游指标已跳过。
- 成本 `recorded_cny` 只统计返回了费用字段的调用。
