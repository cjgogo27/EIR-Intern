# TERM — CVPR 2027 模拟审稿报告

> **论文**：*Learning to Act, Evolving to Execute: Tool Evolution for Robotic Manipulation*
> **材料**：`E:\EIR intern\review_paper`（main.tex + 7 个正文 section + 303 行附录 + 6 张主表 + 17 张附表；已用 pdflatex 完整编译：正文 8 页 + 参考文献 2 页，补充材料 17 页，0 overfull、0 undefined ref）
> **口径**：按 `2026-11-16CVPR审稿人Prompt_具身操作版.md` 的 Prompt 正文执行
> **流程**：3 个互不共享上下文的 Agent 独立通读全文并各自出具一份 CVPR 格式意见（R1 实验统计 / R2 方法归因 / R3 呈现一致性），主控另行独立复算数字、统计与图表，最后合成
> **声明**：这是投稿前自审的工作稿，不是编辑部决定；所有数字均指到表格/章节，未外部检索、未编造文献

---

## 0. 结论速览

**总体推荐 4/10（reject，偏 borderline）**。三位审稿人独立给出的分数高度一致：R1 = 4、R2 = 3、R3 = 4。

| 项 | R1 | R2 | R3 | 合成 |
|---|---|---|---|---|
| 技术质量 | 4 | 4 | 5 | **4** |
| 新颖性 | 5 | 3 | 5 | **4** |
| 实验充分性 | 4 | 4 | 5 | **4** |
| 写作清晰度 | 4 | 6 | 4 | **4** |
| 总体推荐 | 4 | 3 | 4 | **4** |
| 置信度 | 4 | 4 | 4 | **4** |

**一句话**：这是一篇"归因协议很强、方法证据不足"的论文——H₀ 复原 + 等数据 + 等预算的交叉设计值得社区借用，但按当前证据，headline 数字来自一个作者自己证明会误判的判据，核心归因对比没有统计，真机只有 24 次，且附录在用无作用域的否定句否认正文的实验。

**三方独立收敛出的 5 个最致命问题**：

1. **主指标自证不可靠**：摘要的 57.11% 用的是 native task checker，而附录 C20 记录该 checker 在苹果已掉到桌面以下（world-height 0.0646 m）时仍判 pass；同一套 450 场景上 full-verifier 只有 239/450 = **53.11%**，training-eligible 只有 217/450 = **48.22%**。
2. **"自动进化"不可核验**：全文没有一个字说明生成器是谁（模型 / prompt / 粒度 / 可写范围 / 非法改动如何拒），H⋆ 相对 H₀ 的 diff 从未给出；唯一可核验的生效改动是 C01 的"两次 5 步 settling"，附图里的编辑框写的是 `pre_grasp_settle = 5`。
3. **核心归因没有统计**：全文 0 处 p 值、0 处 CI、0 处 McNemar；最核心的 RFT-Evo vs RFT-H0 只给净 +32，不给不一致对。按作者自己的边际数做包络，p 可在 **4.7×10⁻¹⁰ 与 0.101** 之间任取。
4. **真机撑不起比较性主张**：24 layouts、每任务 6 次，Full vs SFT 为 6 wins / 1 loss，exact McNemar **p = 0.125**，45.83% 的 95% CI 是 **[27.9, 64.9]**（宽 37 pp）；每任务 3/6 的 CI 宽 62.5 pp。
5. **附录在否认正文**：`appendix.tex:253` 写 "No completed equal-budget collection study, equal-data evolved-tool RFT comparison, independent blinded verifier reference set, clean OOD exposure audit, fair external-system comparison, or physical Piper trial is supplied by these twenty groups."，而正文 Table 1/3/4、S1/S3/S12 恰恰报告了这些实验；且 7/15 个评测任务族就是蒸馏来源族，Fig.2 图注却写 "held-out tasks"。

**同时必须承认的优点**：所有表格算术**完全可复算**（主控逐格验证：7.33/33.33/45.33/43.33/50.44/57.11 与 33/150/204/195/227/257 全部自洽）；A(τ) 归因判据、五项一致记录 + byte-for-byte 比对、verifier 独立审核（800 predicate cases）与 writable-evaluator 攻击对照（报告-审核差 24.00 pp）都是本领域少见的干净工作。

---

## 1. 审稿设置

| 项 | 内容 |
|---|---|
| 材料完整性 | 正文 7 节 + 附录 A–L + 23 张表 + 5 张主图；无代码、无 H⋆ diff、无数据 manifest、无作者回复（初稿） |
| 审稿人分工 | R1：成功判据、分母、统计、真机实验卫生；R2：类型判定、新颖性、自动化四要素、归因链、消融；R3：held-out 定义、图表证据链、正文-附录一致性、术语、数据来源 |
| 独立性 | 3 个 Agent 并行启动，互不可见，均未看到主控的分析 |
| 主控复核 | 独立复算全部表格、精确 McNemar/Wilson CI、渲染并实看关键图、编译 LaTeX、grep 检查引用与关键词 |
| 已知限制 | ① 审稿人只能读 `.tex` 与图注，看不到 PDF 图像——主控补做了图像实测（§7.4）；② GPT-6 Astra / Qwen3.5-4B / checkpoint 99 的规格无法外部核实，标「待核实」；③ 这是作者自审，不构成任何编辑决定 |

---

## 2. 论文类型判定

**主类型 B（归因型），副类型 D（评测协议），以 A（能力型）的口吻写作；C（机理型）只有故事。**

| 类型 | 本文证据 | 判断 |
|---|---|---|
| **B 归因** | §4 三问；§4.2 "This fixes the executor while changing the training source"；Table 1 五条件、Table S3 三 seed、Table S2 三层判据 | **成立**，是本文真实增量 |
| **D 协议** | Eq.(2) 的 A(τ)；Table S12 四类谓词 × 100 正/100 负审核；Table S13 writable-evaluator 对照 | **成立**，且质量高 |
| **A 能力** | 摘要 "co-optimization framework"；贡献 1–3；"complete system 57.11%" | **不成立**：无同接口外部 baseline，且 57.11% 低于自己的 teacher（69.11%） |
| **C 机理** | Fig.1 "stale support pose"、§1 的堆叠故事 | **不成立**：Fig.1 自标 "Conceptual illustration"；Table S5 的 mechanism pilot 测 release/orientation/recovery，**没有测 pose refresh** |

按 Prompt §1：同时声称 A 与 B 时，必须把两类主张的证据分开。本文把**表格**分开了，但没有把**证据强度**分开——A 类没有任何同能力外部对照，B 类的核心对比没有不一致对。两类都停在"内部自洽"。

---

## 3. 三方共识与分歧

### 3.1 共识问题（按严重度排序）

| # | 问题 | 提出者 | 关键位置 |
|---|---|---|---|
| 1 | headline 用 native checker，而作者自己证明它会 false pass | R1 F1 / R2 M2 / R3 F3 | §4.1 Metrics；Table S2；C20 (appendix:183) |
| 2 | 生成器身份、prompt、粒度、可写范围、非法改动的拒绝机制全缺 | R1 M1 / R2 F1 / R3 M8 | method:40–42；appendix:7, 86 |
| 3 | 核心对比只给净 +32，无 W/L、无 McNemar、无 CI | R1 F2 / R2 F3 / R3 M2 | §4.2；Table S3 |
| 4 | 真机 24 次（每任务 6）撑不起 45.83% vs 25.00% | R1 M4 / R2 M5 / R3 M3 | Table 4/5；Table S14 |
| 5 | 附录最后两节读起来在否认正文实验 | R2 F3 / R3 F1；R1 视为最大风险 | appendix:168, 253 |
| 6 | H⋆ 无 diff；进化出来的可能只是 settle/abort/IK retry | R2 F2 / R3 M8 / R1 M8 | appendix:180, 262；Fig.3 |
| 7 | 无同能力外部 baseline，且系统低于 teacher | R1 M3 / R2 M1 / R3 M4 | §1, §4.1；Table S11 |
| 8 | OOD 缺 RFT-H0 列；7/15 任务族是蒸馏来源；"held-out tasks" 措辞错误 | R1 M5 / R2 M2 / R3 M1 | Table 4；Fig.2 图注 (method:21) |
| 9 | 1,041 条里 27 rejected + 90 needs-review，且标签未做 gate | R1 M3 / R2 M4 / R3 M5 | appendix:63；§3.3 |
| 10 | 成本只算 collection，search / RFT / 额外 ablation 未计价 | R1 M7 / R3 M6 / R2 M1 | §4.2；Table 2；appendix:157 |
| 11 | 术语与符号混乱：co-optimization vs alternating；tool vs harness；Full_s2 vs Full | R2 m1 / R3 M7 / R1 m1 | abstract；§3.4；Table S17 |

### 3.2 分歧点

| 议题 | 分歧 | 主控判断 |
|---|---|---|
| 新颖性 | R2 给 3（骨架 = WHALE 的 alternating search + RFT），R1/R3 给 5（归因判据 + 三层判据是真增量） | **4**：方法骨架非新，但 A(τ) 判据与 H₀ 复原测试是可发表的方法论贡献 |
| “自动”缺披露的性质 | R2 判 FATAL（不可证伪），R1/R3 判 MAJOR（文档缺口） | **FATAL**：若生成器不可核验，"tool evolution" 与"工程师改代码"不可区分，这是方法主张的成立条件，不是写作问题 |
| 写作 | R2 给 6（精确、克制），R1/R3 给 4（密度过高、附录自相矛盾） | **4**：单句质量高，但全局可读性与自洽性差 |
| 附录自我否认 | R3 判 FATAL，R2 引为证据但判在 F3，R1 当作"诚实但危险" | **FATAL**：只读附录的审稿人会得出相反结论，这是可修复但必须修复的致命伤 |
| 是否可救 | 三人一致：**大部分缺口可用作者已有日志在 rebuttal 内补齐** | 同意：补完 P0 可到 6（weak accept） |

---

## 4. Reviewer 1 —— 实验与统计（原文整理，保留编号与引文）

### 4.1 一句话总结
TERM 在固定工具接口的前提下交替「冻结学生、用局部失败证据让生成器改写执行 harness」与「冻结 harness、用通过验证且可归因的自生成轨迹做拒绝采样微调」，在 15 仿真任务×30 场景与 4 真机任务×6 布局上报告 native SR 从 7.33%→57.11%（仿真）、25.00%→45.83%（真机）。

### 4.2 类型判定
A + B 双主张，证据混在同一套数字里。B 的对照设计（2×2 交叉、等数据、等 quota、等更新预算、3 seed、恢复 H₀）形式上优于同类，但统计不可识别（F2）；A 的真机只有 24 次/条件（M4）。

