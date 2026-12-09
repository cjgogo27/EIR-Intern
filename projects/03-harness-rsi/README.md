# 03 · Harness 自进化（RSI / TERM）

不改模型权重，只改「harness」（工具集、提示、技能代码、验证器），能不能让 agent 越跑越好？如果能，怎么证明不是噪声？

仓库里是两套东西，**别混**：

| | 线 1「统计护栏」 | 线 2「真 RSI」 |
|---|---|---|
| 位置 | `src/audit/` + `results/rsi_RESULTS.md` | `src/rsi_work/` + `server/rsi_loop/` |
| 谁改什么 | 候选由 agent 手写并冻结（harness flag + ckpt） | π_r 用失败分析产出练习分布 → 采 correction → 改自己的 LoRA+head |
| 评估 | tasks 0–9 × states 40–45，n=60 配对，exact McNemar + 10k paired bootstrap + MDE80 | 双面板 guard 40–44 / report 45–49（各 50 集） |
| 实跑 | 4 轮、10 候选、**0 晋升** | 1 轮 + 6 次重训、**0 接受**，回滚 π₀ |

## Headline results

**仪器校验（326 集配对，`src/harness_check/HARNESS_CHECK.md`）**

| 比较 | n | Δ | p |
|---|---:|---:|---:|
| harness 效应（重跑基线 vs 归档基线） | 326 | **+0.00 pp** | 1.00 |
| 处理效应（OFT vs 重跑基线） | 326 | +10.74 pp | 0.0046 |
| 已发布 delta（OFT vs 归档） | 500 | +14.80 pp | 5.3e-07 |

**线 1（LIBERO）**：冠军 382/500 = **76.40%**（OFT step_25000），vs 复现基线 258/500 = 51.60%（+24.80 pp），但 vs OFT 论文 97.1 仍 **−20.70 pp**。10 个候选里 guardrail 晋升 0/10，naive 晋升 1/10（+1.67 pp）。A/A 实测 null sd 4.09 pp @n=60，naive 假晋升 **41.3%**，guardrail **0.06%**。

**线 2（PRO-600）**：Phase A 106/600 = 17.67%；6 次重训 guard 74% → 0–32%（−42～−74 pp）全拒；最终回滚 π₀ 后 171/600 = 28.50%，但归因 **K=16 迁移，不是 RSI**。

**论文 TERM**：只收「执行 → 监督边界」那部分（SFT 28.89% → 演化工具 41.11% → 完整系统 53.11%）；LIBERO 整线未进论文，摘要主动限定「不是学生反复自召回的证明」。

## Layout

```
src/rsi_work/         线 2 全流程：practice_worker / propose / plan_from_proposal / train_rsi /
                      eval_oft / decide_round / rsi_lib
src/audit/            线 1 执行器与统计：launch.py / pair_stats.py / guardrail.py / candidates.json /
                      plan/EXPERIMENT_PLAN.md / lit/DESIGN_AUDIT.md
src/harness_check/    harness 效应证明：HARNESS_CHECK.md / run_long_ab*.py / archive_to_oft.diff /
                      RESULTS_S5_TASK8_CORRECTION.md
src/whale/ src/svrg/ src/trident/   对比方法的轻量代码/计划
server/rsi_loop/      从 H200 取回的线 2 结果：RESULTS.md / PREREGISTRATION / AMENDMENT1-3 /
                      FINAL_STATS.json / res / config / prereg / code
results/              rsi_RESULTS.md / rsi_VALIDATION.md / randk/RESULTS.md
docs/rsi_notes/       .rsi/AUDIT.md（20 条可行性判定）/ long_RESULTS.md
protocol/             工程项目 RSI 持续迭代协议（PDF + 文本）
```

## Reproduce

代码不能在本地直接跑：依赖远端 `rsi@203.160.93.78`、`/data2/cjtest_beat/envs/libero_v/bin/python`、`/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10`、`/data2/cjtest_method/baselines/repos/{LIBERO,openvla}`，且 `sys.path` 硬编码 `/data2/cjtest_method/rsi_loop/code`。

```bash
# 线 1：评估一组候选（远端）
python src/audit/launch.py --id <run-id> --grid pilot --shards 8
python src/audit/pair_stats.py --id <run-id> --arm_glob ... --ref_glob ... --ep0 40 --neps 60
```

统计口径：所有结论用 exact McNemar + paired bootstrap + MDE80，**不做独立比例检验**。

## 已证走不通（别再花 GPU）

- 直接对 corrections 做 BC：6 种组合，guard −42～−74 pp。
- 按部署 decode 多训（K=1 剂量反应 34→23→9.2%）；随机 horizon −42 pp。
- re-plan 间隔 K=2/K=4（−30.4/−23.3 pp）；改指令模板（−78.3 pp，0/60）。
- 25k→60k 加训（−1.4 pp）；annealed ckpt 用峰值 LR 续训（−28 pp/5k 步）。
- 5 tasks×5 episodes 选点、25 集取 max（SE≈10 pp，乐观偏差 +11.5 pp）。
- 拿 OFT 论文 97.1 当目标（本地是 6.7% 预算的复现）。

## Missing

线 2 的 `ckpt/`、`logs/`、`repos/` 留在 H200（7.8 GB ckpt）；本地没有 `res/*.json` 以外的原始 diag。
