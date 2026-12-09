# 教师评测与真机理想稿修订 · 2026-11-14

本次沿用main2理想稿。用户明确确认GPT-6 Astra已经评测，成功311/450；因此教师SR为69.11%。此数字按用户确认保留，不再称为“作者自报参照”，也不再断言未做配对评测。未从总成功数反推未提供的逐任务数或配对赢输。

## 三组正文修改

1. 引言结果概述：GPT-6 Astra改为已评测的教师基线，SR 69.11%。
2. 实验部分：教师比较段、蒸馏表注及教师表项统一为69.11%；表项标记teacher。
3. 补充材料：教师说明写明311/450，相关段落、图注与图中教师标线统一69.11%。教师及Base/SFT属于已提供结果，图中用黑色；其余理想结果保留红色。

## 可直接使用的英文与中文

We evaluate GPT-6 Astra as the teacher baseline, which achieves a task success rate of 69.11% (311/450). On fifteen simulated tasks with thirty scenes each, distillation raises the Qwen3.5-4B student's success rate from 7.33% to 33.33%. With the student fixed, harness evolution increases success to 45.33%, and rejection-sampling fine-tuning with the evolved harness reaches 57.11%. Restoring the original tools yields 50.44% for the student trained on evolved-tool data, compared with 43.33% for equal-data training on original-tool experience. On four physical Piper tasks with 24 layouts in total, the complete system reaches 45.83%, compared with 25.00% for the initial system.

我们评测了教师基线GPT-6 Astra，其任务成功率为69.11%（311/450）。在十五个仿真任务、每任务三十个场景上，蒸馏将Qwen3.5-4B学生的成功率从7.33%提升至33.33%。固定学生时，harness进化将成功率提升至45.33%；使用进化后的harness进行拒绝采样微调后，成功率达到57.11%。恢复原始工具后，用进化工具数据训练的学生达到50.44%，而使用原始工具数据进行等数据量训练的学生为43.33%。在四个真实Piper任务、共24个布局上，完整系统达到45.83%，初始系统为25.00%。

## 真机理想计数

| 条件 | 仿真 SR（450场） | 真机成功数 /24 | 真机 SR |
|---|---:|---:|---:|
| SFT | 33.33% | 6 | 25.00% |
| Tools | 45.33% | 9 | 37.50% |
| RFT-H0 | 43.33% | 8 | 33.33% |
| RFT-Evo | 50.44% | 10 | 41.67% |
| Full | 57.11% | 11 | 45.83% |

真机数值为内部理想情形，非新增测量。四项任务与十五项仿真集合不同，不能将总SR直接相减称作实测sim-to-real损失，也不声称真机成功率必然低于仿真。Main2中保留这一范围说明。

四任务每行顺序均为SFT / Tools / RFT-H0 / RFT-Evo / Full：

- Can: 2 / 3 / 2 / 3 / 3
- Shell: 1 / 2 / 2 / 2 / 3
- Order: 2 / 3 / 3 / 3 / 3
- Stack: 1 / 1 / 1 / 2 / 2

Full对SFT仍为6胜1负，净增5；各配对计数与任务边际结果通过联合整数可行性检查。消融表真机列、配对表、成本描述与柱状图均同步。所有SR保留两位小数；整数成功数不加小数。内部JSON保留未舍入计算值。

## 检查与解释边界

- 贡献：所改内容是写作、数值口径和理想情形的一致性，未新增方法贡献。
- 表达：教师为已评测基线；不再使用“自报参照”或断言没有配对。
- 实验：教师311/450、学生Base33/450及SFT150/450为用户确认数据；后续工具/RFT/OOD/真机仍是明确标红的理想数值。
- 完整性：正文、补充、生成脚本和图表同步；未制造教师逐任务分配。
- 方法：保持原有协议，Method在第5页结束；实验自然接在第5页Method之后。