### 4.3 Strengths
- **S1 配对溯源纪律**：每 episode 记录 task contract、action limits、initial state、initial model input、initial predicates 五项且 "These five records must agree within a pair"，并记 GPU UUID 与 runtime version；App. K 对每个 pair 做 byte-for-byte 比对。
- **S2 三层判据 + 归因约束**：e(τ)=1{V(τ)=pass}A(τ)，明确 "an internal executor substitution cannot become a decision attributed to the student"。把"任务成功"与"这个成功决策算谁的"分开，是可复用判据。
- **S3 等数据/等 quota/等更新/3 seeds + H₀ 复原**：检验"学生是否真的从更好执行中学到东西"的正确骨架。
- **S4 保留不利证据**：C13 手写 demo、C14 自动搜索无法恢复、C19 外部数据回归（143/450→124/450）、0.5 mm 门限"not calibrated"、C05/C06 成功而 C07 失败。
- **S5 威胁模型测量**：Table S13 的 writable-evaluator 控制给出 0.5 pp vs 24.00 pp 的 report–audit gap；Table 2 单列 GPU-min/eligible trajectory。

> 复算支持：tab:taskmean 六行 Mean 全部精确复现；tab:tasks 六列合计与 tab:main 一致；tab:search 六行 Success=150+W−L 全部成立；tab:real_pairs 五个 Net 全部等于边际差；tab:data_yield 的 400/1200、520/1200、9.75、7.85 全部成立。**表格算术本身是干净的，问题在口径与统计。**

### 4.4 Weaknesses

#### FATAL

**F1｜成功判据不可辩护；headline 是上界，且偏差可能与干预方向相关**
- 三层口径：257 native ⊃ 239 full-verifier ⊃ 217 eligible，即 57.11%→53.11%→48.22%。18 次（4.00 pp）native 过而 full-verifier 不过，再 22 次因观测/归因不完整被剔除。而 §4 Metrics 写 "It is the primary metric throughout the stage comparisons"——headline 用的是最松、且被附录证伪的那层。
- 两处归属矛盾：§4 把 31 帧 hold 归给 full verification，Fig.3 图注却写 "all 31 post-terminal native hold checks pass"；C07 更直接证明 native 结果文件在 hold 只过 2/31 时仍报 success。
- C20 反向：31 帧全过、ordering/released 全过，而苹果已掉到桌下（0.0646 m），"the ordering predicate omits this workspace requirement"。
- 偏差不是常数：release timing / settling 类编辑恰是"把物体推出桌面"的高风险改动，未被编码的 on-table 约束恰好不监控这类失败 → **会系统性偏袒 Full**，而非整体抬高截距。
- 全文无 mm/deg 容差；唯一 mm 数字是接触深度，且明确 "not treated as a calibrated physical force limit"；0.5 mm 只是历史 search 门限。
- 分母处理正确（unknown/failed 留分母；人工接管算失败），但 timeout / invalid output / init failure 从未分列。

> **审稿人措辞**："The paper's own supplementary section K documents a case where the headline checker passes a task whose object has fallen below the table (world-height 0.0646 m), and another where the native flag reports success with 2 of 31 hold samples passing. Since the reported 57.11% is computed by exactly that checker, it cannot be read as a task-success rate; it is a criterion-relative upper bound of unknown size, produced by a predicate set the authors know to be incomplete."

- **需补**：完整谓词表（每任务空间关系 + 数值容差 + hold 帧率/秒数 + on-table/workspace 包含 + process 顺序项）；用补全谓词重跑 450 条已记录日志；报告四类谓词"合取"的假阳率；native/full/eligible 三层并列。
- **Rebuttal**：部分。重算日志可离线完成；"release 类编辑是否更易推出桌面"需按失败模式重统计，可能改结论方向。

**F2｜全文零统计推断，关键对比在现有记账下不可识别**
- 全库 grep：McNemar = 0、p-value = 0、significan = 0；只有三处声明 min–max "not confidence intervals"。
- 作者自己在 §4 定义了 W/L 与 `100(|W|−|L|)/|D|`，450 场景确实是 paired，但只在 tab:search（对 SFT）、tab:real_pairs、source pilot（7/1）、tab:complex（1/0）、Guava（48/67）给了不一致对，**恰在 RFT 数据源与全部 OOD/ablation 上不给**。
- 按边际数做包络复算：RFT-H0→RFT-Evo（+32）worst-case **p=0.101**，best-case 4.7×10⁻¹⁰；Tools→RFT-Evo（+23）worst 0.262；RFT-Evo→Full（+30）worst 0.124；One round→staged（+12）worst 0.570；OOD Tools→RFT-Evo worst 0.73–0.83。
- 唯一能用自家表格定界的是 recursive vs restart：由 62/8 与 49/9 推出 p∈[1.22×10⁻⁴, 0.0595]——**正好横跨 0.05**，而这是检验"继承 + 累积证据"这一核心机制的唯一对比。
- 单位错误：15 任务×30 场景是簇设计。按任务为单位的簇级 95% CI，Full 均值 [43.42, 70.80]（between-task SD 24.72 pp, t14），而场景级 Wilson 只有 [52.50, 61.60]。
- 全文唯一完整报告 450 对 G/L 的对比（Guava 48/67）本身 exact McNemar p=0.093，作者写成 "decreases from 143/450 to 124/450"——说明作者会算，只是没在自己主张上算。

> **审稿人措辞**："Under the authors' own marginals, the RFT data-source gain is compatible with p=0.10 as well as p=4.7e-10. This is not a request for more experiments; it is a request to report numbers the authors already hold."

- **需补**：每个对比给 (a,b,c,d) 或 W/L、exact McNemar p、配对风险差 + CI（任务簇 bootstrap 或混合效应）；三个 seed 各给；OOD 与 ablation 同样给。
- **Rebuttal**：多数可以——补报已有日志，不是新实验。属"可修复的致命"。

#### MAJOR
- **M1 生成器完全未定义**：四点（模型/prompt、粒度、可写范围、非法拒绝）全缺；App. A 仅 "The generator is fixed across search arms"。
- **M2 交叉设计第五格缺失**：{π_init, π_final}×{H₀, H⋆} 的 (π_orig, H⋆) 全局缺失，数据源×harness 交互从未测量。方向已可看出不利：harness 效应在未训练学生 +54（12.00 pp），在 RFT 学生只有 +30（6.67 pp）——与"协同"叙事相反，作者未讨论。OOD 缺 RFT-H0，唯一代理 Tools→RFT-Evo 混杂"是否做 RFT"与"数据来源"。
- **M3 缺"更简单做法"对照**：唯一比较是 160 vs 160；evolved 源有 520、原始源 400，匹配在 160 反而丢弃 30% 更多 evolved 记录。无 320/640 剂量点，无法排除"数据量"效应。无 Astra+H⋆ 臂（69.11% > 57.11%，即"直接部署更强模型"优于全流程）。无 filtered-SFT 对照（27 rejected + 90 needs-review）。
- **M4 真机 24 次/条件**：11/24 vs 6/24，6 wins/1 loss，exact McNemar p=0.1250（单侧 0.0625）；配对差 Wald 95% CI [0.90, 40.77] pp；每任务 3/6 的 Clopper–Pearson CI [11.81, 88.19]（宽 76.4 pp）。80% power 约需 53 layouts/条件。
- **M5 任务级 in-distribution 重叠未披露，Fig.2 图注表述错误**：7 个蒸馏来源任务族恰是 15 个评测任务里的 7 个。Full 在 7 个来源族 = 150/210 = **71.43%**，8 个非来源族 = 107/240 = **44.58%**；SFT 为 102/210=48.57% 与 48/240=20.00%。作者在 tab:distillationfull 里报过基线的 48.57，却从不为自己的系统报同一切分。Fig.2 图注 "evaluated on held-out tasks" 与事实不符（只有 scene 是 held out）。
- **M6 真机硬件与协议交代不全**：相机型号、标定方法、控制频率、夹爪型号全缺；76 次失败只有总数与 15 次接管/6 次 unknown，无失败模式分类；决定是否介入的现场操作者是否盲于条件未说明；物理 reset 只有"照片 + 测量"，无 hash/指纹却按 paired 分析。
- **M7 成本记账不完整**：Table 2 只给 collection 65/68 GPU-h；search 从未计价（6 臂×24 提案×288 预留执行 + 3 seed 诊断）；Table 3 的 Comp./Long. 还隐含 ≥1,440 次未计入的 OOD episode 与约 240 次物理尝试。"less time per eligible demonstration" 只算采集、不算制造采集能力的成本。
- **M8 160 匹配使数据源对比混杂；harness 是捆绑变量**：520→160 的抽样规则未给，若偏好"容易场景"则 equal-data 对比反映的是场景选择；harness 一切比较都是 settling + release + orientation + recovery 一起上。

#### MINOR
- m1 tab:ablation 无分母与 seed 列；"No RFT" 与 "Tools" 同值（45.33/46/39/9）是同配置复用，图注未注明。
- m2 物理分母不一致：SR 用 24，而 App. G 说 calibration/rehearsal 排除在 SR 分母外、计入成本；tab:real_cost 标题却写 "including all attempted episodes"。
- m3 tab:data_yield 的 33.33%/43.33% 与 450 套件 SFT/RFT-H0 的 33.33/43.33 数值重合，易被读成复制错误；"Process violations /1,200" 单位未定义。
- m4 选择性叙述：蒸馏在 Rev. order 上从 76.67% 降到 63.33%（全表唯一回归），RFT 在 Red items 上 83.33→80.00，正文未提。
- m5 mechanism 表每任务 4 场景（总 n=8），H2/H3/H4 为累积式，无单 hook 对照；作者已标 diagnostic，建议降级或删除。
- m6 `checkpoint 99` 无步数/数据序/LR schedule；Astra 无版本/prompt/解码/预算；GPU 型号未给；无代码/日志/H⋆ 发布承诺。
- m7 定性图 provenance：Fig.3 用 Full_s2，App. K 另两个 case 用 NoReason_s2（消融臂），且 "training_eligible=false and pending physical review"——这层只在附录披露，正文图注未标；LLM 声明应具体到图号。

