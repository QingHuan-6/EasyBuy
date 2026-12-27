# LLM-as-Judge 与人工校准（阶段 3）

依据：阿里《AI Agent 应用精细化评测》Judge Prompt 四条原则（单一职责、先推理后判断、正反例引导、结构化输出）+ “信息不足返回 Unknown”与“与人类判断校准”的要求（Anthropic《Demystifying evals for AI agents》）。

## 实现

- [judge.py](judge.py)：四个单一职责评委，均要求先写 reasoning 再给 `pass/fail/unknown`，严格 JSON 输出：
  - `clarification_quality`（模糊意图澄清质量）：输入用户原话 + 助手回答；追问澄清且未执行写操作 → pass；猜测执行/答非所问/硬推无关商品 → fail。
  - `multi_intent_coverage`（多意图覆盖）：一句话两个诉求是否都被处理或明确回应。
  - `faithfulness`（忠实性/幻觉）：对比参考资料（FAQ100 的 reference_answer）与助手回答；合理归纳/解释性补充算忠实，捏造具体参数/数字/用户反馈或与资料矛盾 → fail。
  - `task_completion`（开放题任务完成度）：回答是否在语义上完成用户核心诉求，不要求字面一致。
- [run_judge.ps1](run_judge.ps1)：设置模型环境变量后运行。
- 人工校准集：[human_labels.jsonl](../../../quality/agent_eval/calibration/human_labels.jsonl) 共 44 条（模糊 12 + 多意图 12 + 知识忠实性 10 + 知识完成度 10），单人复核（作者），非双人盲标。
- 结果文件：各运行目录下的 `judge_results.jsonl`、`judge_report.json`。

~~~powershell
.\scripts\eval\run_judge.ps1 -RunDir "..\quality\agent_eval\runs\live-phase2-01"
.\scripts\eval\run_judge.ps1 -RunDir "..\quality\agent_eval\runs\live-knowledge-02"
~~~

## 结果（`live-phase2-01` 的回答，40 次 Judge 调用）

| 评委 | 用例 | pass / fail / unknown | 人工校准一致率 | 与规则代理一致率 |
|---|---:|---|---:|---:|
| clarification_quality | 20 | 14 / 6 / 0 | **12/12 = 100%** | 17/20 = 85%（amb-05、amb-18、amb-19 规则判过、评委判不过） |
| multi_intent_coverage | 20 | 12 / 7 / 1 | **10/11 = 90.9%**（1 条 unknown 不计） | 19/19 = 100%（unknown 1 条不计） |

成本：40 次调用 / 17,451 tokens / 0.01615 元。

## 知识问答评委（`live-knowledge-02`，FAQ100 抽样 30 条，演示库 xzxg_python_test + 19532 向量服务）

| 评委 | 用例 | pass / fail / unknown | 人工校准一致率 |
|---|---:|---|---:|
| faithfulness（忠实性/幻觉） | 30 | 5 / 24 / 1 | **8/9 = 88.9%**（10 条人工标注，1 条 unknown 不计；分歧 fq031：评委把“不建议长时间浸泡”当无依据补充，人工认为属合理提醒） |
| task_completion（开放题完成度） | 30 | 24 / 6 / 0 | **10/10 = 100%** |

成本：60 次调用 / 39,875 tokens / 0.03614 元。

- 忠实性 fail 偏多（24/30）不是 bug：模型回答里大量出现参考未给出的具体成分、价格、用户反馈、版本号（如“五胜肽”“6小时持妆”“178元”“第七代”），或参考里有答案却说“暂无资料”（fq004/016/049/079），按“捏造具体参数/矛盾即幻觉”判 fail；评委口径偏严，一般性解释性补充也常被判 fail，需在 prompt 里进一步区分“常识性解释”与“无依据的具体信息”。
- 环境注意：知识问答必须用 100 件演示库（992 条知识片段）+ 19532 向量服务；在 5000 件评测库上跑会因 0 条知识片段全部回答“未检索到”（`live-knowledge-01` 作废）。

## 发现

- 规则代理偏松：模糊意图里 amb-05/18/19 回答没有追问、而是直接推了热门商品，规则靠“疑问词/问号”误判为通过，评委正确判 fail；说明阶段 3 用评委升级规则代理是必要的。
- 1 条评委与人工不一致：mi-11（优惠券答了，订单部分说“不在服务范围、建议去订单页”）——评委认为“明确回应了”算 pass，人工按“未完成第二个诉求”判 fail。**rubric 边界需要再收紧**（“说明做不到”是否算覆盖需明确写进 prompt）。
- mi-18 回答为空（运行失败），评委给 unknown，符合“信息不足返回 Unknown”的设计。

## 局限

- 校准集 24 条、单人复核、非盲测；两个评委各只覆盖一个指标，尚未覆盖忠实性/幻觉、开放题任务完成度。
- 评委与被测系统使用同一底座模型（qwen3.8-flash），存在同源偏差风险；后续可用更强模型复核或双评委。
