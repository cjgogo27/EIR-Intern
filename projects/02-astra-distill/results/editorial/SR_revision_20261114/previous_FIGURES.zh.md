# v5更新

本次不限制页数。正文加入真实工具对照、RGB-D到执行证据链、跨轮修复/退化、64轮局部结果时间线、初始SFT与时间保持检查。补充新增L节完整20组案例索引和控制/负例。下方为v4历史安排；最新以TeX和editorial/CASE_COVERAGE_v5.zh.md为准。

# 已绘制的分析图与待补证据

| PDF 文件（analysis_figures/） | 放置 | 内容 |
|---|---|---|
| actual_tasks | 原始正文 | 15任务 Base / Initial SFT 历史原生成功率 |
| actual_source | 原始正文 | 源任务配对成功率与相对动作/调用/时间成本 |
| actual_pilots | 原始正文 | 机制零增益与复杂任务局部增益，明确不同样本单位 |
| ideal_search | 理想正文 | 递归/重新生成，3搜索种子中位数与极差 |
| ideal_ood | 理想正文 | 四种新条件下模型×工具交叉对照 |
| ideal_real | 理想补充 | 四个真机任务、五条件、每任务6布局 |
| ideal_audit | 理想补充 | 消融及内部评分/独立审计差异 |

用户提供的 framework_user_v3.png 已插入理想正文；修改建议见 editorial/FRAMEWORK_REVIEW.zh.md。

所有分析图由 plot_results.py 和 plot_data/*.json 生成，PDF 为矢量并嵌入字体；PNG 只供预览。理想图保留红色和独立假设标记。没有从这些汇总数字捏造逐场记录、视频、标准误或显著性。

仍需真实素材：RGB-D/动作/谓词对应证据、Piper设置与四任务完整动作序列和失败例；补充的源任务到OOD迁移匹配案例。图框已标明内容，不使用生成的机器人照片冒充试验。

新增实际存档图：figures/paired_success_cases.pdf 放理想正文；initial_rgbd.pdf与ordering_counterexample.pdf放补充K。其黑色图注区分实际原生记录与红色理想数字。盲审参考标签、混淆计数、真机序列仍缺；没有用挑选的成功图填造它们。