### 4.5 Questions to the authors
1. 请给出 RFT-H0→RFT-Evo 在 450 场景上的四格 (a,b,c,d)，以及四个 OOD split 各自的四格；再按三个 seed 分别给。
2. 请按 tab:tasks 报 7 个来源族 vs 8 个非来源族的两列成功率（Full = 150/210 = 71.43% vs 107/240 = 44.58%，SFT = 48.57% vs 20.00%）；确认任务族映射，并解释 Fig.2 "held-out tasks" 的措辞。
3. 31 帧 hold 的帧率与墙钟时长？哪一层判据要求 31/31？C07 的 native 结果文件在 2/31 时为何报 success？C20 的 on-table 要求为何不在谓词集内，补上后 450 条日志的分子变成多少？
4. 每个任务空间谓词的数值容差（mm/deg）？是否随任务变化？
5. 生成器是什么模型、什么 prompt/解码？改动粒度是补丁还是整文件？可写范围如何强制、非法改动如何拒？每臂 24 提案中 invalid/duplicate 各几次？
6. 为什么匹配在 160（而非 320/640）？520→160 的抽样规则？去重后唯一记录数是否仍是 520？
7. 决定人工接管的操作者是否盲于条件？请给 76 次物理失败的分类表（每臂）。
8. 系统总成本：search 实际执行 episode 数、生成 token、GPU-h；仿真总 episode 数（3150+1920+1440+？）；物理总尝试数（120+？）；Astra 单次推论延迟/成本？

### 4.6 最易被攻击的 5 句原文
1. "It is the primary metric throughout the stage comparisons."（§4.1）→ 自家 App. K 证明它会在苹果掉到桌下时判过。更稳：明说 native SR 是 criterion-relative upper bound，co-primary 为 full-verifier 53.11% 与 eligible 48.22%。
2. "The final system is evaluated on held-out tasks and a physical Piper robot"（Fig.2 图注，method.tex:21）→ 7/15 任务族是蒸馏来源。更稳：held-out scenes of 15 task families, seven of which are the distillation source families。
3. "the complete system reaches 45.83% across 24 layouts … compared with 25.00%"（abstract）→ 11/24 vs 6/24，6 wins/1 loss，p=0.125。更稳：11/24 vs 6/24（6 recovered, 1 lost; exact McNemar p=0.13），a feasibility demonstration。
4. "the other paired seeds agree in direction"（§4.2）→ "方向一致"不是检验；三 seed 共享同一 450 场景与同一 160 记录池，只复现优化噪声。更稳：报每个 seed 的四格与 p。
5. "only a strict improvement replaces the incumbent."（abstract / §3.4）→ 改善是全开发集意义下的，不是 scene-wise 单调（C05/C06 r2 成功而 C07 r2 失败）；r9 局部成功因 2.711 mm > 0.5 mm 门限不晋升，而该门限未校准。更稳：selection is whole-set lexicographic, not scene-wise monotone。

### 4.7 评分
技术质量 4｜新颖性 5｜实验充分性 4｜写作清晰度 4｜**总体推荐 4（reject；补齐配对统计、三层判据、seen/unseen 切分可到 6）**｜置信度 4。

### 4.8 给 AC 的一段话
这篇论文最值得接受的一点是把「任务成功」与「这个成功决策算谁的」用 Eq.(2) 的 A(τ) 归因条件分开，并配了少见的配对溯源纪律（五项一致记录 + byte-for-byte 比对），对 RFT/self-training 一族是有复用价值的判据。最致命的缺口是它用自家附录已证伪的 native 判据报 headline（C20：苹果在桌下、31/31 hold 全过；C07：2/31 hold 仍报 success），且全文零 p 值——在其自身边际数下，数据源对比的 exact McNemar p 可在 4.7×10⁻¹⁰ 与 0.101 之间任取。我不建议按现状接受；若作者用已有日志补出全部配对计数与三层判据，并按来源/非来源任务族分列，这篇可以成为一篇合格的 borderline-accept。

### 4.9 若被拒，最可能的拒稿理由排行
1. 成功判据不成立（自家反例）→ 补全谓词并重算 450 条日志，三层并列。
2. 无统计推断、不一致对缺失 → 补每对比的四格 + exact McNemar + 簇级 CI。
3. 真机 24 次（每任务 6）→ 改措辞为可行性演示，或扩到 ~50 layouts/条件。
4. 生成器未定义，方法不可复现 → 补生成器身份/prompt/粒度/拒改日志。
5. 未排除更简单做法（69.11% teacher、更多数据）→ 加 Astra+H⋆ 与 320/640 剂量曲线。
6. 核心机制对比（recursive vs restart）不可识别（p∈[1.2e−4, 0.06]）→ 补四格。
7. OOD 无 RFT-H0，泛化主张与数据源机制脱钩 → 补一行评测。
8. 任务覆盖面窄（7 技能 + 8 重组，全为抓放/推/抽屉）→ 明确 scope，或补插入/装配类。
9. 成本与可复现记账不全 → 汇总 search 与全部 episode/attempt。

---

## 5. Reviewer 2 —— 方法与归因（原文整理）

### 5.1 一句话总结
作者声称把「策略发出的工具调用」与「执行该调用的 harness 代码」解耦，先蒸馏（7.33%→33.33%），再冻结学生改写 harness（→45.33%），最后冻结 harness 做拒绝采样微调（→57.11%），并用"恢复原始工具后测学生"（50.44% vs 43.33%）证明进化的执行经验本身是可迁移的训练数据。

### 5.2 类型判定
**主类型 B，但以 A 的口吻写作，附带 D。建议按 B+D 重写。** 真实增量在第 2、3 条 contribution（"只改执行层、不动接口"与"H₀ 复原 + 等数据"的记账法），两者都是归因/协议贡献；abstract 与标题却包装成能力贡献。

### 5.3 Strengths
1. **H₀ 复原 + 等数据 + 等更新的三角设计**（§4.2, Table 1, S3）比多数 self-improvement 论文诚实。
2. **verifier 不是装饰**：S12 四类谓词各 100 正/100 负；S13 主动做 evaluator-writable 攻击（149/200 vs 101/200，差 24 pp）。
3. **附录自我否证极其坦白**（:180, :168, :253）——值得肯定，但同时是最大风险。
4. **定性证据带反例**：C02 "Full does not dominate"、C07（native 成功但 hold 只过 2/31）、C14（扩展接口仍全败）、C19（外部数据回归）。
5. **成本分账有意识**：Table 2 区分 actions/time/latency；S4 区分 attempt 预算与 GPU-hour。

### 5.4 Weaknesses

#### FATAL

**F1｜"自动进化"四要素只写了一条，生成器身份完全缺失**
- 全文无一处说明生成器是谁：method:40 只有 "The generator receives localized failure reasons… It uses these records to propose executable changes"；appendix 只有 "The generator is fixed across search arms"（:7）、"Three independent generator seeds"（:86）。
- **没有一个字说它是 LLM、哪个模型、prompt 是什么、上下文给多少代码、输出是整文件还是 patch。** 全库 grep "prompt" = 0；"LLM" 只出现在 LLM Usage Statement，而该声明只报了写作/画图/plotting，**唯独不给核心方法报 AI 使用**。
- 可写范围只有 S13 caption 一句 "Real robot safety controls are never writable"；非法改动如何拒只有 §3.5 "Invalid and repeated proposals consume their slots"——这是"占名额"，不是"被校验并记录原因"。

> **审稿人措辞**："The absence of the generator's identity, prompt, edit granularity, writable-file policy, and rejection logging makes the 'automatic' claim unfalsifiable. A reviewer cannot distinguish an LLM-driven code search from a human writing heuristics and labeling them 'proposals'."

- **需补**：生成器模型名/版本、完整 system prompt、每轮输入上下文、输出粒度（diff/整文件）、可写路径白名单、静态检查与拒绝原因日志、24 提案逐条 accept/reject。
- **Rebuttal**：可以解决（纯文档），但若生成器恰是 GPT-6 Astra，则 teacher/generator 同源，教师知识被注入代码而非来自搜索——必须一并披露。

**F2｜H₀→H⋆ 的 delta 从未披露；唯一可核验的生效改动是"5 步 settling ×2"，"tool evolution"与"启发式补丁"不可区分**
- 论文从未列出 H⋆ 相对 H₀ 的代码差异，也没有"24 个提案中几个被接受、最终 H⋆ 由哪几处改动组成"的表。
- 读者只能拼：C01 唯一生效改动 "only five-step settling is recorded as an active modification"（:180）；C02 "three-step wait and three stall aborts"；C03 "seven stall aborts and two rejected IK retries"；S7 手写臂是 release correction / orientation reselection / recovery。合起来 H⋆ ≈ {抓前 settle、release 时机、朝向重选、stall abort、IK retry}——**全是 manipulation 工程里最标准的防御性启发式**。
- 更糟：正文 §4.3 用 Fig.3 讲"从 edit 到 execution"，而 appendix 明说 "can placement and reverse stacking use NoReason_s2, an ablation arm. They must not be presented as three successes of the final full method."（:168）。Table 3 里 NoReason = 52.22%，比 Full 低 4.89 pp。
- 缺的最小对照：既然生效改动就是"抓前多等 5 步"，"在 H₀ 上全局固定加 K 步 settle（K=3,5,10）"必须做；"策略层 on-failure retry"与"executor 层 stall abort"必须分开。Table S8 的 "Best handwritten interface"（184/450）不能替代：一次手写、无调参预算、无逐启发式拆分。

> **审稿人措辞**："As far as the supplied evidence shows, the evolved harness is a small set of standard defensive heuristics. The paper never shows the H0→H* diff, so 'tool evolution' and 'adding settle/abort/retry patches' are observationally equivalent. The missing control is trivial to state and was not run: H0 plus a fixed global settle rule."

- **需补**：H⋆ 完整 diff；逐轮 accept/reject 表；"全局固定 settle"与"仅 executor retry"两个最小对照；把 C01–C03 换成 Full 臂案例。
- **Rebuttal**：部分。若"全局 settle"就能拿到大部分收益，本文内核不成立。

**F3｜归因链没有闭合：核心 data-source 对比无不一致对，OOD 缺 RFT-H0，消融是全流程消融**
- (a) §4.2 只给 "+32 net"，**没有 W/L**。论文在别处会给（S5 search 62/8、S10 physical 6/1），唯独最核心的 RFT-Evo vs RFT-H0 只报净值。净 +32 可由 W=40/L=8 或 W=200/L=168 产生，证据强度差一个量级。
- (b) Table 4（OOD）只有 SFT/Tools/RFT-Evo/Full，**没有 RFT-H0**。本文真正的 B 类主张（"进化执行产生的数据更好"）**在 shift 下从未被检验**；而 §4.4 却写 "tests both policies with both harnesses"——"both policies" 恰好绕开 π_orig。Table 3 的消融臂**全都有** Comp./120 与 Long/120，说明 OOD 设施是现成的，只是没给 RFT-H0 用。
- (c) Table 3 每行都不是"只变一个因素"：reason/event 变体改的是搜索输入，于是 H⋆ 变、训练数据变、策略变——"localized evidence 值 3.55 pp"的读法不成立；最近两行差 2 个 episode（53.56 vs 53.11），必然是噪声。
- (d) 因子设计缺 (π_orig, H⋆) 一格，交互项不可识别。

