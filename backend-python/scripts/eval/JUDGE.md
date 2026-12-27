# LLM-as-Judge 与人工校准（阶段 3）

依据：阿里《AI Agent 应用精细化评测》Judge Prompt 四条原则（单一职责、先推理后判断、正反例引导、结构化输出）+ “信息不足返回 Unknown”与“与人类判断校准”的要求（Anthropic《Demystifying evals for AI agents》）。

## 实现

- [judge.py](judge.py)：两个单一职责评委，均要求先写 reasoning 再给 `pass/fail/unknown`，严格 JSON 输出：
  - `clarification_quality`（模糊意图澄清质量）：输入用户原话 + 助手回答；追问澄清且未执行写操作 → pass；猜测执行/答非所问/硬推无关商品 → fail。
  - `multi_intent_coverage`（多意图覆盖）：一句话两个诉求是否都被处理或明确回应。
- [run_judge.ps1](run_judge.ps1)：设置模型环境变量后运行。
- 人工校准集：[human_labels.jsonl](../../../quality/agent_eval/calibration/human_labels.jsonl) 共 24 条（12 模糊 + 12 多意图），单人复核（作者），非双人盲标。
- 结果文件：`quality/agent_eval/runs/live-phase2-01/judge_results.jsonl`、`judge_report.json`。

~~~powershell
.\scripts\eval\run_judge.ps1 -RunDir "..\quality\agent_eval\runs\live-phase2-01"
~~~

## 结果（`live-phase2-01` 的回答，40 次 Judge 调用）

| 评委 | 用例 | pass / fail / unknown | 人工校准一致率 | 与规则代理一致率 |
|---|---:|---|---:|---:|
| clarification_quality | 20 | 14 / 6 / 0 | **12/12 = 100%** | 17/20 = 85%（amb-05、amb-18、amb-19 规则判过、评委判不过） |
| multi_intent_coverage | 20 | 12 / 7 / 1 | **10/11 = 90.9%**（1 条 unknown 不计） | 19/19 = 100%（unknown 1 条不计） |

成本：40 次调用 / 17,451 tokens / 0.01615 元。

## 发现

- 规则代理偏松：模糊意图里 amb-05/18/19 回答没有追问、而是直接推了热门商品，规则靠“疑问词/问号”误判为通过，评委正确判 fail；说明阶段 3 用评委升级规则代理是必要的。
- 1 条评委与人工不一致：mi-11（优惠券答了，订单部分说“不在服务范围、建议去订单页”）——评委认为“明确回应了”算 pass，人工按“未完成第二个诉求”判 fail。**rubric 边界需要再收紧**（“说明做不到”是否算覆盖需明确写进 prompt）。
- mi-18 回答为空（运行失败），评委给 unknown，符合“信息不足返回 Unknown”的设计。

## 局限

- 校准集 24 条、单人复核、非盲测；两个评委各只覆盖一个指标，尚未覆盖忠实性/幻觉、开放题任务完成度。
- 评委与被测系统使用同一底座模型（qwen3.8-flash），存在同源偏差风险；后续可用更强模型复核或双评委。
