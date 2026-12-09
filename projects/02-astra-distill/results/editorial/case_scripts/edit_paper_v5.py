from pathlib import Path
import json,re,shutil
R=Path('E:/CVPR/cvpr2027_comparison_v5_20261108');P=R/'paper';O=R/'case_library/deliverable'
p=P/'ideal/sec/experiments.tex';t=p.read_text(encoding='utf-8')
start=t.index('\\begin{figure*}[t]\n\\centering\n\\includegraphics[width=\\linewidth]{figures/paired_success_cases.pdf}')
end=t.index('\\subsection{Verifier Reliability and Interpretation}',start)
t=t[:start]+r'''\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/paired_ablation.pdf}
\caption{Actual archived tool contrasts (C01--C03), using the fixed student and matched initial files. Rows are shell game, can placement, and reverse stacking; columns are H0, Full\_s2, and NoReason\_s2. The shell scene is recovered by both search conditions, whereas only NoReason recovers the can and stacking scenes. Labels are native outcomes, not comprehensive compliance judgments. These selected cases illustrate intervention effects and counterexamples; they do not support the red aggregate comparison or establish a reasoning-ablation advantage. Panels are last recorded model observations, with later hold checks in the logs.}
\label{fig:verification}
\end{figure*}

\paragraph{Archived execution evidence.}
Figure~\ref{fig:verification} retains both favorable and unfavorable contrasts. C01 records three five-step pre-grasp waits in Full\_s2. In C02, NoReason records a three-step wait and three stall aborts; in C03, it records seven stall aborts and two rejected IK retries. The rejection of an attempted retry is not a successful recovery. Later model calls also differ, so these rollouts expose a combined harness intervention rather than identify the causal effect of one hook. All five initial contract/state files match within each scene. The historical condition names are preserved and do not identify the hypothetical study above.

''' +t[end:]
t+=r'''
\subsection{Archived Mechanism Case Studies}
\label{sec:archivedcases}
We assembled twenty retrospective scene groups comprising 65 physical simulation executions. Each group includes unchanged observation images, an initial depth map, emitted calls, runtime events, predicate records, and source hashes. These archives explain what changed in individual executions; they are not an additional test set, and their selected success fraction is not an estimator. Supplementary Section L catalogs all twenty groups and marks comparisons for which no corresponding empirical evidence was located.

\paragraph{A later proposal can repair a failure without making every round better.}
In the Full\_s2 development chain, C05 and C06 fail at round 1, succeed at round 2, and fail again at round 3 (Fig.~\ref{fig:archivedrounds}). The round-2 program requests five pre-grasp settling steps and grasp-specific offsets; the trace for C05 confirms two settling events, while subsequent model calls diverge. Actions decrease from 25 to 14 in C05 and from 25 to 18 in C06. The historical whole-development-set selection accepts round 2 and rejects round 3. However, C07 loses an earlier sorting success at round 2, showing that acceptance does not imply scene-wise dominance. Legacy development selection also reused results across GPU assignments; the exact state files agree, but this is not a controlled replay isolating one parameter. These observations support a concrete repair-and-selection example, not monotonically improving capability.

\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/search_rounds.pdf}
\caption{Actual proposal history in one development lineage. Rows are C05 (shell 892001), C06 (shell 892002), and C07 (sorting 891002); columns show the initial observation and the last observations under rounds 1--3. Round 2 recovers two shell scenes but loses sorting; round 3 regresses and is rejected by the historical selection rule. The sorting round-3 native-success flag disagrees with the process verdict (Fig.~\ref{fig:archivedhold}). Candidate rounds are not independent search replications. Matching initial files do not remove the legacy cross-GPU execution caveat.}
\label{fig:archivedrounds}
\end{figure*}

\paragraph{Late local success must be distinguished from parent improvement.}
For RSI sorting scene 1402001 (C10), the first native-success candidate among all executed proposals is round 9, slot T0, after failures in the early rounds. The program enables orientation candidates and three pre-grasp settling steps; recorded events confirm that the intervention executes. At call 5, the original run returns a grasp failure, whereas round 9 returns a closed gripper but still reports \texttt{grasp\_confirmed=false}. The successful episode therefore cannot be reduced to interpreting one tool return as task completion: later releases and the endpoint/hold evidence are necessary. Rounds 23 and 34 also pass locally, but none of these candidates replaces the incumbent under the historical whole-set rule. Round 9 has a 2.711\,mm maximum contact increment elsewhere in D8, above the then-used 0.5\,mm threshold. This records why that run rejected the candidate; it does not validate that threshold as a physical safety criterion. Figure~\ref{fig:archivedrsi} shows every executed candidate for this scene, including subsequent failures. Separately, C12 finds identical recorded actions under rounds 2, 47, and 64 despite different source text. A new program file is not itself a new behavior.

\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/rsi_late_repair.pdf}
\caption{Actual RSI scene-level history (C10). Top: representative endpoints from H0 and selected rounds. Bottom: native outcomes of all executed candidates for the same scene across 64 rounds; unexecuted slots are absent, not counted as failures. The first local success occurs at round 9/T0, and later successes do not form a monotonic trajectory or imply promotion. This repeatedly used development scene provides a diagnostic history, not a generalization curve.}
\label{fig:archivedrsi}
\end{figure*}

\paragraph{Policy learning and runtime repair require different controls.}
C15 and C16 compare a base policy with the initial supervised student under the same H0 (Fig.~\ref{fig:archivedsft}). Both base episodes exhaust 25 actions and fail; the supervised student succeeds in 14 actions in each scene. These are initial-distillation examples, not evidence that evolved-tool data improves subsequent RFT. C18 and C19 provide the complementary external-data SFT contrast: Guava fine-tuning recovers one tray-removal scene but loses an apple-ordering scene. The complete associated fifteen-task evaluation decreases from 143/450 to 124/450 successes (48 gains and 67 losses), so the local gain cannot establish beneficial transfer overall. No equal-data, post-evolution RFT case or physical-robot case is inferred from these archives.

\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/initial_sft.pdf}
\caption{Actual initial-policy contrasts under unchanged H0: C15 (shell 872001) and C16 (shell 872002). Base fails in both scenes; the initially supervised student succeeds. Images are native observations, with exact selection indices supplied in the case manifest. These are two paired scene examples from one historical training condition, not two training-seed replications and not evolved-data RFT.}
\label{fig:archivedsft}
\end{figure*}

\paragraph{An endpoint flag can miss instability, and a stable predicate can still omit a requirement.}
C07 distinguishes the native result flag from the held-state trace: round 3 records native success, but only samples 14 and 16 of the 31-sample hold pass, and its final release check is false (Fig.~\ref{fig:archivedhold}). The process verdict is therefore failure. Conversely, C20 passes all 31 native hold samples while the apple has fallen below the table; the ordering predicate omits this workspace requirement. The two cases expose different limitations: repeated checking can reject a transient pass, but repetition cannot repair an incomplete predicate. Neither case supplies a blinded reference label or calibrated false-positive rate. The archive also includes an identity-control failure recovered by a handwritten multi-call demo (C13) and a stacking scene not recovered by expanded-interface automatic search (C14). These controls prevent interface capability from being confused with demonstrated search efficacy.

\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/temporal_audit.pdf}
\caption{Actual time-resolved audit of C07. Last model observations are shown above the 31 logged post-terminal native evaluations. Round 1 passes throughout, round 2 fails throughout, and round 3 passes only at indices 14 and 16 although its result file reports native success. Small vertical offsets separate overlapping traces; values remain binary. The final release check is false for round 3. These are repeated observations of three executions of one scene, not 93 independent trials. The separate off-table counterexample in Supplementary Section K shows why temporal checking alone is insufficient.}
\label{fig:archivedhold}
\end{figure*}
'''
p.write_text(t,encoding='utf-8')
app=P/'ideal/sec/appendix.tex';s=app.read_text(encoding='utf-8')
s+=r'''
\FloatBarrier
\section{Expanded Archive: Twenty Scene Groups}
\label{sec:twentycases}
This section indexes the real retrospective case library accompanying the internal comparison manuscript. The archive contains 20 distinct scenes and 65 executions, not 65 independent scenes. Four selected image slots per execution yield 260 PNG panels; a short trace can reuse a source observation in more than one slot. All five initial contract/state files match within each group. Execution device, model, program, and runtime bindings remain in the evidence files, including legacy cross-GPU and version differences. Such matching is necessary but not sufficient for attributing a change to an individual hook.

\paragraph{Reconstructing an intervention.}
For each condition, \texttt{proposed\_program.py}, when bound by the recorded job, preserves the generated or handwritten program. The corresponding \texttt{actions.json} and \texttt{candidate\_events.json} distinguish emitted commands, actual runtime decisions, rejected attempts, and returns. \texttt{ACTIONS.tsv} permits direct comparison across variants. The predicate and post-terminal files retain endpoint and hold evidence. Program bindings follow the physical source arm, including registered aliases; a logical display name alone is not used to identify code. SHA256 manifests preserve source provenance. Figure captions use native outcome labels unless a process verdict is explicitly stated.

\paragraph{Observation selection and limits.}
The panels are unmodified original model-observation PNGs. The supplied initial depth map is not a synthesized depth rendering. Intermediate panels are representative observation indices: exact pre/post-command alignment has not been independently established, so filenames inherited from extraction slots must not be interpreted as certified action timestamps. The last model observation is not necessarily the post-hold state. Assertions about the hold use state logs rather than an image interpolation. No synthetic image generation, new simulator execution, training, or real-robot action was performed for this case collection.

\begin{table*}[t]
\centering\small
\caption{Real archived case coverage. F/T are native failure/success, not training eligibility; arrows index the displayed conditions or rounds. All examples are selected retrospectively.}
\label{tab:casecatalog}
\begin{tabular}{llll}
\toprule
ID & Task / seed & Contrast & Observed outcome and interpretation \\
\midrule
C01 & Shell / 892304 & H0, Full, NoReason & F/T/T; local tool recovery \\
C02 & Can / 893303 & H0, Full, NoReason & F/F/T; Full does not dominate \\
C03 & Stack / 894301 & H0, Full, NoReason & F/F/T; ablation recovery \\
C04 & Can / 893304 & H0, Full, NoReason & T/T/T; 16/19/11 actions \\
C05 & Shell / 892001 & Full r1/r2/r3 & F/T/F; r2 accepted, r3 rejected \\
C06 & Shell / 892002 & Full r1/r2/r3 & F/T/F; second scene, same lineage \\
C07 & Sorting / 891002 & Full r1/r2/r3 & T/F/T; r3 process verdict fails \\
C08 & Stack / 894001 & NoReason r1/r2/r3 & F/T/F; transient ablation gain \\
C09 & Can / 1400001 & H0, r1/r2/r23 & F/F/T/T; early repair \\
C10 & Sorting / 1402001 & H0, r1/r2/r3/r9/r23/r34 & F/F/F/F/T/T/T; first local pass r9 \\
C11 & Shell / 1401001 & H0, r1/r2/r23/r64 & T/T/F/T/F; cross-task trade-off \\
C12 & Can / 1400000 & r2/r47/r64 & T/T/T; recorded behavior identical \\
C13 & Shell / 65910100 & H0, identity, handwritten demo & F/F/T; interface positive control \\
C14 & Stack / 66000300 & H0, recursive r1/r2/r3/r6 & All fail; no task recovery \\
C15 & Shell / 872001 & Base vs. initial SFT, H0 & F/T; initial-policy comparison \\
C16 & Shell / 872002 & Base vs. initial SFT, H0 & F/T; second paired scene \\
C17 & Sorting / 871003 & Handwritten H0/H2/H3/H4 & F/F/T/T; not search generations \\
C18 & Tray / 344 & ckpt99 vs. Guava-SFT ckpt142 & F/T; external-data gain \\
C19 & Sorting / 315 & ckpt99 vs. Guava-SFT ckpt142 & T/F; external-data regression \\
C20 & Sorting / 891303 & H0 vs. Full & F/T; apple below table despite pass \\
\bottomrule
\end{tabular}
\end{table*}

\paragraph{Selection is not a monotonicity guarantee.}
The r6 Full\_s2 round-2 development program is accepted while round 3 is rejected. The two recovered shell scenes (C05/C06) and lost sorting scene (C07) are therefore reported together. In the later RSI archive, C10 first succeeds at round 9/T0, but the incumbent remains the round-2 program. The whole-D8 maximum contact increment for that round-9 candidate is 2.711\,mm; round-23/T0 and round-34/T1 have increments of 1.085 and 3.492\,mm. The historical 0.5\,mm gate explains non-promotion without establishing that it was a calibrated safety bound. C12 separately shows why code-only novelty is insufficient: its three recorded action sequences, arguments, returns, and simulation times agree after excluding wall-clock duration. This is observed-trace equality, not a proof of program equivalence over unseen inputs.

\paragraph{Positive controls and negative outcomes.}
C13 executes a handwritten continuation demo with two actual \texttt{home\_pose} calls for one provider proposal; H0 and identity fail in 25 calls, whereas the demo succeeds in 14. C14 shows the complementary limit: the expanded-interface recursive candidates still fail stacking, even when failed calls decrease from four to three. C17 compares handwritten modules, not generated descendants. The Guava examples are paired with their aggregate context: C18 improves tray removal, C19 regresses on sorting, and the complete associated evaluation loses 19 net successes over 450 pairs. None of these observations establishes a benefit from equal-size evolved-tool training data.

\begin{figure*}[t]
\centering
\includegraphics[width=\linewidth]{figures/cases_v5/controls_and_regressions.pdf}
\caption{Actual controls and limitations: C13 compares native H0, identity, and a handwritten multi-call demo; C14 compares H0 with recursive rounds 2 and 6, all failing; C19 shows an initial observation and the original/fine-tuned policy endpoints for an external-SFT regression. Identity agreement tests the adapter, the demo tests an available intervention, and C14 tests whether the automatic procedure actually exploits it. These are different claims.}
\end{figure*}

\paragraph{What the archive does not validate.}
No completed equal-budget collection study, equal-data evolved-tool RFT comparison, independent blinded verifier reference set, clean OOD exposure audit, fair external-system comparison, or physical Piper trial is supplied by these twenty groups. A scene with a new task name alone is not an OOD certificate. No adjudicated false-pass/unknown labels or confusion counts are manufactured from post-hoc inspection. C20 is a specification counterexample, and C07 is a logged temporal disagreement; neither substitutes for the reference-label study described in red. The separate coverage document maps each planned comparison to its available evidence and outstanding requirements.
'''
app.write_text(s,encoding='utf-8')
(P/'editorial/V5_EDITORIAL_REVIEW.zh.md').write_text('''# v5 编辑审查

## 正文结构和段落职责
保留原方法与理想实验结构；缩短的Physical段落保持。消融处换成H0/Full/NoReason三列真实对照。新增归档案例小节：范围定义→跨轮修复与选择→晚期局部成功与未晋级→初始学习/外部学习区分→时间验证与规格遗漏。

正文五类图承担方法解释：初始SFT、工具对照、跨轮历史、全部候选时间线、保持验证。补充材料保留RGB-D/桌外反例、20组索引、手写正对照、无增益和Guava退化。完整逐步帧和源码放独立图册证据包，避免正文塞入全部重复帧。

## 五项自审
1. 清晰性：明确native、predicate、training eligibility不同；图中PASS只代表native。
2. 论证：同时展示修复与退化，未将较晚候选成功等同亲本晋级或持续进步。
3. 证据：20场景65执行，260图槽；五文件配对。保留GPU/版本差异，不把多帧当独立样本。
4. 写作：机制陈述对应具体程序、日志与结果；无同义反复堆叠；Physical保持简短。
5. 呈现：矢量文字及真实PNG嵌图；黑色事实与红色假设分离；不作图像生成或修复实验画面。

## 主张边界
详见CASE_COVERAGE_v5.zh.md。最强证据为局部工具修复、初始SFT配对改善、非单调候选与选择、时间稳定性检查的必要性。持续进化优于restart、等量RFT收益、干净OOD、盲审准确率和真机效果仍未验证。第23轮首次成功的初步说法已纠正：完整索引确认第9轮T0首次局部成功。
''',encoding='utf-8')
(P/'README.zh.md').write_text('''# v5：20组真实归档案例扩展

main2.tex/main2.pdf与supplement2.tex/supplement2.pdf为内部理想对照版本；红色内容仍为假设，不是已完成实验。黑色新增案例来自真实存档，不能拿它们支撑红色汇总数字。原始main和supplement保持v4不变。

本版加入五类正文案例图、完整20组补充索引以及实际控制/反例图。用户本次要求不限制页数，因此未人为压缩。全部源图、源码、动作、结果和哈希见单独Piper_20case_evidence压缩包。该案例包共20场景65条执行，不是20个全框架阳性案例。

使用build_all.ps1或pdflatex/bibtex正常编译；编译产物和页数见BUILD_VERIFICATION_v5.json。图中文字为英文，中文说明在editorial与证据包README。没有新实验、没有删除研究证据、没有修改历史结果。
''',encoding='utf-8')
print('Updated ideal main and supplement; originals preserved')