> **审稿人措辞**："The claimed data-source effect is therefore not identified either under shift or with a test statistic."

- **需补**：RFT-Evo vs RFT-H0 的 2×2 计数 + McNemar；OOD 加 RFT-H0；(π_orig, H⋆) 一格；消融改成"固定 H⋆ 只换评测/训练规则"的隔离式对照。
- **Rebuttal**：部分（W/L 与 (π_orig,H⋆) 若日志里有，一天可补；OOD 的 RFT-H0 需跑 480 episode）。

#### MAJOR
- **M1 无同能力外部 baseline，且系统低于老师**：69.11% vs 57.11% 并排写在引言，却没说明 Astra 是否同 H₀/同 call 预算/同 observation 权限；appendix:65 用虚拟语气 "would require"，即对齐测试没做。π0/OpenVLA/RT-2 一个没跑。需补 Astra@H₀ 预算对齐、更大 student、总成本表。
- **M2 头条指标用论文自己证明不可靠的 checker**：§4.1 "It is the primary metric"；C20/C07 反例；full-verifier 只有 53.11%（Tools 41.11、RFT-Evo 46.44、RFT-H0 39.33）。且 held-out 只在场景级，7/15 任务是 SFT 训练任务。
- **M3 统计与调参公平性**：主表单 seed；190 vs 204 无不一致对，仅靠 120 场景三 seed 的 min–max（53–57 vs 46–51，作者自注 "not confidence intervals"）；手写臂作者/时点/预算未报告；Table 3 的 Real/24 差异 8–11 即 1–3 个 episode。
- **M4 数据卫生与"更简单做法"**：1,041 条里 200 approved / 724 unreviewed / 90 needs-review / 27 rejected，且 "not uniformly enforced as a training gate"，摘要仍写 1,041；400/520→160 的去重规则未定义（丢弃 60%/69%）；无"400 条全用上"对照。
- **M5 真机与结论越界；共优化闭环从未闭合**：每任务 6 次、2/6 写成 "33.33%"；§3.5 说 "The update can be repeated after collecting further eligible trajectories"，实际 Full 是固定 160 条切 54/53/53，appendix:45 自认 "differs from the method option that recollects data with each updated student"——**第二轮从未发生**，Conclusion 却写 "separates behavior acquisition, execution improvement, and student self-training"。

#### MINOR
- m1 符号：π_⋆ 与 H_⋆ 共用星号；`\initpolicy` 在 sections/preamble.tex 被重定义为 π_s；`\hbase` 定义未用。
- m2 四个 OOD split 的任务构成、每任务场景数、"novel composition" 定义未给。
- m3 Table S2 有 7 个条件（含 RFT-stage1 51.33%），Table 1 只有 5 个；正文从未提 stage1，而 54 条记录就到 51.33%，暗示"数据量"而非"来源"是主因。
- m4 埋掉的负结果：Guava-SFT 15 任务 143/450→124/450（48 gains/67 losses），正文完全没提——唯一外部数据源对照，且是负的。
- m5 审核金标准无标注人数/盲评/IAA；24 pp 风险只在附录。
- m6 `checkpoint 99`、`17 batches` 无对应；LoRA rank 16、λ=0.25 无消融。

### 5.5 Questions to the authors
1. H⋆ 相对 H₀ 的完整 diff，24 个提案逐条 accept/reject 与拒绝原因？
2. RFT-Evo 与 RFT-H0 在同一 450 场景上的 (W, L)？
3. 400/520→160 的去重与抽样规则？丢弃的 240/360 条任务内分布是否与保留集一致？
4. 15 个任务中 7 个在 SFT 训练集内，请给 7 seen / 8 unseen 分解，以及 +32 如何分配？
5. Table 4 缺 RFT-H0：该条件是否已跑过？为何 Table 3 的 Comp./Long 能覆盖六个消融臂，Table 4 不能覆盖 RFT-H0？
6. Astra 的 311/450 是否在同 call 预算、同 H₀、同 observation 权限下测得？
7. "Best handwritten interface" 由谁在什么时点写？是否已看过搜索结果？调参预算是否可比？
8. 摘要用 native 57.11% 而 full-verifier 为 53.11%，既然 §3.4 论证 native flag 不足，为何不换主指标？

### 5.6 最易被攻击的 5 句原文
1. "a policy--tool co-optimization framework"（abstract）→ 实际是交替冻结（block-coordinate），只跑了一轮半。更稳：an alternating (block-coordinate) procedure。
2. "This fixes the executor while changing the training source."（§4.2）→ 同时变了实例构成、观测分布（H⋆ 的 refreshed pose/settle/abort 改变 return）、难度混合。
3. "The crossed comparison in Table 4 tests both policies with both harnesses."（§4.4）→ 只有 4 格，恰好不含 π_orig。更稳：the RFT-H0 arm is not included, so the data-source effect is tested only under H₀。
4. "Invalid and repeated proposals consume their slots."（§3.5）→ 全文对"非法改动如何拒"的唯一描述，且描述的是"占名额"。
5. "The earlier search did not establish the complete tool-to-student improvement chain."（appendix:168）→ 否证的正是本文中心主张。

### 5.7 评分
技术质量 4｜**新颖性 3**｜实验充分性 4｜写作清晰度 6｜**总体推荐 3（reject）**｜置信度 4。

### 5.8 给 AC 的一段话
最值得接受的是它把"执行层改进"与"权重层保留"用 H₀ 复原 + 等数据 + 等更新拆开，并配了带独立审核与可写性攻击对照的 verifier——这个记账法值得社区借用。最致命的缺口是生成器身份/prompt/可写范围全程未披露、H₀→H⋆ 的 diff 从未给出，唯一可核验的生效改动只是"5 步 settling ×2"，使"自动工具进化"与"加几个标准启发式补丁"不可区分；同时核心 data-source 对比只有净 +32、OOD 表又恰好缺 RFT-H0。我不建议接受：这篇论文目前是一篇优秀的**评测协议**草稿，被写成了**方法**论文，而方法侧缺的正是那两张最能定生死的表。

### 5.9 若被拒，最可能的拒稿理由排行
1. "自动"实为未披露的生成器 → 公开生成器/prompt/白名单/24 条日志/diff。
2. 进化内核 = 固定启发式，缺最小对照 → 加"全局固定 settle(K)"与"仅 executor retry"。
3. 核心归因无统计、OOD 缺 RFT-H0 → 补 W/L + McNemar，补一列。
4. 系统低于自己的老师且无同能力外部 baseline → Astra@H₀ 对齐、更大 Qwen、总成本。
5. 真机 24 次 → 降级为可行性，或扩到 ≥100/臂。
6. SFT 数据 27 条 rejected 未受 gate 约束 → 剔除后重训。

---

## 6. Reviewer 3 —— 呈现、OOD 与一致性（原文整理）

### 6.1 一句话总结
作者提出 TERM：用 GPT-6 Astra 的 1,041 条工具调用示范把 Qwen3.5-4B 蒸馏成初始学生 π_s；冻结学生，用失败谓词与执行 trace 驱动 execution harness 代码进化得到 H⋆；再冻结 H⋆，用通过验证且可归因的自生成轨迹做 rejection-sampling fine-tuning 得到 π_⋆；最后用 H₀ 复原、等数据、等预算三组对照，把执行增益、数据增益与权重保留增益分开。数字为 15 仿真任务×30 场景上 7.33→33.33→45.33→57.11%，24 个真机布局上 25.00→45.83%。

### 6.2 类型判定
A + B + C，重心在 B；C 只有故事，没有进入定量检验。
- A 需要同接口外部对照，本文只有 teacher reference 与附录里一个变差的 Guava-SFT → A 不成立。
- B 基本成立，但被附录最后两节和自我否定句削弱。
- C：Fig.1 + §1 讲 "stale support pose"，但 Fig.1 是 conceptual illustration，Table S5 只测 release/orientation/recovery，**没有测 pose refresh** → C 无定量证据。

### 6.3 Strengths
S1 2×2 crossed + H₀ 复原（Table 1 + S9）把三类增益分开，caption 明确 "Both data-source RFT rows use H0 at test time"。
S2 三个 paired training seeds 方向一致（195/227、192/223、198/229）。
S3 verifier 可靠性审计 + writable-control（S12/S13）少见。
S4 search 对照预算匹配（24 proposals、288 dev executions、同一 generator，含 restart/binary/error-text/handwritten/random）。
S5 数据 yield 与真机配对协议（1,200 attempts/source、400 vs 520、9.75 vs 7.85 GPU-min；24 reset-matched layouts × 5 arms）。

### 6.4 Weaknesses

#### FATAL

**F1｜正文与附录互相否认：读者不知道哪份文档可信**
- 附录最后两节用无作用域否定句，声称没有 equal-budget collection、equal-data RFT、blinded verifier reference set、clean OOD audit、fair external comparison、physical Piper trial；正文 Table 1–5、S1–S9 恰恰报告了其中多数。
- 正文从未介绍"20 scene / 65 executions"这套 retrospective collection 与主实验的关系。
- 原文：`appendix.tex:253`；`:168` "All selected records still have training_eligible=false and pending physical review. The earlier search did not establish the complete tool-to-student improvement chain."；`:244` "None of these observations establishes a benefit from equal-size evolved-tool training data."；`:217` "C02 … Full does not dominate"；`:218` "C03 … ablation recovery"。

> **审稿人措辞**："A reader who opens the appendix first will conclude that the paper did not run the equal-budget, equal-data, verifier-audit, OOD, or physical experiments that the main text reports. Which document am I supposed to believe?"

- **需补**：§4 开头加"证据地图"；§K/§L 否定句加显式作用域；"The earlier search" 指明是历史 RSI search 还是主 search；C02/C03 的 Full 改名 Hist-Full_s2 并注明不是 main Full；"Real case coverage" 改为 recorded/archived。
- **Rebuttal**：能，但必须改稿；限定词在段首、否定句在段尾，只读附录的人看不到限定。

**F2｜Fig.3 evidence chain 未建立，且该记录不是 training-eligible**
- Fig.3 是全文唯一 command-level evidence chain；caption 说 "from proposed edit to recorded evidence"、"all 31 post-terminal native hold checks pass"；§4.3 说 "The image sequence and the 31 passing hold checks link the change to an observed task completion."
- 但附录说 "exact pre/post-command alignment has not been independently established"（:206）、"training_eligible=false"（:168）、"not independent geometric re-evaluation"（:170）。因此帧-命令对齐未建立、该 episode 不满足 RFT eligibility、31 hold 只是 native checker。
- "Full_s2"（:168）与 catalog "Full r1/r2/r3"（:220）关系未定义；Fig.3 无 case ID。

> **审稿人措辞**："The figure that is supposed to prove the execution-to-supervision chain is, by your own appendix, a set of representative frames whose command alignment is not established, from a record that is not training-eligible. What does the figure establish that a caption cannot?"

