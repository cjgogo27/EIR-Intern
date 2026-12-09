# 理想版 v3 编辑说明

## 本次修改
- 截图中的引言长段改成一句：Experiments show that harness evolution improves execution and provides training data whose benefits persist when the student returns to the original tools.
- 移除 Method 末尾的 Concrete search and training protocol. 大段配置。正文保留当前亲本、累积失败记忆、可编辑范围和接受规则；六轮、槽位、配额、LoRA与种子细节放补充 A。
- 删除 equal-collection / paired-seed 两联图。正文数据效用部分保留一段关键结果，不逐个画种子。产率详细表移至补充 A，三种子数字留补充 C。
- 补充 A 明确两种工具、七种任务、尝试次数/任务混合/训练样本数各自的匹配含义，以及不等同于相同 GPU 时长。
- Related Work 在行为迁移段加一句 Guava，使用作者项目页 BibTeX 与 arXiv v3 标题，不扩大为单独章节。
- 插入用户提供的 framework 原文件，未改图像；理想版初始学生记号统一为 π₀。
- 结果数值未改；原始版本 main.tex / supplement.tex 及其 PDF 保留上一版。

## 参考论文如何影响写法
1. DemoFunGrasp：沿“问题定义—关键模块—执行/迁移”展开 Method，实验按待验证能力组织。借鉴模块顺序与段落职责，没有复用原文句子。CVPR正式PDF抓取受限，已核对官方项目页和 arXiv 全文：https://arxiv.org/html/2512.13380v1 。
2. Continual Learning for 6-DoF Grasp Synthesis：主文说明 proposal / scoring / operation 如何衔接，配置与实现细节进入附录。对应本稿保留生成—执行—验证—更新机制，将轮数、预算与优化器配置移走。https://arxiv.org/html/2610.01301v1 。
3. Active Generative Simulation：先定义优化对象与目标，再说明实现目标的模块；实验将有效性、机制和迁移分开。对应本稿区分工具收益、数据效用和泛化，避免把正文写成调度协议。https://arxiv.org/html/2610.19479v1 。

## 段落角色 / 反向提纲
- Introduction：操作瓶颈 → 分阶段优化动机 → 三阶段机制 → 贡献 → 一句结果总结。
- Method：系统接口 → 行为蒸馏目标 → 固定谓词与递归工具修改 → 基于合格自采样的学生更新。
- Experiments：设置与初始学生 → 工具/权重收益分离 → 工具搜索对照 → 等量数据效用 → 消融/审计 → 泛化 → 真机。
- Supplement A：复现实验配置、collection budget定义和完整统计；C：训练种子明细。

## Claim–evidence map
- 工具改善执行：450场固定学生比较与预算匹配搜索表；状态：理想假设，非实测。
- 进化工具产生更有训练价值的数据：等量160条、同起点、恢复H₀后266/450 vs219/450，三个配对种子；状态：理想假设。
- 跨任务和真机有效：四格OOD与Piper五组比较；状态：理想假设。
- Guava使用共享接口蒸馏小模型：作者项目页和arXiv v3；状态：已核对文献事实。

## 五项自审
- 贡献：未把常规SFT或Guava已有共享harness蒸馏当成新算法；新主张仍需实际结果。
- 写作：删除引言重复数字与正文配置长段，保持一段一个信息中心。
- 实验：未删除等量数据、撤工具测试或paired-unit说明；只移动明细和取消冗余图。
- 完整性：理想结果保持红色和前置声明，图像与文中符号统一；真实Piper画面仍待提供。
- 方法：正文仍能识别亲本、历史反馈、候选执行与接受规则；用户framework尚需显示生成器和累积记忆。

## 编辑工具与引文核验
本次使用 research-paper-writing、citation-management 和 PDF 排版核验流程。arXiv API 抽取返回429，改从作者项目页提取原始BibTeX并与arXiv v3/作者主页交叉核对。Guava按作者当前项目页的预印本条目引用，未推测卷页。文献核验工具的来源记在此软件说明，不作为机器人方法贡献或正文Related Work：Timothy Kassis, Vinayak Agarwal, Yuhuan He, Darshil Patel, Aubrey M. Brueckner. Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents (2026), https://doi.org/10.48550/arXiv.2609.00065 。
