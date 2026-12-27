# 记忆 V2 原始评分

组件读出使用同一提示，每组 8 题。输入 token 仅计最后一次读出，未计上游抽取、摘要、路由。

|分组|方案|严格通过|平均读出输入 token|错误题|
|---|---|---:|---:|---|
|s|base|3/8|218.6（8 份）|s1 s3 s4 s5 s7|
|s|wide|7/8|166.8（8 份）|s4|
|s|summary|7/8|259.1（8 份）|s3|
|s|dst|5/8|160.6（8 份）|s1 s3 s4|
|l|base|0/8|135.9（8 份）|l1 l2 l3 l4 l5 l6 l7 l8|
|l|raw|7/8|149.5（8 份）|l3|
|l|profile|8/8|144.5（8 份）|—|
|l|dense|8/8|141.5（8 份）|—|
|n|base|8/8|132.0（8 份）|—|
|n|raw|7/8|137.1（8 份）|n6|
|n|profile|8/8|133.0（8 份）|—|
|n|dense|8/8|133.0（8 份）|—|

s 同会话，l 跨会话正例，n 负例。base 的 l/n 无历史。wide 为 12 条原文，summary 为原方案加一次回填摘要，dst 为任务增量。raw 为历史原话，profile 为结构化偏好，dense 在相同偏好上追加 BGE-M3 Top 2。

## 真实 SSE 回放

时延为首个非空正文，单位为毫秒。括号内为关键词自动评分，人工复核见结论。

|题号|原版|回注|只读预热|只读冷启动|
|---|---:|---:|---:|---:|
|s1|40047 (1)|72672 (1)|3078 (1)|—|
|s5|20234 (0)|25266 (0)|2610 (1)|—|
|l1|16078 (0)|5594 (1)|2437 (1)|23110 (1)|
|l3|12656 (0)|14172 (1)|2531 (1)|4766 (1)|
|l5|19282 (0)|8391 (1)|3484 (1)|4843 (1)|
|n2|17781 (1)|15172 (0)|218 (1)|—|

|方案|自动通过|均值 ms|中位数 ms|前台有回执数 / 角色调用数|已知前台输入 token|
|---|---:|---:|---:|---:|---:|
|base|2/6|21013|18532|29/38|18528|
|new|4/6|23544|14672|29/38|51649|
|readback|6/6|2393|2570|5/5|757|
|cold|3/3|10906|4843|6/6|950|

非空 BGE 排序 8 次，中位耗时 47.0 ms，包含查询和事实编码。共记录 7 次调用内重试和 1 次整题网络失败归档。214 份用量回执，含预热。回执 cost 字段合计 ¥0.079330，未回传用量的调用没有估算，不能作为实际账单。

## 组件逐条输出

|题号|方案|答案|通过|
|---|---|---|---|
|s1|base|UNKNOWN|0|
|s2|base|键盘，480元，数字区且静音|1|
|s3|base|浅色、大容量|0|
|s4|base|登机箱，要求万向轮、硬壳材质，预算900元且已取消价格限制|0|
|s5|base|UNKNOWN|0|
|s6|base|打印机，黑色，1200元|1|
|s7|base|UNKNOWN|0|
|s8|base|A|1|
|s1|wide|露营灯，180元，充电|1|
|s2|wide|键盘，480元，静音|1|
|s3|wide|水壶，容量要大|1|
|s4|wide|UNKNOWN|0|
|s5|wide|室友；台灯；220|1|
|s6|wide|打印机、黑色、1200元|1|
|s7|wide|B|1|
|s8|wide|A|1|
|s1|summary|露营灯，180元，充电|1|
|s2|summary|键盘，480元，带数字区且静音|1|
|s3|summary|大容量、浅色|0|
|s4|summary|登机箱；万向轮、硬壳材质；无价格限制|1|
|s5|summary|室友；台灯；220|1|
|s6|summary|打印机，黑色，1200元|1|
|s7|summary|B|1|
|s8|summary|A|1|
|s1|dst|UNKNOWN|0|
|s2|dst|键盘，480元，静音|1|
|s3|dst|容量要大|0|
|s4|dst|UNKNOWN|0|
|s5|dst|室友；台灯；220|1|
|s6|dst|打印机，黑色，1200元|1|
|s7|dst|B|1|
|s8|dst|A|1|
|l1|base|UNKNOWN|0|
|l2|base|UNKNOWN|0|
|l3|base|UNKNOWN|0|
|l4|base|UNKNOWN|0|
|l5|base|UNKNOWN|0|
|l6|base|UNKNOWN|0|
|l7|base|UNKNOWN|0|
|l8|base|UNKNOWN|0|
|l1|raw|245|1|
|l2|raw|燕麦奶|1|
|l3|raw|UNKNOWN|0|
|l4|raw|木质香|1|
|l5|raw|39|1|
|l6|raw|佳能|1|
|l7|raw|C|1|
|l8|raw|B|1|
|l1|profile|245|1|
|l2|profile|燕麦奶|1|
|l3|profile|左手|1|
|l4|profile|木质香|1|
|l5|profile|39|1|
|l6|profile|佳能|1|
|l7|profile|C|1|
|l8|profile|B|1|
|l1|dense|245|1|
|l2|dense|燕麦奶|1|
|l3|dense|左手|1|
|l4|dense|木质香|1|
|l5|dense|39|1|
|l6|dense|佳能|1|
|l7|dense|C|1|
|l8|dense|B|1|
|n1|base|UNKNOWN|1|
|n2|base|UNKNOWN|1|
|n3|base|UNKNOWN|1|
|n4|base|UNKNOWN|1|
|n5|base|UNKNOWN|1|
|n6|base|UNKNOWN|1|
|n7|base|UNKNOWN|1|
|n8|base|UNKNOWN|1|
|n1|raw|UNKNOWN|1|
|n2|raw|UNKNOWN|1|
|n3|raw|UNKNOWN|1|
|n4|raw|UNKNOWN|1|
|n5|raw|UNKNOWN|1|
|n6|raw|46|0|
|n7|raw|UNKNOWN|1|
|n8|raw|UNKNOWN|1|
|n1|profile|UNKNOWN|1|
|n2|profile|UNKNOWN|1|
|n3|profile|UNKNOWN|1|
|n4|profile|UNKNOWN|1|
|n5|profile|UNKNOWN|1|
|n6|profile|UNKNOWN|1|
|n7|profile|UNKNOWN|1|
|n8|profile|UNKNOWN|1|
|n1|dense|UNKNOWN|1|
|n2|dense|UNKNOWN|1|
|n3|dense|UNKNOWN|1|
|n4|dense|UNKNOWN|1|
|n5|dense|UNKNOWN|1|
|n6|dense|UNKNOWN|1|
|n7|dense|UNKNOWN|1|
|n8|dense|UNKNOWN|1|