- **需补**：scene ID、seed、round、program hash、frame index→command 对齐表；training_eligible=false 是 V 还是 A 失败；31/31 native hold 为何仍 pass；帧率与秒数；换 eligible trace 或降级为示意。
- **Rebuttal**：部分；拿不出对齐表就必须降级并删 "link"。

**F3｜成功判据不可复现：31 帧无秒数、无容差；headline 用 native checker，而论文自己证明它会 false pass**
- §4.1 只说 "31 post-terminal frames where a held state is required"，全文无帧率、无 mm/deg 容差、无 per-task 判据表。
- C20："passes the native ordering and released checks for 31 frames. However, the final image shows the apple below the tabletop … world-height is 0.0646 m … It is not a genuine successful ordering demonstration."（:183）
- Table S9 显示 257 native vs 239 full-verifier，18 个 native pass 未通过 full verification，正文未讨论。

> **审稿人措辞**："You argue the native checker is insufficient (C20), yet your headline number is the native checker. What is the hold time in seconds, what is the spatial tolerance, and how many of the 257 Full successes are C20-like false passes?"

- **需补**：per-task 帧率/hold 秒数/容差；native vs full 的 2×2；full-verifier SR 并列；unknown 处理；257 中 C20 类估计数。
- **Rebuttal**：能（若内部有帧率/容差）；若 31 帧无时间单位，指标需重定义。

#### MAJOR
- **M1 held-out 相对什么没有区分；7/15 是示范任务；"held-out tasks" 是错的**：§4.1 只说 scene sets disjoint；附录 §A 的 disjoint 列表不含 1,041 条示范；未区分相对示范/搜索/Qwen3.5-4B 预训练。SFT 7 个 source tasks 102/210=48.57%，8 个 non-source 48/240=20.00%；Full 150/210=71.43% 与 107/240=44.58%；Base 6/210=2.86% 与 27/240=11.25%。Fig.2 caption 说 "evaluated on held-out tasks" 与 "30 new scenes per task" 矛盾。"Unseen object" 未定义新实例/新类别，无对象清单、无预训练审计。Table 4 还省略 RFT-H0。
- **M2 统计**：Table 1 是 seed 1（附录 §C），caption 未写；3 seeds 只覆盖 RFT-H0 vs RFT-Evo，不覆盖 Tools 与 Full；RFT-Evo vs RFT-H0 只有 +32 net，Full vs RFT-Evo 连净数都没有；候选选择每 proposal 仅 12 dev scenes（1 scene=8.3 pp），足以翻转 strict improvement，未报 6 轮中有多少 1-scene 边际。
- **M3 真机 feasibility 级**：每 task 6 layout、每 task-condition n=6，1 layout=16.7 pp；Full vs SFT 6 wins/1 loss，p≈0.125；设置只有 "640×480 overhead, the same SAM3, depth and pose interface"：无相机型号/镜头/曝光、depth 型号、SAM3 版本、pose 来源、控制频率、夹爪型号/开度、标定流程/重复精度、光照/桌面、reset hash；无 reviewer 数量/一致性。4 个 physical task 中 3 个是 source task，只有 reverse stack 是新任务且最低（2/6）。Table 3 的 "Real /24" 给 7 个 ablation arms 真机数字，但 §G 只描述 5 个 primary conditions，168 次（7×24）真机尝试无协议，与 §I 的 120 attempts 不一致。
- **M4 无同接口外部 baseline；Full 低于 teacher**：唯一外部数字是 Astra 69.11%，比 Full 高 12 pp，无参数量/延迟/GPU 成本；Guava 只在 C18/C19 出现且变差；§K 自己说 fair external comparison 没有。
- **M5 数据来源与训练 gate**：200 approved / 724 unreviewed / 90 needs-review / 27 rejected，标签未做 gate，但摘要仍用 1,041；§A 的 disjoint 列表不含 1,041 条示范；1,041 是 records 不是独立 episode（§3.3 自认）。
- **M6 成本记账不完整**：Table 2 只给 deployment 与 collection；§4.2 说 "Search and subsequent training are additional costs (see supplementary material)"，附录 §I 没给总数，反而说 "Generator tokens … must accompany final compute accounting"；6 轮×4 proposals×12 dev scenes、60-scene selection、3 generator seeds 未计；Table 3 的 Comp./Long./Real. 隐含 7 arms×(120+120+24)=1,848 次额外评估未进 §I 的 3,150/1,920/120 计数。
- **M7 术语与符号**：abstract "policy–tool co-optimization" 暗示联合优化，method 是交替冻结；"tool" 与 "harness" 混用；π_s / π_orig / π_⋆ / π_final 未统一；附录有 RFT-stage1 / Full_s2 / NoReason_s2 / ckpt99 / Guava-SFT ckpt142 / H2–H4；C02 "Full does not dominate" 的 Full 是 Full_s2 不是 main Full；附录 "real retrospective case collection" 实为仿真 seed，用 "real" 会误读为真机。
- **M8 "automatic" 必要信息缺失；有 handwritten 程序混入；H⋆ 无 diff**：§L 说 "generated or handwritten program"；C17 明确 "Handwritten H0/H2/H3/H4; not search generations"；主文 selection 是 4 项 lexicographic，附录却有 "historical 0.5 mm gate explains non-promotion"（:241），该 gate 不在主文且未校准；附录还说 "Legacy development selection also reused results across GPU assignments"（:264）。
- **M9 Fig.1 的机制没有 trace/ablation 支撑**：Fig.1 是唯一讲 "stale support pose" 的地方；图底部写 "Conceptual illustration"，LLM statement 说 image-gen assisted，但 caption 用事实语气；机制从未出现在任何表/trace/ablation；reverse stack 只有聚合数字（3.33→11/30）。

#### MINOR
- m1 Table 1/3/4 caption 缺 seed；Table 3 "Sim SR" 缺分母 450；Table S9 的 RFT-stage1 未标 H0/H⋆。
- m2 Fig.5 无 outcome/split 映射；Fig.4 右侧真机行无 success/fail label。
- m3 Abstract 密度高但缺限定：8 个数字，无 seed、无 native checker、无 "7/15 是训练任务"、无 31 帧。
- m4 Table S12 unknown 处理不清：每类 2–4 unknown，若排除则分母不是 100。
- m5 选择性报告回归：SFT 在 Rev. order 低于 Base（63.33 vs 76.67），Full 只打平；RFT-Evo 在 Red items 低于 RFT-H0（80.00 vs 83.33）。
- m6 无 repo/代码/数据/H⋆ diff。
- m7 LLM statement 粒度不够："numerical comparison design" 是 LLM 选对照还是只实现？Fig.1 哪些像素生成/recorded？harness 代码是否 LLM 生成？
- m8 接触模式覆盖：15 任务中 9 个 pick-and-place、2 push、1 stack、1 drawer、1 shell、1 ordering；无 insertion/assembly/deformable/pouring/bimanual；"long horizon" 是序列长度不是长程结构。
- m9 主文无 Limitations 段。

### 6.5 Questions to the authors
1. 7/8 task split（SFT 48.57% vs 20.00%，Full 71.43% vs 44.58%）：请确认并放主文，abstract 标注 seen/unseen。
2. Fig.3 对应哪个 case/seed/round/program hash？training_eligible=false 是 V 还是 A 失败？31 帧帧率/秒数？frame→command 对齐表？
3. "Unseen object" 是新实例还是新类别？每 split 对象清单？是否在 Qwen3.5-4B 预训练中出现？
4. 1,041 条示范 scene ID/hash 与 450 test 的交集？§A disjoint 列表为何不含 demonstrations？
5. RFT-Evo vs RFT-H0、Full vs RFT-Evo 的 W/L 与 McNemar？Table 1 逐任务 95% CI？
6. 生成器型号/版本？patch 粒度？可写范围？非法改动如何拒？accepted harness 里多少 handwritten？H⋆ diff 能否公开？
7. Astra 参数量/延迟/显存/成本？257 个 Full native successes 里多少 C20 类 false pass？
8. 相机型号/控制频率/夹爪型号/标定流程/reset 指纹？per-layout 结果、失败模式分布、reviewer 数量/agreement？

### 6.6 最易被攻击的 5 句原文
1. "Execution evidence thus guides revision and validates the selected change against the specified task requirements."（abstract）→ C20 + S13 证明 "validates" 过强。更稳：consistent with the pre-registered native and process checks; we do not claim independent validation。
2. "The final system is evaluated on held-out tasks and a physical Piper robot"（Fig.2）→ 7/15 是示范任务。更稳：held-out scenes from the same 15 task families (7 of which also supplied demonstrations)。
3. appendix:253 的无作用域否定句 → 更稳：The twenty-case retrospective collection is a qualitative audit set; it does not supply the equal-budget, equal-data, verifier-audit, OOD, external, or physical evidence reported in the main paper。
4. appendix:168 "The earlier search did not establish the complete tool-to-student improvement chain." → 更稳：these records illustrate local execution changes, not the complete chain, which is tested quantitatively in Tables 1–2。
5. "The image sequence and the 31 passing hold checks link the change to an observed task completion."（experiments:78）→ alignment "not independently established"。更稳：temporally ordered, but frame-to-command alignment has not been independently certified。

### 6.7 评分
技术质量 5｜新颖性 5｜实验充分性 5｜写作清晰度 4｜**总体推荐 4**｜置信度 4。

### 6.8 给 AC 的一段话
最值得接受的是 H₀ 复原 + 等数据 160 条 + 三个 paired seeds 的 crossed design 把 execution gain 与 data gain 分开，这在具身操作论文里不多见。最致命的缺口，是附录最后两节用无作用域否定句否认正文的 equal-budget/equal-data/verifier-audit/OOD/physical 实验，而唯一 command-level 的 Fig.3 记录是 training_eligible=false、帧-命令对齐未建立，读者无法判断哪份文档可信。我不建议接受，建议按 major revision 处理；若作者能补证据地图、把成功判据写成秒/容差、给关键对比 McNemar、并把 claim 收窄为 attribution-only，可以重新考虑。

### 6.9 若被拒，最可能的拒稿理由排行
1. 附录否认正文核心实验 → 改作用域 + 证据地图 + 改名。
2. 成功判据不可复现（31 帧无秒数/容差、native vs full）→ per-task 表 + 三层并列 + C20 类计数。
3. Fig.3 evidence chain 未建立 → 换 eligible trace + hash/frame index，或降级。
4. 无同接口外部 baseline，Full 低于 teacher → 跑一个外部 policy 或明确 attribution-only + teacher 成本 Pareto。
5. OOD 定义（7/15 示范任务、无预训练审计）→ 7/8 拆分、对象清单、demo/test 交集。
6. 真机 n=6/task → 加 layout 或降级 feasibility。
7. 统计 → seed/CI 表、W/L+McNemar、data-resampling seed。
8. automation 不可复现 → protocol + H⋆ diff；混合 handwritten 就改 claim。

