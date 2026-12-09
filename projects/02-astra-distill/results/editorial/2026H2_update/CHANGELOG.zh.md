# Term：摘要、引言、消融和2026下半年引用更新

更新对象：main2.tex 与 supplement2.tex，2026-11-14。
论文名保持 Learning to Act, Evolving to Execute: Tool Evolution for Robotic Manipulation；方法名为 Term。

## 内容改写

- 摘要沿用用户给出的痛点—框架—交替冻结—执行验证—结果顺序。
- 引言保持六个正文段：重要性；近期进展与归属问题；框架及功能；方法流程；评测与结果；三项贡献。
- Related Work 保持三节，依次为动作接口、训练轨迹选择、执行代码适应。
- Method 明确六个消融的同名设计，并在附录 A 增加具体干预与保留条件。
- “执行验证”不表述为程序对所有状态的形式化认证。
- 中间事件的消融只减少生成器输入，完整评价日志仍保留。
- 无时序筛选只去掉事件先后/时机检查，稳定性窗口仍保留；终态筛选去掉所有中间与区间检查。最终评价统一用完整判据。
- 单轮/三轮对照仍是固定160条记录的训练安排：三阶段依次呈现任务均衡子集，单轮全池混洗，token预算一致。当前学生重采样被明确写成可选扩展，不能据固定池对照宣称已经验证。

## 最新数字口径

未改动已有结果文件和图表数据。摘要的红色 verified SR 使用 6.44%→20.22%→30.89%，Full Term 约55%仍为目标。恢复H0后的等量数据比较29.78%与23.33%，真机37.50%与12.50%，均保留为红色理想情景。实际蒸馏表的 native SR 是7.33%与30.44%，不与完整验证口径混写。Astra后期约63%仍是作者提供的不同采集条件参考。

## 新增2026下半年论文

以下均按arXiv预印本引用，没有宣称顶会已录用。元数据与引用所支持的具体论点见同目录 verified_sources.json。

| BibTeX key | 论文 | 首发 | 在文中位置 |
|---|---|---|---|
| roboace2026 | RoboACE: Adversarial Co-Evolution for Robot Self-Improvement | 2026-11-09 | 引言第2段、Related Work第3节 |
| embodiedrsi2026 | EmbodiedRSI: Active Continual Robot Learning Through Hypothesis-Guided Co-Evolution | 2026-10-07；核对11-12 v2 | 引言第2段、Related Work第3节 |
| evoundo2026 | EvoUndo: Recoverability-Constrained Self-Evolution for LLM Agent Harnesses | 2026-08-28；核对09-16 v2 | Related Work第2节 |
| counterfactual2026 | Counterfactual Self-Evolving Agents for Evidence-Grounded Reasoning | 2026-09-26 | Related Work第2节 |

已有 harnesseval2026 条目这次加入正文引用，支持等预算和独立留出任务的比较要求。它首发于2026-07-14，核对的是10-05 v4。
既有下半年相关条目WHALE、HarnessEvolve、Harmony Harness、EvolveNet、SEAR、URAI、DiVeR保留。

## Guava与旧引用

Guava的题名、作者、arXiv 2606.18363已核对。首发是2026-06-16，v3为2026-09-29，不能把它计为下半年首发。理想正文只在Related Work第1节引用一次，简述机器人harness上的紧凑智能体蒸馏。附录中既有Guava-SFT案例名称是数据来源标识，没有重复增加文献引用。

理想稿去掉DreamCoder（2021）、LILO（2024）、Concrete Problems in AI Safety（2016）、Defining and Characterizing Reward Hacking（2022）的泛化背景讨论，替换为更直接的2026研究。共享main.bib保留旧条目以兼容未改写的归档main.tex；它们不会出现在main2的References中。Code as Policies、VoxPoser、ReST等直接方法来源保留。

## 消融映射

| 表中行 | Method位置 | 附录补充 |
|---|---|---|
| No reason (binary feedback) | Evolving the harness：localized failure reasons | 精确定义被删除的证据包 |
| No intermediate events | Problem formulation：call-granularity与Two views | 生成器删序列，评价器仍完整记录 |
| No temporal filter | Evolving the harness：training-data selection | 保留空间、稳定性、过程检查 |
| Terminal-only filter | 同上 | 只用终态目标，不放松终评 |
| No RFT | Learning from verified self-generated trajectories | 初始学生与冻结H*部署 |
| One RFT round | 同上 | 固定数据、相同token与replay、不同呈现顺序 |

比较最新论文时不再把“机器人里有代码进化/交替”本身写成独有贡献，区别具体落在执行事实、可归属学生标签、等量数据与撤回执行器的检验。
