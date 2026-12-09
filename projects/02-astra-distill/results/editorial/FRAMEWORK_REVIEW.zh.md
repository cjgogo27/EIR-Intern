# 用户 framework 图评估

结论：可以先作为 Figure 1。三阶段、固定 verifier、固定学生/工具的交替关系和最终独立评测，与当前方法主线相符。已经原样复制插入，没有修改 PNG。

优先修改：
1. 补充明确的 Candidate generator（LLM）和 Development memory / incumbent。现图只有 Candidate edit 框，无法直接看出如何根据历史反馈递归改进。
2. 可编辑范围与正文对齐。approach/release/settle 只像三个低层控制参数；至少概括 Reference binding / Observation & recovery / Motion tools，避免让读者误以为不处理指代和观察策略。
3. 简化文字并放大最终印刷字号。4400×2240 PNG像素足够，但双栏缩放后内部说明仍偏密；像素多不能弥补字体小。建议删减底部重复示意或把评测区压成一条简洁输出，重画为矢量PDF/SVG。

次要修改：
4. RFT过滤框强调 Verified + complete student traces，避免“Keep successes”被读成所有终点成功轨迹都可直接训练。模型发出的调用与执行器内部改写要可区分。
5. 顶部(a)(b)(c)与底部3/4不是同一编号体系，建议底部统一为 Evaluation 标签；图中 H* 与正文 H⋆ 风格统一。
6. 底部 tool-transfer control 可补 initial/final policy × H₀/H⋆ 四格，突出正文归因方法；不需要把各组预算写进框架图。
7. 开发/选择/终评边界可以用一条明确分隔或三标签表达。已有“no test feedback”方向正确，不必再增加一圈复杂箭头。

不需要改动：保留初始蒸馏、固定评价器、same-start comparison、冻结工具再RFT和Piper感知接口。示意机器人并非实验照片，当前作为方法示意图可用；不拿它作为真机结果证据。