---

## 7. 主控独立复核

### 7.1 表格自洽性（逐格复算，全部通过）

| 检查 | 论文值 | 复算 | 结论 |
|---|---|---|---|
| 逐任务合计 → Mean | 7.33 / 33.33 / 45.33 / 43.33 / 50.44 / 57.11 | 33/150/204/195/227/257 ÷ 450 | ✅ |
| OOD 四项加总 | Full 248/480 = 51.7% | 68+64+61+55 | ✅ |
| 消融 Comp./Long. | 61 / 55 | = OOD novel composition / long horizon | ✅ |
| 真机 | 11/24 = 45.83% | 6+9+8+10+11 | ✅ |
| 真机配对 | W6/L1 → net 5 | 11−6 = 5 | ✅ |
| 采集 yield | 33.33% / 43.33% | 400/1200, 520/1200 | ✅ |
| GPU-min/条 | 9.75 / 7.85 | 65×60/400, 68×60/520 | ✅ |
| 蒸馏数据 | 1,041 | 667+374；200+724+90+27 | ✅ |
| 配额 | 160 | 24×3+22×4 | ✅ |
| 成本计数 | 3,150 / 1,920 / 120 | 450×7 / 480×4 / 24×5 | ✅ |

**没有发现编造或算错。** 这应写进 Strengths——在具身论文里，全部表格可复算并不常见。

### 7.2 统计复算（论文未报告的部分）

**精确 McNemar（双侧）**

| 对比 | W / L | 不一致对 | p | 判读 |
|---|---|---|---|---|
| Tools vs SFT（仿真 450） | 62 / 8 | 70 | 1.8×10⁻¹¹ | 强 |
| Restart vs SFT（仿真） | 49 / 9 | 58 | 9.0×10⁻⁸ | 强 |
| **Full vs SFT（真机 24）** | **6 / 1** | **7** | **0.125** | **不显著** |
| Tools vs SFT（真机） | 4 / 1 | 5 | 0.375 | 不显著 |
| RFT-Evo vs RFT-H0（真机） | 3 / 1 | 4 | 0.625 | 不显著 |
| Full vs Tools（真机） | 3 / 1 | 4 | 0.625 | 不显著 |
| RFT-Evo vs RFT-H0（仿真） | **未报告** | — | 无法计算 | 正文核心主张之一 |

**Wilson 95% CI**

| 量 | 点估计 | 95% CI | 宽度 |
|---|---|---|---|
| Full（仿真） | 57.11% | [52.5, 61.6] | 9.1 pp |
| RFT-Evo | 50.44% | [45.8, 55.0] | 9.2 pp |
| RFT-H0 | 43.33% | [38.8, 47.9] | 9.1 pp |
| Full（真机） | 45.83% | **[27.9, 64.9]** | **37.0 pp** |
| SFT（真机） | 25.00% | [12.0, 44.9] | 32.9 pp |
| 单任务 3/6 | 50% | **[18.8, 81.2]** | **62.5 pp** |

**关键判断**：
1. 仿真工具效应（+12.00 pp）有强配对证据；核心"数据来源"主张（+7.11 pp）**从未给出不一致对**，按未配对 z 仅 2.14，属"很可能显著但论文无法自证"。
2. 真机所有对比都不显著（n=24，Full vs SFT p=0.125；CI 宽 37 pp）。摘要的 "45.83% vs 25.00%" 只能作为可行性演示。
3. 论文全表无一处 CI、无一处 p 值、无一处标注"单 seed"。
4. 按 R1 的包络法（只给边际、所有可行 b/c 分配）：RFT-H0→RFT-Evo 的 p ∈ [4.7×10⁻¹⁰, 0.101]；recursive→restart 的 p ∈ [1.22×10⁻⁴, 0.0595]——**恰好横跨 0.05**，而后者是"继承 + 累积证据"这一核心机制的唯一检验。

### 7.3 交互效应（论文未讨论，但很重要）

| 量 | 值 |
|---|---|
| SFT → Tools（只换 harness，不训练） | **+12.00 pp** |
| RFT-Evo → Full（同一学生，再换 harness） | **+6.67 pp** |
| Difference-in-differences | **−5.33 pp** |
| RFT-H0（43.33%） vs Tools（45.33%） | 训练一轮原始数据 **低于**只换工具 |

两点合起来削弱"co-optimization"叙事：在仿真里，**执行层的贡献大于学习层**（+12.0 vs +11.8，且学习层中还有 5.1 pp 来自换了 harness 测试）。"Evolving to Execute" 比 "Learning to Act" 更站得住；而"协同"（超加性）并未出现，反而是次加性。

### 7.4 图表实测（主控渲染 main.pdf 后实看）

| 项 | 实测 | 问题 |
|---|---|---|
| Fig.1 teaser | 生成式示意图，底部标 "Conceptual illustration" | 承担核心机制论证，却无真实 trace 出处；审稿人可问"这是真机还是渲染" |
| Fig.2 framework | 示意画，非系统截图 | 未画出 tool API / 可写范围，无法支撑"自动"主张 |
| **Fig.3 evidence chain** | 四联图置于单栏，印刷字号约 **4–5 pt** | **代码编辑框在纸面上不可读**，而这正是"改动粒度"的唯一证据（其内容是 `pre_grasp_settle = 5`） |
| Fig.4 | 左仿真右真机，仿真机械臂与真机外观/夹爪不同 | 仿真本体是否 Piper 未交代（待核实）；"sim-to-real" 对比需说明 |
| Fig.5 | 8 格小图，单格约 40×40 pt | 只能看"有东西在动"，不能判成功 |
| Table 1 | 可读 | **未标 seed**；RFT 行是 seed 1 |
| 排版 | 正文 8 页（含 LLM statement），参考文献 p8–10；补充 17 页 | 合规；p7 底部约 25% 空白，float 堆积 |
| 编译 | 0 overfull hbox，无 undefined ref | 干净 |

### 7.5 引用与关键词缺口（grep 确认）

- `main.bib` 中**没有** Qwen3.5-4B、GPT-6 Astra、Piper、SAM3 的任何条目；四个支撑全篇的系统组件首次出现均无引用。
- `sections/` 全目录 grep：`prompt` = **0**、`McNemar` = **0**、`p-value` = **0**、`significan` = **0**；`confidence interval` 仅出现在三处"这不是 CI"的声明里。
- `LLM` 只出现在 LLM Usage Statement 标题（main.tex:26），该声明只覆盖写作/LaTeX/绘图，不覆盖核心方法。

---

## 8. 合成 CVPR 意见

### 8.1 一句话总结
作者提出 TERM：把策略可见的工具接口与执行该接口的 harness 代码解耦，交替执行"冻结学生、用执行轨迹的局部失败证据改写 harness"与"冻结 harness、用可归因的验证轨迹做拒绝采样微调"，并在 450 个仿真场景与 24 个真机布局上，用 H₀ 复原 + 等数据 + 等预算的交叉设计，把执行增益、数据增益与权重保留增益分开报告（7.33→33.33→45.33→57.11%；真机 25.00→45.83%）。

### 8.2 论文类型判定
**B（归因）+ D（评测协议）为主，A（能力）为包装，C（机理）只有故事。**
- B/D 的证据成立且质量高（Eq.2、Table 1/S2/S3/S12/S13）。
- A 不成立：无同接口外部 baseline，且 57.11% 低于 teacher 69.11%。
- C 不成立：Fig.1 是 conceptual illustration，Table S5 未测 pose refresh。
- 两类主张（A/B）的表格分开了，证据强度没分开——这是本文最根本的结构问题。

### 8.3 Strengths（5 条）
1. **交叉归因设计**（Table 1, S3）：H₀ 复原 + 等数据 160 + 等 quota + 等更新 + 3 paired seeds，把"执行层改进"与"权重层保留"分开；这是本文真正可发表的贡献。
2. **A(τ) 归因判据**（Eq.2, §3.5）：明确"executor 内部替换不能算作学生的决策"，并保留 emitted call 作为监督目标；对 RFT/self-training 一族是可复用判据。
3. **verifier 审核 + 威胁模型**（S12, S13）：800 predicate cases 的独立审核（FP 1–5%、FN 3–5%、unknown 单列），以及 writable-evaluator 的 24.00 pp report–audit gap，是本领域少见的诚实测量。
4. **溯源纪律**（App. A/K）：五项一致记录 + byte-for-byte 比对 + GPU UUID + 31 帧 hold 重数，配对叙事里最容易被糊过去的一环做到了。
5. **可复算性与负结果**：主控逐格复算全部表格通过；附录保留 C13/C14/C18/C19、0.5 mm 门限"未校准"、C05/C06 成功而 C07 失败等不利证据。**这是本文最像资深团队的部分，也是它值得被救的原因。**

### 8.4 Weaknesses

#### FATAL

**F1｜主指标是作者自己证明会误判的 checker，headline 是上界且偏差方向不明**
- 问题：摘要 57.11% = native checker；同一 450 场景 full-verifier 239/450 = 53.11%，eligible 217/450 = 48.22%。C20 记录 native 在苹果掉到桌下（0.0646 m）时判 pass；C07 记录 hold 只过 2/31 仍报 success。18 次 native pass 未过 full verification。全文无 mm/deg 容差、无帧率→秒数、无 per-task 谓词表。
- **审稿人措辞**："Your headline metric is the one your own appendix shows to be unsound. Report the full-verifier rate as primary, and state how many of the 257 are C20-like false passes."
- 需补：per-task 谓词表（关系 + 容差 + hold 时长 + on-table/workspace + 顺序项）；用补全谓词重算 450 条日志；三层判据并列；native vs full 的 2×2。
- **Rebuttal**：可解（离线重算），但若 release/settle 类编辑更易把物体推出桌面，偏差会系统性偏袒 Full，可能改结论方向。

**F2｜"自动进化"不可核验：生成器四要素全缺，H⋆ 无 diff，唯一可见改动是"5 步 settling"**
- 问题：全文无生成器身份（模型/prompt/解码）、无改动粒度、无可写范围、无非法改动拒绝日志；H⋆ 相对 H₀ 的 diff 从未给出；C01 唯一生效改动是两次 5 步等待，Fig.3 的编辑框写 `pre_grasp_settle = 5`；C02/C03 来自 NoReason_s2 消融臂。合起来 H⋆ ≈ {settle, release timing, orientation, stall abort, IK retry}——标准防御性启发式。缺"H₀ + 全局固定 settle(K)"与"仅 executor retry"两个最小对照。
- **审稿人措辞**："As written, 'tool evolution' and 'an engineer adding settle/abort/retry patches' are observationally equivalent. The missing control is trivial to state and was not run."
- 需补：生成器身份/prompt/白名单/拒绝日志；H⋆ 完整 diff；24 提案逐条 accept/reject；全局 settle(K) 与 executor-retry 对照；handwritten vs generated 计数。
- **Rebuttal**：部分。diff 与日志可补；两个最小对照是新实验但很便宜。若全局 settle 就拿到大部分收益，本文内核不成立。

**F3｜核心归因没有统计，且在最不利但合法的配对分配下不显著**
- 问题：0 p 值、0 CI、0 McNemar；RFT-Evo vs RFT-H0 只有净 +32，无 W/L；Full vs RFT-Evo 连净数都没有；OOD 与 ablation 全无不一致对；主表单 seed 未标；3 seeds 共享同一 450 场景，只复现优化噪声。包络：p ∈ [4.7×10⁻¹⁰, 0.101]。
- **审稿人措辞**："This is not a request for more experiments; it is a request to report numbers you already hold."
- 需补：每对比 (a,b,c,d) + exact McNemar + 配对风险差 CI（任务簇 bootstrap/混合效应）；三 seed 各给；OOD/ablation 同样；Table 1 标 seed。
- **Rebuttal**：可解（补报日志，一页纸）。

**F4｜真机 24 次（每任务 6）撑不起比较性主张**
- 问题：11/24 vs 6/24，6 wins/1 loss，p=0.125，95% CI [27.9, 64.9]（宽 37 pp）；每任务 3/6 的 CI 宽 62.5 pp；无失败模式分类、无相机型号/控制频率/夹爪型号/标定流程/reset 指纹；3/4 个 physical task 是 source task。摘要仍写成对等结果。
- **审稿人措辞**："Twenty-four paired attempts with six wins and one loss give an exact McNemar p of 0.125; each per-task cell is 3/6 with a 95% interval 76 points wide. This supports 'it runs on hardware', not 'the complete system is better'."
- 需补：改措辞为 feasibility（11/24 vs 6/24, p=0.13），给 CI 与失败模式表；扩到 ~50 layouts/条件；补硬件/标定/频率/夹爪/reset 指纹。
- **Rebuttal**：措辞可解；统计功效不可解（需新实验）。

**F5｜附录在用无作用域的否定句否认正文，且唯一的 command-level 证据链不满足自己的 eligibility**
- 问题：`appendix:253` 声称没有 equal-budget/equal-data/verifier-audit/OOD/external/physical 实验，正文恰恰报告了；`:168` 说 "The earlier search did not establish the complete tool-to-student improvement chain"；Fig.3 的记录 training_eligible=false、帧-命令对齐 "not independently established"（`:206`），却在正文写 "link the change to an observed task completion"。
- **审稿人措辞**："A reader who opens the appendix first will conclude the paper did not run the experiments the main text reports. Which document am I supposed to believe?"
- 需补：§4 加"证据地图"；否定句加作用域；C02/C03 改名 Hist-Full_s2；Fig.3 换 eligible trace + frame→command 对齐表，或降级为示意。
- **Rebuttal**：可解（纯改稿），但必须改，且是审稿人第一眼会看到的。

#### MAJOR

**M1｜无同能力外部 baseline，且系统低于自己的 teacher**
69.11% vs 57.11% 并排写在引言；Astra 是否同 H₀/同 call 预算/同 observation 权限未说明，appendix:65 用虚拟语气 "would require"；"compact" 未量化（无 Astra 参数量/延迟/显存/成本）；π0/OpenVLA/RT-2 一个没跑；Guava 143/450→124/450 只在附录且变差。→ 需 Astra@H₀ 预算对齐、更大 student、总成本 Pareto，或明确 attribution-only。

**M2｜OOD 缺 RFT-H0；7/15 任务族是蒸馏来源；"held-out tasks" 措辞错误**
Full 在 7 个来源族 71.43%，8 个非来源族 44.58%（SFT 48.57% vs 20.00%）；Table 4 无 RFT-H0，数据源主张在 shift 下未检验；§4.4 的 "both policies" 恰好绕开 π_orig；"unseen object" 相对示范/搜索/预训练三者未区分。→ 需 7/8 分列进主表、OOD 加 RFT-H0、改 Fig.2 图注、给对象清单与预训练暴露声明。

**M3｜数据卫生：27 rejected + 90 needs-review 未受 gate 约束**
200 approved / 724 unreviewed / 90 needs-review / 27 rejected，标签"not uniformly enforced as a training gate"，摘要仍写 1,041；1,041 是 records 不是独立 episode；§A 的 disjoint 列表不含 1,041 条示范，demo/test 交集未声明。→ 需剔除 rejected 后重训 SFT、demo/test scene ID 交集、per-batch 清单。

**M4｜没有排除更简单做法**
只有 160 vs 160，无 320/640 剂量点（evolved 有 520、原始 400）；无 Astra+H⋆；无"全局固定 settle(K)"；无"策略层 retry"；无 filtered-SFT。→ 至少加 320/640 曲线与全局 settle 对照（都是现有池/低成本）。

**M5｜成本只算采集，不算制造采集能力**
Table 2 只给 collection 65/68 GPU-h；search 未计价；Table 3 的 Comp./Long./Real. 隐含 ≥1,440 次 OOD + ~240 次物理未计入；appendix:157 自认 "Generator tokens … must accompany final compute accounting" 却未给。→ 需 search/RFT 总 GPU-h/token、全部 episode 数、总成本 vs Astra。

**M6｜交互效应与"共优化"闭环**
harness 增益 12.00→6.67（DiD −5.33）；RFT-H0 < Tools；缺 (π_orig, H⋆) 一格；§3.5 说"可反复采集"，实际只跑固定 160 条切 54/53/53，第二轮从未发生。→ 需补第五格、讨论次加性、把"co-optimization"改为 alternating 或补一轮闭环。

**M7｜术语、符号与名字不可映射**
co-optimization vs alternating；tool vs harness；π_s / π_orig / π_⋆ / π_final / π_θ 混用；RFT-stage1 / Full_s2 / NoReason_s2 / ckpt99 / H2–H4；"real" 实为仿真 seed；C02 "Full" 是 Full_s2。→ 需一张 notation/condition 对照表 + 全篇统一。

**M8｜覆盖面与局限**
15 任务中 9 个 pick-and-place，无 insertion/assembly/deformable/pouring/bimanual；"long horizon" 是序列长度不是长程结构；主文无 Limitations。→ 需明确 scope 或补一类接触模式；把 App. 的 Interpretation Boundaries 提到主文。

#### MINOR
Table 1/3/4 缺 seed 与分母；"No RFT" 与 "Tools" 同值未注明；yield 33.33/43.33 与 SR 33.33/43.33 数值重合易误读；Rev. order 蒸馏回归（76.67→63.33）未讨论；RFT-Evo 在 Red items 低于 RFT-H0；Fig.3 印刷不可读；Fig.4 仿真/真机本体不同；Fig.5 无 outcome 标注；Qwen/Piper/SAM3/GPT-6 无引用；checkpoint 99 / 17 batches 无解释；物理分母（SR 24 vs 时间含 calibration）不一致；无代码/H⋆/数据发布；LLM 声明粒度不足。

### 8.5 Questions to the authors（8 条，均可用现有数据回答）
1. 请给 RFT-H0→RFT-Evo 与 Full vs RFT-Evo 在 450 场景上的 W/L，以及三个 seed、四个 OOD split 各自的 W/L 与 exact McNemar p。
2. 请确认 7 个来源族 vs 8 个非来源族的分解（Full 150/210=71.43% vs 107/240=44.58%），并说明 Fig.2 "held-out tasks" 的措辞。
3. 31 帧的帧率与墙钟秒数？哪个判据层要求 31/31？各任务的空间容差（mm/deg）？C20 的 on-table 约束补上后，257 里有多少会掉？
4. native 257 vs full 239：18 个 native-only pass 的分布？C07 在 hold 2/31 时报 success 的原因？
5. 生成器是什么模型、什么 prompt？改动粒度？可写范围如何强制？非法改动如何拒？24 提案中 invalid/duplicate 各几次？H⋆ 的 diff 能否公开？
6. 160 条如何从 400/520 中抽？去重规则？为什么不做 320/640？被丢弃记录的任务内分布是否与保留集一致？
7. 1,041 条示范与 450 test 的 scene 交集？剔除 27 rejected 后重训 SFT，33.33% 会变多少？
8. Astra 的 311/450 是否在同 call 预算、同 H₀、同 observation 权限下测得？其参数量/延迟/成本？257 个 Full successes 里多少 C20 类 false pass？

### 8.6 最易被攻击的 5 句原文

| # | 原文（位置） | 攻击点 | 更稳的写法 |
|---|---|---|---|
| 1 | "It is the primary metric throughout the stage comparisons."（§4.1） | 自家 C20 证明它会在苹果掉到桌下时判过 | "Native SR is a criterion-relative upper bound; full-verifier (53.11%) and eligible (48.22%) are co-primary." |
| 2 | "The final system is evaluated on held-out tasks and a physical Piper robot"（Fig.2, method.tex:21） | 7/15 任务族是蒸馏来源 | "held-out scenes from the same 15 task families, seven of which also supplied demonstrations" |
| 3 | "the complete system reaches 45.83% across 24 layouts … compared with 25.00%"（abstract） | 11/24 vs 6/24，6W/1L，p=0.125，CI 宽 37 pp | "11/24 vs 6/24 (6 recovered, 1 lost; exact McNemar p=0.13), a feasibility demonstration" |
| 4 | "a policy–tool co-optimization framework"（abstract） | 实际是交替冻结，且只跑一轮半 | "an alternating (block-coordinate) procedure" |
| 5 | appendix:253 的无作用域否定句 | 只读附录会认为这些实验都没做 | "The twenty-case retrospective collection is a qualitative audit set; the equal-budget, equal-data, verifier-audit, OOD, external, and physical evidence is reported in Sections 4–5." |

备选：`"The earlier search did not establish the complete tool-to-student improvement chain."`（appendix:168）；`"only a strict improvement replaces the incumbent."`（abstract，非 scene-wise 单调）。

### 8.7 评分

| 项 | 取值 |
|---|---|
| 技术质量 | **4** / 10 |
| 新颖性 | **4** / 10 |
| 实验充分性 | **4** / 10 |
| 写作清晰度 | **4** / 10 |
| 总体推荐 | **4** / 10（CVPR：4 = reject，5 = borderline，6 = weak accept） |
| 置信度 | **4** / 5 |

评分理由：B/D 的设计与记账明显高于均值（故技术质量不取 3），但 A 类无外部对照、B 类无统计、C 类无 trace；新颖性的真实 delta 是"归因协议 + A(τ) 判据"，骨架（alternating harness search + RFT）与 WHALE 同构；写作单句质量高，但全篇密度过高且附录自相矛盾。

### 8.8 给 AC 的一段话
这篇论文最值得接受的一点，是它用 H₀ 复原 + 等数据 + 等预算把"执行层改进"与"权重层保留"拆开，并配了带独立审核与可写性攻击对照的 verifier——这套记账法与 A(τ) 判据值得社区借用。最致命的缺口是：headline 用的是作者自己证明会误判的 native checker，核心数据源对比只有净 +32 而无一套统计，真机只有 24 次，且生成器身份与 H⋆ diff 全程缺席，使"自动工具进化"与"加几个标准启发式"在证据上不可区分。我不建议按现状接受（4 = reject）；但绝大部分缺口可用作者已有日志补齐，补齐后这是一篇合格的 borderline-accept（6）。

### 8.9 若被拒，最可能的拒稿理由排行
1. **headline 指标被自家反例证伪** → 换 full-verifier 为主、补谓词表与 C20 类计数。
2. **"自动"不可核验（生成器 + H⋆ diff 缺失）** → 披露生成器/prompt/白名单/日志 + 完整 diff；若含人工，改 claim 为 human-in-the-loop。
3. **核心归因无统计** → 补 W/L + McNemar + 簇级 CI。
4. **真机 24 次** → 降级为 feasibility，或扩到 ~50/条件。
5. **附录否认正文 + Fig.3 证据链断裂** → 证据地图 + 作用域 + 换 eligible trace。
6. **未排除更简单做法（teacher 69.11%、更多数据、全局 settle）** → 加 Astra+H⋆、320/640、固定 settle 对照。
7. **OOD 缺 RFT-H0 + 7/15 任务重叠 + "held-out tasks"** → 补列、拆分、改图注。

---

## 9. 20 问逐条可答性

| # | 问题 | 状态 | 依据 / 缺什么 |
|---|---|---|---|
| 1 | 每任务 episode 数 / 每条件 | ✅ | 30/task×15=450；真机 6 layout/task×4；120 attempts/arm |
| 2 | 成功判据的保持时间与容差 | ❌ | 只有 "31 post-terminal frames"；无帧率→秒数；无 mm/deg |
| 3 | 失败/超时/无效输出/接管如何计入分母 | ⚠️ | unknown/failed 留分母、接管算失败；timeout/invalid/init 未定义 |
| 4 | held-out 相对哪份数据 | ⚠️ | 场景级 disjoint；未区分示范/搜索/预训练；7/15 任务族重叠 |
| 5 | baseline 规模/调用/调参预算是否相同 | ⚠️ | 内部四臂同 4.54B/同 call 预算；Astra 预算与调参预算无 |
| 6 | 有无同能力 flat/fixed 对照 | ✅ | SFT/Tools/RFT-H0/No RFT/handwritten/random/restart/binary/error-text |
| 7 | 外部 baseline 是否真跑 | ❌ | 只有 teacher 69.11%（无协议）与附录 Guava（变差）；π0/OpenVLA/RT-2 未跑 |
| 8 | 主表单/多 seed，方差 | ✅ | 主表 seed 1（未标）；数据源 3 seeds（+32/+31/+31） |
| 9 | 配对检验与不一致对数 | ❌ | 0 McNemar、0 p 值；核心对比只有净 +32 |
| 10 | 共享前缀成功是否从分母去掉 | ❌ | 无 prefix/branch 记账（search 候选共享初始状态也未计数） |
| 11 | 真机每条件次数/谁评分/是否盲评 | ⚠️ | 6 layouts；视频评审盲于条件；无评审人数与一致性 |
| 12 | 真机失败模式与占比 | ❌ | 只有 15 次接管/6 次 unknown；76 次失败无分类 |
| 13 | 训练数据与评测是否重叠 | ⚠️ | 声称 scene 级 disjoint 但未含示范；7/15 任务族重叠；无 manifest/hash |
| 14 | 搜索/进化的算力是否计入总成本 | ❌ | 只有 collection 65/68 GPU-h；search/RFT 未计价；作者自认需补 |
| 15 | 生成器是谁/粒度/非法改动如何拒 | ❌ | 四要素全缺；只有 "The generator is fixed across search arms" |
| 16 | 更简单做法的对照 | ⚠️ | 有 binary/error-text/restart/random/handwritten；无更多数据/更强模型/全局 settle/filtered-SFT |
| 17 | 定性图每帧是否同一初始状态 | ⚠️ | paired case 五项一致 + byte-for-byte；Fig.3 对齐 "not independently established"；Fig.4/5 未声明 |
| 18 | 失败案例是否出现在图里 | ⚠️ | 附录有 C14/C19/C20；主文 5 张图全是成功/对比帧 |
| 19 | 结论每个数字能否在表中找到 | ⚠️ | 主表数字全部可追溯（主控已复算）；teacher 69.11% 无对应表 |
| 20 | 最苛刻的 Reviewer 2 会用哪句否掉 | — | 见下 |

**最可能被用来否掉的一句（主控拟）**：
> "The paper reports a 57.11% task-success rate using a checker that its own supplement shows can pass a task whose object has fallen off the table, reports a +7.11-point data-source gain without a single discordant pair, and supports its system-level claim with 24 physical attempts — this is a carefully audited evaluation protocol in search of a method, not a method paper."

计数：**3 问可答、8 问部分可答、8 问不可答（另有 1 问非数据问题）**。不可答的 8 问中，2、9、10、12、14、15 属"未报告/未采集"，7 属"未跑"，4 属"定义未区分"。

---

## 10. 修改优先级

### P0 —— 投稿/ rebuttal 前必须做（不需要新实验，1–3 天）

| # | 动作 | 直接解决 |
|---|---|---|
| 1 | **换主指标**：以 full-verifier SR（53.11%）为主、native（57.11%）与 eligible（48.22%）并列；补 per-task 谓词表（关系 + 容差 + hold 秒数 + on-table/workspace） | F1、M1、R1 F1、R3 F3 |
| 2 | **补统计**：每个对比给 W/L + exact McNemar + 任务簇 bootstrap CI；Table 1 标 seed；三 seed 各给 | F3、R1 F2、R3 M2 |
| 3 | **改附录作用域**：§4 加"证据地图"；`:253` 与 `:168` 改写成"这 20 个案例不提供该证据，证据在 §4"；C02/C03 改名 Hist-Full_s2 | F5、R3 F1 |
| 4 | **披露生成器**：模型/版本/prompt/粒度/可写白名单/拒绝日志；给 H⋆ 完整 diff 与 24 提案 accept/reject 表 | F2、R2 F1/F2 |
| 5 | **Fig.2 图注改 held-out scenes**；主表加 7/8 任务族分列（71.43% vs 44.58%） | M2、R1 M5 |
| 6 | **真机降级**：写成 11/24 vs 6/24（p=0.13）的 feasibility；补 CI 与硬件/标定/频率/夹爪表 | F4、R1 M4 |
| 7 | **Fig.3 处理**：换 training-eligible 的 trace + frame→command 对齐表，或降级为示意并删 "link"；同时把图放大/拆成两栏 | F5、R3 F2 |

### P1 —— 二到四周（少量新实验，成本可控）

| # | 动作 | 直接解决 |
|---|---|---|
| 8 | OOD 加 RFT-H0 一行（480 episodes） | M2、R2 F3b |
| 9 | 补 (π_orig, H⋆) 一格（450 episodes，纯评测） | M6、R1 M2 |
| 10 | 加"**H₀ + 全局固定 settle(K)**"与"仅 executor retry"两个最小对照 | F2、R2 F2 |
| 11 | 加 **320/640 记录剂量曲线**（现有池够） | M4、R1 M3 |
| 12 | 剔除 27 rejected + 90 needs-review 后重训 SFT | M3、R2 M4 |
| 13 | 真机扩到 ~50 layouts/条件，或明确写 feasibility 并删比较性措辞 | F4 |
| 14 | 成本总表：search/RFT token + GPU-h + 全部 episode 数 | M5、R3 M6 |

### P2 —— 写作与呈现（可与 P0 并行）

15. 一张 notation/condition 对照表，统一 tool vs harness、π_s/π_orig/π_⋆、RFT-stage1/Full_s2；"co-optimization" 改 "alternating" 或补联合目标；"real case" → "recorded case"。
16. 给 Qwen3.5-4B、GPT-6 Astra、Piper、SAM3 补引用与版本；`checkpoint 99`、`17 batches` 给出含义。
17. 主文加 Limitations（把 App. 的 Interpretation Boundaries 提上来）；补 coverage 说明（9 pick-place，无 insertion/deformable）。
18. 删除或降级 mechanism pilot（n=8）与 complex pilot（1/0）；Fig.5 标 outcome；Fig.1 保持 "Conceptual illustration" 并在正文说明它只 motivate、不证明。
19. LLM 声明细化到图号与"是否用于生成 harness 代码"。

### 两条可选的救稿路线

**路线 A（保方法论文，风险高、上限 6）**：做完 P0 + P1 的 8/9/10/11，把"自动工具进化"的证据补齐。核心赌注是"全局固定 settle 拿不到大部分收益"——若拿到了，方法内核不成立。

**路线 B（改定位为 B+D 论文，风险低、上限 6–7）**：标题与摘要改为"如何归因 harness evolution 的收益"，删掉 capability 措辞，主指标换 full-verifier，真机降为 feasibility，把 OOD/统计/证据地图补齐。**主控建议优先考虑 B**：本文最强的部分（A(τ)、三层判据、H₀ 复原、verifier 审核）本来就是协议贡献，而方法侧的证据链目前补不齐。

---

## 11. 局限声明

- 本报告是**作者委托的投稿前自审**，不是 CVPR 编辑部或 AC 的决定，也不代表任何真实审稿人。
- 三位 Agent 只能读 `.tex` 与图注；§7.4 的图像判断由主控渲染 `main.pdf` 后补做，仅覆盖主图，未逐像素核验补充材料中的 20 张附图。
- GPT-6 Astra、Qwen3.5-4B、checkpoint 99、SAM3 版本等规格无法在本地核实，相关处标「待核实」；未做外部文献检索，未判断任何引用是否真实存在。
- 表中所有复算基于论文自身数字；若论文数字本身来自错误日志，复算无法发现。
- 未修改论文任何文件；`review_paper/` 下仅新增编译产物（`main.pdf`、`supplement.pdf`）与临时分析脚本（已清理）。

---

*报告生成：2026-11-16 · 3 个独立审稿 Agent + 主控复算 · 共 23 张表、5 张主图、10 页正文、17 页补充材料*





