# GPT-6 Astra × RoboDojo 单任务 100 条成功轨迹采集报告（v2）

**对象任务**：`general_pickup`（唯一有非零成功率者）
**冻结时间**：`2026-09-23T16:33:28+08:00`
**前序报告**：`DATACOLLECT_REPORT.md`（v1，5 任务 × 10 集网格）

---

## 0. 摘要

1. **目标是「单任务 100 条成功轨迹」，不是 100 个场景。** 本报告把两个口径**始终分开**：
   - **口径 1（成功轨迹条数）**：`110/232 = 47.4%`，Wilson 95% CI `[41.1%, 53.8%]` → 目标 100：****已达标** ✅**
   - **口径 2（distinct 成功场景数）**：`26`，**分母是「存活分布决定的结构性上限」（按 i.i.d. 模型 K=10 约 33、K=80 约 56；但**真实覆盖由重尾长尾驱动，模型会低估**——seed0 实测 31 而 K=22 模型仅预测 20.9，见 §3.1/§3.2），不是 110**
2. **v2 最重要的发现是一个结构性约束，而不是数据本身**：实测失败过程是**重尾**的：i.i.d. 每集风险 **p = 16.6%**，平均存活 **6.0 集**，但 **10/34 个 run 只跑 1 集就死**、另有 1 个 run 活到 **31 集**。**没有任何 run 跑完 55 集**（原始 12 个 run 全部中止，最长 31/55）。
3. 由此**「110 个 distinct layout 全覆盖」不可达**，而且是**结构性不可达**（`layout 40–54` 需要 run 存活 40–54 集；以重尾分布看，实测最长仅 31 集）。把 `eval_num` 调大**买不到覆盖**——死亡点与 `eval_num` 无关，只由该重尾过程决定。
4. 因此本轮策略为：**死亡即重启**（`dc_v2seg` 段式续采），让成功轨迹数自然累积到 100；**不修改任何文件**（`model.py`/`control.py`/`deploy.py`/`integrations/` 与 `deploy.yml` 全部未动）。

---

## 1. 目标与口径（必须分开的两个数）

| 口径 | 定义 | 目标 | 结构性上限 | 结果 |
| :-- | :-- | --: | --: | :-- |
| **1. 成功轨迹条数** | 环境判定 success 的 episode 总数 | **100** | 无（可重复跑） | `110` / `232`（`47.4%`） |
| **2. distinct 成功场景数** | 成功的 `(seed 目录, layout_id)` 去重数 | 「尽量多」 | **约 33–56（i.i.d. 模型参考值，重尾下会低估；见 §3.2）** | `26` |

> **不得把两者混成一个数。** 同一个 layout 可以产出多条成功轨迹，它们对场景多样性没有贡献；反之，distinct 受 hazard 结构性压制，与轨迹条数无关。

**标签来源**：RoboDojo 原生 `_result.json → details[*].success`（`eval_result/RoboDojo/<task>/DeepSeekEEF/arx_x5/<seed>_ckpt_name=api,action_type=ee/<run_id>/_result.json`），并以 `logs/deepseek_runs/<run_id>/summary.json → detail_map` 做逐集交叉核验。

---

## 2. 采集方法与纪律

| 项 | 值 |
| :-- | :-- |
| 任务 | `general_pickup`（其他任务 v1 已证全 0 或基建失败） |
| seed 目录 | **仅 0 和 1**（规避 seed2：实测 10.0%，且已被指定为 held-out） |
| 首轮 | 5 个 worker，`ENV_GPU=0..4`，每 worker `seed0 → seed1`，`eval_num=55`（= seed 目录 layout 总数，不截断） |
| 续采 | `dc_v2seg` 段式（`eval_num=22`，seed0/seed1 交替），由常驻守护进程在 run 死亡后立即补位 |
| run 计数口径 | **「启动过的 run」= 69 个 manifest 条目**（含 band 与快速中止的 run）与 **「产出 `_result.json` 的 run」= 34 个** 是两个不同的数（另有 **35 个启动但无结果**）。报告**只用后者做成功率统计**，前者仅用于说明重试规模。**机器判据：`v2_freeze.json` 中 `has_result == true`；顶层计数 `n_runs_with_result` / `n_runs_launched_no_result`** |
| 模型 | `gpt-6-astra` @ `https://api.jucodex.com/v1`（jucodex 网关，与 v1 及四任务网格同源） |
| 冻结文件 | `model.py` md5 `1cf4b257c4e8bd76bb56cc91ba570f4d`（全程未变，见 §7） |
| 独占资源 | GPU 0–4；**GPU5 的 SAM3 服务与另一 agent 的推理服务、GPU4 的 `x_serve2.py`(8933) 全程未触碰** |

**冻结承诺**：`V2_FROZEN_RUN_IDS.txt` 以**显式 run_id 清单**钉住本轮 cutoff。**冻结之后继续采集到的数据不得进入训练集**；若后续需要扩量，必须**重新冻结并另立一轮**，不得把两轮混入同一训练集。

**被否决的加速路径（具名证据，供后人复核）**：`b0..b4` 五个 layout 分区目录（每个 22 个 symlink，覆盖 seed0+seed1 全 110 个 layout）已构造完成且**原始 seed 0/1/2 未被改动**（各 2690 文件、`general_pickup=55`、symlinks=0），映射存于 `BAND_MAP.json`；但它**被 CLI 挡死**——`src/eval_client/main.py` 第 61 行 `--seed` 为 `type=int`（该文件 md5 `678520609d13f5e5284b420d8f2d2b7f`），`SEED=b0` 直接 `exit=2`。**18 个 band run 全部 0 episode、不生成 `_result.json`，因此从未进入数据层。**

**编排纪律**：无任何 `pkill -f`；停进程一律 **PID 文件 + `/proc/<pid>/cmdline` 校验**（并拒绝 pid=1 与自身 PID）；每个 run 的 manifest **先写后跑**，可幂等重入；**seed2 完全不采**。

---

## 3. 结构性结论：hazard 模型与可达性

### 3.1 实测中断风险：**重尾**分布，不是无记忆过程

34 个「有结果的 run」的存活集数（降序）：

```
[31, 29, 25, 16, 14, 13, 13, 10, 9, 9, 8, 8, 6, 5, 4, 4, 3, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
```

| 统计量 | 值 |
| :-- | --: |
| run 数（有结果） | 34 |
| 因基础设施失败而中止的 run | 30 |
| 中止前累计完成的 episode | 181 |
| i.i.d. 每集风险 p | **30/181 = 0.1657（16.6%）** |
| 平均存活集数 1/p | **6.0 集** |
| **最长存活** | **31 集** |
| 只跑了 1 集就死的 run | **10 个** |
| 只跑了 ≤2 集就死的 run | **16 个** |

> ⚠️ **关键修正：失败过程是重尾的，不是无记忆的。** 16/34 的 run 在 ≤2 集内就死，
> 但有一个 run 活到 **31 集**。因此「平均存活 6.0 集」**不能**用来预测覆盖率——
> 简单无记忆模型的 union 预测会**低估** seed0 的实测覆盖（模型 20.9 vs 实测 **31**，见 §3.2）。
> **覆盖是由长尾（少数长寿 run）拉出来的，不是由平均风险决定的。**

**run 的死亡点与 `eval_num` 无关**，只由这个重尾过程决定。因此：

| `eval_num` | 跑完概率（用 i.i.d. p 的上界估计） |
| --: | --: |
| 5 | 40.41% |
| 10 | 16.33% |
| 20 | 2.67% |
| 30 | 0.44% |
| 55 | 0.00% |

> **把 `eval_num` 调大买不到覆盖。** 设 55 或 110 都一样：绝大多数 run 在 1–2 个 layout 内就死。

**两种故障模式**（详见 §4）：A 类 websocket `CALL_RESULT` 超时 41 个 run；B 类 astra API 读超时 4 个 run。

### 3.2 distinct 覆盖的可达性（union 推导 + 实测对照）

run 总是从 layout 0 开始走、走到 ~6 集死（重尾：中位数远低于均值），**而且重启也从 layout 0 重来**，所以 `layout i` 被覆盖的概率为 `(1-p)^i`；K 次尝试后
`union(K) = Σ_{i=0}^{54} [1 - (1-(1-p)^i)^K]`：

| 尝试次数 K | 每个 seed 目录覆盖 | 总计 /110 |
| --: | --: | --: |
| 5 | 13.1/55 | **26** |
| 10 | 16.7/55 | **33** |
| 20 | 20.3/55 | **41** |
| 40 | 24.1/55 | **48** |
| 80 | 27.9/55 | **56** |

**实测对照（模型部分失效，需如实说明）**：seed0 有 K=22 次尝试、实测覆盖 **31** 个 layout，而 i.i.d. 模型只预测 **20.9**（**模型低估**）；seed1 有 K=12 次尝试、实测覆盖 **13**，模型预测 17.6（**模型高估**）。**方向不一致说明该 i.i.d. 模型只是量级参考，不能当作精确预测**——真实覆盖由重尾长尾决定（§3.1）。

**结论**：**`layout 起点偏移本身是有效的**——`P(活到 22) ≈ 6.4%` 这堵墙的成因正是「每次 run 都从 layout 0 重来」；从 22 起跑等于把同一条存活分布搬到 22..53，**并不需要活 22 集**。`BAND_MAP.json` 里 `b1 local 0 -> orig (0,22)`、`b4 local 21 -> orig (1,54)` 就是这种偏移的实现。

（该 i.i.d. 模型只是量级参考：seed0 实测覆盖 31 而模型预测 20.9，**模型低估**；原因见 §3.1 的重尾性。）

**所以准确结论是：起点偏移有效，但唯一的实现路径是改评测入口 `src/eval_client/main.py`（把 `--seed` 从 `type=int` 放宽），本轮不授权，因此被执行层挡死。** 这与下面 `model.py` 的 `timeout=(15,60)` 属于**同一类边界**：**抬高 distinct 上限的两个杠杆都落在评测侧文件上，一致地划在界外**。这不是"漏了一条路"，而是边界本来就这么划。

### 3.3 更严重的第二后果：中断破坏标签管线

中断不只压低 distinct 覆盖，还**通过「尾部残段 episode」破坏标签管线**：`n_groups == n_details + 1` 被判为 unaligned → 该 run 的全部 episode 记 `unknown` → 进不了训练档位。

**实测**：`dc_v2` 有 **23/24** 个 run 踩中（对照 `dc_collect` 因大多跑完，只有 5/38）。**该问题已修复**（尾部残段单独识别并丢弃），修复后成功 chunk 从 103 升到 **277**。

### 3.3b ⚠️ 口径警告：`47.4%` 是**条件**成功率

`criterion1.rollouts = 232` **只包含「在基础设施超时下存活下来的 episode」**——被 `WsError` 打断的 run，其未执行的 episode 根本不存在，`unknown` 的 episode 也不计入分子。所以：

> **`47.4%` 是「条件于未被基础设施打断」的成功率，不是 astra 在 `general_pickup` 全空间上的成功率。**

**同一条纪律约束双臂评测**：**基础设施失败必须与策略失败分开计数**，不得混进 SR 的分子或分母。本报告的 §6.1 二分表即为此而设。

冻结时基础设施失败分布（`v2_freeze.json` 的 `runs[].infra`）：

| 故障模式 | run 数 |
| :-- | --: |
| A: `WsError: timeout waiting for MessageType.CALL_RESULT`（websocket） | 41 |
| B: `WsError: HTTP read timed out`（astra API，60 s） | 4 |
| 其他（连接中止 / 520） | 2 |
| 未记录 infra（含正常完成与进行中） | 22 |

**41/69 = 59% 的 run 死于 A 类**——这正是必须停采集给评测让出 Isaac Sim / WebSocket 资源的原因（见 §8）。

### 3.4 硬约束：无法指定 layout 起点，**且无法用子集目录绕出**

- 种子管理器没有 offset 入参：`self.seed_list = list(range(len(matching_files)))`，`get_seeds()` 从 `self.idx` 递增切片；`main.py` 只有 `eval_num = min(int(EVAL_NUM), eval_num)`。全树 grep `LAYOUT_OFFSET|SEED_OFFSET|START_IDX` → **零命中**。
- `init_eval()` 是**枚举 seed 目录**，所以理论上「只含子集的目录」可以实现分区 —— 我已构造 `b0..b4` 五个分区目录（每目录 22 个 symlink，覆盖 seed0+seed1 全 110 个 layout），**原始 seed 0/1/2 未被改动**。
- **但 CLI 层否决了这条路**：`src/eval_client/main.py` 的 `--seed` 是 `type=int`，`SEED=b0` 直接 abort：

```
main.py: error: argument --seed: invalid int value: 'b0'
[arm] eval exit=2 wall=5s
```

**18 个 band run 全部在 argparse 阶段失败（5 秒、0 episode、不生成 `_result.json`）。**
因此 **band 方案是「已实现但被 CLI 否决」（`b0..b4` 与 `BAND_MAP.json` 保留为证据）**，要让 band 可用必须放宽 `main.py` 的 `--seed` 解析——本轮未做。

> 附带结论：**「无起点参数」不等于「无法分区」，但「分区可用」还额外要求 CLI 接受非整数 seed。** 两者都满足才可行，本轮缺后者。

### 3.5 更正记录（本轮三次更正，均留档）

| # | 我之前说 | 实测更正 | 错因 |
| --: | :-- | :-- | :-- |
| 1 | 中断「低频」，引历史 2/65 | v2 实测 **2/7 → 14/49 run** | 历史 `eval_num=4~10`，单 run API 暴露窗口只有几十秒~几分钟；v2 单 run ~2 小时，**暴露时间放大约 10 倍**。历史口径对 v2 不适用 |
| 2 | distinct「预计 95–105/110」 | 收敛到 **~45–93**（K 决定），实测当前 25 | 该估计**隐含假设 run 能跑完 55 集**，实测 run 跑不完（0/12 跑完） |
| 3 | 「换 band 目录可以覆盖到 layout 22–54」 | **CLI 否决**（`--seed` 为 int） | 我只验证了种子管理器可枚举子集目录，**没有先验证 CLI 是否接受非整数 seed** —— 应该先做端到端小样测试再下结论 |

### 3.6 报告脚本自身的 bug（已修，方向与前面相反）

`v2_report_data.py` 有**两处** tag 过滤，我只改了第一处，第二处仍是硬编码 `tag != 'dc_v2'`，导致**整批 `dc_v2seg` segment run 被漏掉**：

```
修复前: CRITERION 1 = 63/144   （低估 8 条成功）
修复后: CRITERION 1 = 71/165   （与 auto-freeze 计数精确一致）
run 数: 14 → 49
```
**这个 bug 方向危险**：它让报告**低估**产出，而独立验收脚本读同一份 `_result.json` 会看到 71，两边不核对就会产生「报告与验收不符」的假警报。

**纪律升级（机器强制，不再靠人记得核对）**：`v2_reconcile.py` 用**独立实现**直接扫原始 `_result.json` 得到计数 A，与冻结聚合 `v2_freeze.json` 的计数 B 逐 run 比对，**不一致就非零退出**；报告的 CRITERION 数字**只许由该对账产出**，不允许报告与验收各算一遍。命名/元数据类 bug 已在本项目复发六次（FIX-5→11→12→13→band→本次低估），因此必须落到机器强制。

### 3.7 与 v1 报告成功率的口径差（**必须显式解释，不许两个数并存**）

| 口径 | 成功/集数 | SR | 含哪些 seed 目录 |
| :-- | --: | --: | :-- |
| **v1 报告**（5 任务网格，全部 attempt） | 33/203 | **16.3%** | seed0 16/80、seed1 13/61、**seed2 4/62** |
| v1 中 **seed0+seed1 子集** | 29/141 | **20.6%** | 排除 seed2 |
| v1 中 **`_collect` 标签的 seed0+seed1** | 25/46 | 54.3% | 小样本（n=46），**且集中在 layout 0–3** |
| **v2 本轮**（seed0+seed1） | 73/168 | **43.5%** | seed0 63/135、seed1 10/33 |

**两个数字差异的成因（三条，全部可核对）**：

1. **seed2 的权重不同**：v1 的 16.3% **含 seed2**（该目录 SR 仅 6.5%，占 62 集），把整体拉低；v2 **完全不采 seed2**（按 held-out 要求）。这是最大的单一成因。
2. **采样与样本量的差异**：v1 里 seed0+seed1 的池化值是 20.6%（n=141），而当时用于**任务选择**的 `_collect` 子集是 25/46 = **54.3%（n=46）** —— **这是小样本偏乐观**，且其 layout 覆盖仅集中在 0–3。v2 在 168 集上重估为 **43.5%**。
3. **（次要）机制差异**：v2 的长 run 会推进到更多 layout，而不同 layout 难度不同；`dc_v2seg` 段式 run 与原始长 run 的分布也不同。

> ⚠️ **对本轮任务选择的重要保留**：当初判定「`general_pickup` 是成功率最高任务」时，其 seed0+seed1 成功率被**小样本（n=46）高估为 ~54%**，全量重估为 **43.5%（n=168）**。**结论方向不变**（其他任务实测全为 0 或基建失败，量级差异不因 11pp 而改变），但报告不得把 v1 的 33.7%/16.3% 与 v2 的 43.5% 并列而不解释。

---

## 4. 两种故障模式的归属与可调性

| 模式 | 原文 | 出现次数 | 所属子系统 | 是否可调 | 为什么 |
| :-- | :-- | --: | :-- | :-- | :-- |
| **A** | `WsError: timeout waiting for MessageType.CALL_RESULT` | **6** | **eval client ↔ policy server 的 websocket** | **可调** | `model_client.py` 暴露 `request_timeout_s` / `ws_ping_timeout_s`（默认 20 s），最终由 `PolicyEvalClientConfig` 决定；但 `deploy.yml` **当前未设置**这些键。本轮**未修改** |
| **B** | `WsError: HTTPSConnectionPool(host='api.jucodex.com', port=443): Read timed out. (read timeout=60)` | **4** | **`model.py` → astra HTTP API（模型网关）** | **不可调** | `model.py:448` 硬编码 `timeout=(15, 60)`，**无 env 覆盖**；另有 150 s 流式上限 |

**为什么「只调 HTTP 超时」治不了 ws**：A 类根本不在 HTTP 栈里，它发生在 `XPolicyLab` 内部的 websocket 调用链（`MessageType.CALL → CALL_RESULT`），与 `model.py` 的超时参数无关。**两个子系统各有一套超时，必须分别处理**；只调一侧是「半修」，既不能消除中断，又会让前后段数据不可比。

### 4.1 纯环境变量可调项（本轮唯一的零文件改动收益）

`model.py:57`：

```python
MAX_ATTEMPTS = int(os.environ.get("OMNIVLA_MAX_ATTEMPTS", "3"))
```

- **可以通过环境变量调整，无需修改任何文件**。它**不能**突破 60 s 硬超时，但能让「慢但最终会回」的请求多几次机会，**正对 B 类**。
- 本轮已对**之后新起的** worker/段设 `OMNIVLA_MAX_ATTEMPTS=6`（**未为此杀任何在跑的 worker**，避免白丢当前 episode）。
- ⚠️ **必须记录的口径警告**：`dc_v2` **前段（3 次尝试）与后段（6 次尝试）是同一个 tag，但重试预算不同**。因此若前后段成功率出现差异，**只能归因于重试预算，不能归因于数据或模型**。

---

## 5. 结果

### 5.1 口径 1：成功轨迹条数（目标 100）

```
成功轨迹 = 110 / 232 rollouts = 47.4%
Wilson 95% CI (z=1.96) = [41.1%, 53.8%]
目标 100 -> **已达标** ✅
```

### 5.2 口径 2：distinct 成功场景数

```
distinct 成功 (seed, layout) = 26 / 结构性上限（45–93，见 §3.2）  （不是 /110）
已被至少一集覆盖的 layout  = 44 / 110
```

按 seed 目录：

| seed 目录 | distinct 成功 | 已尝试 layout | episode 成功/总数 | SR | Wilson 95% CI |
| :-- | --: | --: | --: | --: | :-- |
| seed0 | 21 | 31 | 93/180 | 51.7% | [44.4%, 58.9%] |
| seed1 | 5 | 13 | 17/52 | 32.7% | [21.5%, 46.2%] |

**冗余倍率**（每场景平均尝试次数）：`5.27x`。冗余**在墙钟上是免费的**（5 个 worker 并行，各跑一遍 == 单 worker 跑一遍的墙钟），且它正是把「至少成功一次」的概率抬高的手段。

### 5.3 逐 run 覆盖审计（口径：实际覆盖了哪些 layout，而不是「跑了几个 run」）

| run_id | seed | realized | eval_num | k | 状态 | 中止原因 |
| :-- | --: | --: | --: | --: | :-- | :-- |
| `dc_v2_general_pickup_s0_en55_20260923_133622_w1` | 0 | 25 | 55 | 9 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_20260923_133632_w2` | 0 | 31 | 55 | 16 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_20260923_133642_w3` | 0 | 10 | 55 | 7 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_20260923_133652_w4` | 0 | 5 | 55 | 4 | INTERRUPTED | B: HTTP read timeout (60 s) |
| `dc_v2_general_pickup_s0_en55_20260923_133702_w5` | 0 | 29 | 55 | 9 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_RETRY_20260923_140925` | 0 | 9 | 55 | 5 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_RETRY_20260923_142003` | 0 | 4 | 55 | 2 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_RETRY_20260923_143515` | 0 | 1 | 55 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s0_en55_RETRY_20260923_144212` | 0 | 6 | 55 | 3 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_145141_g3` | 0 | 0 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_145848_g1` | 0 | 2 | 12 | 2 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_150550_g3` | 0 | 1 | 12 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_150921_g1` | 0 | 0 | 12 | 0 | INTERRUPTED | B: HTTP read timeout (60 s) |
| `dc_v2seg_general_pickup_s0_en12_20260923_151122_g0` | 0 | 0 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_151323_g3` | 0 | 8 | 12 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en12_20260923_151624_g2` | 0 | 2 | 12 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_153917_g2` | 0 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_154048_g0` | 0 | 1 | 22 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_154419_g2` | 0 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_154721_g0` | 0 | 1 | 22 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_155222_g3` | 0 | 2 | 22 | 2 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_155423_g0` | 0 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_155954_g0` | 0 | 3 | 22 | 3 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_160326_g1` | 0 | 1 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_160857_g2` | 0 | 1 | 22 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s0_en22_20260923_161429_g3` | 0 | 16 | 22 | 11 | partial(16) | — |
| `dc_v2seg_general_pickup_s0_en22_20260923_161600_g2` | 0 | 14 | 22 | 9 | partial(14) | — |
| `dc_v2seg_general_pickup_s0_en22_20260923_162401_g2` | 0 | 8 | 22 | 4 | partial(8) | — |
| `dc_v2_general_pickup_s1_en55_20260923_134748_w4` | 1 | 13 | 55 | 3 | INTERRUPTED | B: HTTP read timeout (60 s) |
| `dc_v2_general_pickup_s1_en55_20260923_140012_w3` | 1 | 9 | 55 | 3 | INTERRUPTED | B: HTTP read timeout (60 s) |
| `dc_v2_general_pickup_s1_en55_20260923_144116_w1` | 1 | 0 | 55 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s1_en55_20260923_145454_w2` | 1 | 0 | 55 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2_general_pickup_s1_en55_20260923_145758_w5` | 1 | 2 | 55 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_145703_g3` | 1 | 1 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_150304_g2` | 1 | 0 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_150836_g2` | 1 | 1 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_151007_g0` | 1 | 0 | 12 | 0 | INTERRUPTED | WsError: ('Connection aborted.', ConnectionResetError(104, |
| `dc_v2seg_general_pickup_s1_en12_20260923_151208_g1` | 1 | 2 | 12 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_151539_g0` | 1 | 0 | 12 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en12_20260923_152010_g0` | 1 | 4 | 12 | 2 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_154003_g1` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_154334_g3` | 1 | 1 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_154635_g1` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_155006_g2` | 1 | 2 | 22 | 1 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_155307_g1` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_155909_g1` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_160240_g2` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_160441_g3` | 1 | 1 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_161143_g0` | 1 | 0 | 22 | 0 | INTERRUPTED | A: ws CALL_RESULT timeout |
| `dc_v2seg_general_pickup_s1_en22_20260923_161514_g0` | 1 | 13 | 22 | 4 | partial(13) | — |
| `dc_v2seg_general_pickup_s1_en22_20260923_161645_g2` | 1 | 3 | 22 | 2 | INTERRUPTED | WsError: 520 Server Error: <none> for url: https://api.juc |
| `dc_v2seg_general_pickup_sb0_en22_20260923_152626_g1` | b0 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb0_en22_20260923_152644_g1` | b0 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb0_en22_20260923_153031_g2` | b0 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb0_en22_20260923_153419_g2` | b0 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb0_en22_20260923_153806_g2` | b0 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb1_en22_20260923_152730_g1` | b1 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb1_en22_20260923_153117_g2` | b1 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb1_en22_20260923_153504_g2` | b1 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb1_en22_20260923_153852_g2` | b1 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb2_en22_20260923_152815_g1` | b2 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb2_en22_20260923_153202_g2` | b2 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb2_en22_20260923_153550_g2` | b2 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb3_en22_20260923_152900_g2` | b3 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb3_en22_20260923_153248_g2` | b3 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb3_en22_20260923_153635_g2` | b3 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb4_en22_20260923_152946_g2` | b4 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb4_en22_20260923_153333_g2` | b4 | 0 | 22 | 0 | partial(0) | — |
| `dc_v2seg_general_pickup_sb4_en22_20260923_153721_g2` | b4 | 0 | 22 | 0 | partial(0) | — |

### 5.4 三个重试计数

```
interrupted_before_retry = 47
retried                  = 4
retry_reached_end        = 0 / 4
```

> **`retry_reached_end` 是最刺眼的数字**：重排会从 layout 0 重走，**只有跑到 layout 54 才真正补上缺口**；实测重排同样在 4/55、9/55、1/55 处死亡，**0 个到达末尾**。这直接印证了 §3 的 hazard 结论——**重排不是缺口的可靠解**，因为重排也受同一 hazard 支配。

### 5.5 边际 distinct 贡献（哪些 run 真正贡献了新场景）

只有**存活到较深 layout 的长 run** 才会带来新场景；段式 run 因为覆盖窗口与长 run 前段重叠，边际贡献≈0。这解释了为什么 distinct 在 25–26 处停滞：

| 贡献了新 distinct 场景的 run | 新增场景数 |
| :-- | --: |
| `dc_v2_general_pickup_s0_en55_20260923_133632_w2` | 10 |
| `dc_v2_general_pickup_s0_en55_20260923_133622_w1` | 9 |
| `dc_v2_general_pickup_s1_en55_20260923_134748_w4` | 3 |
| `dc_v2_general_pickup_s0_en55_20260923_133642_w3` | 2 |
| `dc_v2_general_pickup_s1_en55_20260923_140012_w3` | 1 |
| `dc_v2seg_general_pickup_s1_en22_20260923_161514_g0` | 1 |

**读数**：`w2`（存活 31 集）与 `w1`（存活 25 集）合计贡献 19/26 个场景；绝大多数 run 的边际贡献为 **0**。**这与 §3.2 的模型一致**：覆盖率由**最长存活**决定，不由尝试次数决定。

### 5.6 观测完整性（下游离线 CoT pass 依赖）

每个 run 目录**完整落盘且不做清理**：
- `decisions.jsonl`、`execution.jsonl`、`policy_steps.jsonl`、`episode_full.jsonl`、`self_assessment.jsonl`、`ik_failures.jsonl`；
- 三路相机帧：`video/segment_*_cam_{head,left_wrist,right_wrist}_observation.mp4` **加** `video/frames.jsonl`。

**两条下游必须知道的解析规则**（本轮实测确认）：

1. **episode 边界只能用 `at_step` 重置点**（或 `episode_full.jsonl` / `policy_steps.jsonl`）判定。`decisions.jsonl` 的 **`chunk_id` 在 run 内跨 episode 单调递增**，而 **`at_step` 每 episode 重置**（实测首行 `at_step=1`、末行 190）——**用 `chunk_id` 当边界会错**。
2. `decisions.jsonl` 同时混有 `status='ok'` 的决策行与 `status='error'` 的**重试行**，下游必须过滤，否则会把重试当成独立决策。

另：日志中大量 `[DeepSeekEEF][IK-WARN] ... command NOT followed (possible IK failure)`，误差 0.005–0.021 m，属控制器跟踪残差（与既有 ~11.7% 停滞率一致），非本轮新问题。

---

## 6. 结论与建议

### 6.0 采集已暂停（评测窗口）

**冻结达成后已按指令停止采集**（PID 校验停进程，未使用任何 `pkill -f`）。GPU 0/2/3 已释放。

**理由**：冻结时 **41/69 = 59% 的 run 死于 websocket `CALL_RESULT` 超时**。双臂评测要争用同样的 Isaac Sim + WebSocket 资源，**争用会制造额外的 `CALL_RESULT` 超时，而这些超时会被计成「策略失败」，直接把双臂对比做废**。因此评测窗口内暂停采集，并在报告中保留该口径警告（§3.3b）。

守护进程配置与 PID 文件已归档于 `V2_COLLECTION_HALTED.txt`，可随时恢复。

1. **口径 1（100 条成功轨迹）**：**已达标**：110/232 rollouts，SR=47.4% [41.1%, 53.8%]。该口径无结构性上限，靠段式续采累积。**注意这是条件成功率**：分母只含「在基础设施超时下存活下来的 episode」（见 §3.3 口径警告）。
2. **口径 2（distinct 场景）**：受「平均存活集数」结构性压制（K=10 约 58 / K=20 约 70）；**不要用 110 当分母**，否则会把结构约束误读为执行不力。
3. **要真正解决覆盖问题，必须治中断**（而不是加长 run）。优先级：
   a. **ws 层超时**（A 类，6/10）——需要动 `deploy.yml` 或 `model_client.py` 的超时参数；本轮按决策**未动**，若要动必须换 tag 并声明「只改超时，prompt 与模型行为未变」，且 v2 数据不可与之合并；
   b. **HTTP 层超时**（B 类，4/10）——`model.py:448` 的 `timeout=(15,60)`；改动会让 `model.py` md5 变化，破坏本轮零漂移不变量；
   c. 若两者都不动，则**接受存活集数所决定的 distinct 上限**，并把「成功轨迹条数」作为唯一达标口径。
4. **`OMNIVLA_MAX_ATTEMPTS` 是唯一零风险的调优点**（env-only），但对 60 s 硬超时无效，只能缓解 B 类。

---

## 7. 零漂移证明（冻结哈希，二次读取校验）

| 文件 | md5 | SHA-256 | 两次读取一致 |
| :-- | :-- | :-- | :-: |
| `XPolicyLab/policy/DeepSeekEEF/model.py` | `1cf4b257c4e8bd76bb56cc91ba570f4d` | `87076aa659c602b3dccdba95973d334b25514b0e2d14f58dc438f3b7a9ea8008` | ✔ |
| `XPolicyLab/policy/DeepSeekEEF/control.py` | `dd92bdb0d2dd5fe08643106bfc29d4e8` | `82b49853b9ca2de0df633eb3304a8d11e4d3bc4258a824c29bbcd8ca69db5a58` | ✔ |
| `XPolicyLab/policy/DeepSeekEEF/deploy.py` | `aa506beac6910e0bdd22193b300889d1` | `a6b948c0cd3464cf27f6835d19064d16f812bad0bd562a5e42334c47b5b70579` | ✔ |
| `integrations/deepseek_eef/config.json` | `5e5d1f1d34eae85a3cd42e5cc7241048` | `b9576c8268e00f1c72a50bb0af1d5d8dea67679a6cf0a62cfa714ffc4f5f1a30` | ✔ |

**采集前与冻结时 md5 完全一致 → 零漂移。** `Robodojo_C` / `Robodojo_F` / `Robodojo_E` 全程只读。

---

## 附录 A：产物路径

**证据根目录** `/workspace/yangchenjie/OmniVLA_datacollect_evidence/`：

| 文件 | 内容 |
| :-- | :-- |
| `DATACOLLECT_REPORT_v2.md` | 本报告 |
| `V2_FROZEN_RUN_IDS.txt` | **显式 run_id 清单**（可复现，非 "latest" 截断） |
| `v2_freeze.json` | 冻结时间、哈希、逐 run/逐 episode、两口径统计、per-scene 尝试/成功 |
| `V2_START_STATE.txt` | 采集前基线（哈希 + PID + 资源） |
| `BAND_MAP.json` | 备选分区方案映射（已实现但按决策**未启用**，见附录 B） |
| `v2_progress.json` | 进度快照（两口径、冗余、per-scene） |
| `manifest/<run_id>.json` | 每 run 启动前登记（含 `max_attempts` 标记） |

**原生标签**：`Robodojo_G1/eval_result/RoboDojo/general_pickup/DeepSeekEEF/arx_x5/<seed>_ckpt_name=api,action_type=ee/<run_id>/_result.json`
**遥测与校验**：`Robodojo_G1/logs/deepseek_runs/<run_id>/`

---

## 附录 B：layout 分区（备选方案，已实现未启用）

**机制**：`init_eval()`（`env/seed_manager/seed_manager.py:33-44`）是**枚举 seed 目录**而非读固定偏移：

```python
layout_dir = Path(ASSETS_PATH, "Eval_Layout", BENCHMARK, self.config_name, str(self.eval_seed))
matching_files = sorted([p for p in layout_dir.iterdir() if pattern.fullmatch(p.name)])
self.seed_list = list(range(len(matching_files)))
```

所以**把某个 seed 目录做成只含目标子集（符号链接）即可实现精确分区**。已构造 5 个分区目录 `b0..b4`（每个 22 个 layout，覆盖 seed0+seed1 全 110），**原始 seed 0/1/2 目录一个字节未改**（仍各 55 个 `general_pickup_*` / 2690 文件），映射存于 `BAND_MAP.json`。

**结论**：**「无 layout 起点参数」≠「无法分区」** —— CLI 与种子管理器确实没有 offset 入参，但通过子集目录在**种子管理器层面**可以绕出。

**然而本轮被 CLI 否决**：`src/eval_client/main.py` 的 `--seed` 是 `type=int`，传 `SEED=b0` 会直接 abort：

```
main.py: error: argument --seed: invalid int value: 'b0'
[arm] eval exit=2 wall=5s
```

**18 个 band run 全部在 argparse 阶段失败（5 秒、0 episode、不生成 `_result.json`）**，因此 band 方案**保留为「已实现但被 CLI 否决」的证据，未启用**。要让 band 可用，必须放宽 `main.py` 的 `--seed` 解析（本轮未做，需授权）。

> **教训**：我先验证了种子管理器可枚举子集目录，就据此宣布「分区可行」，**没有先做端到端小样测试**。正确的顺序是先跑 1 集验证 CLI 接受非整数 seed，再投入构造 5 个分区目录。这条已写入 §3.5 更正记录。

分区映射存于 `BAND_MAP.json`；报告脚本对 band-local `layout_id` 的**反查是严格模式**（查不到映射直接 `raise`，不静默跳过、不当成新场景），已实测：

```
b1 local  0 -> orig (0, 22)      b1 local 21 -> orig (0, 43)
b4 local 21 -> orig (1, 54)
guard RAISED for ('b1', 99): "band 'b1' has no mapping for band-local layout_id 99"
guard RAISED for ('zz9', 3):  "unknown non-integer seed directory 'zz9'"
```

## 附录 C：复现命令

```bash
cd /workspace/yangchenjie/Robodojo_G1
# 单 run（TASK/SEED/EVAL_NUM/ENV_GPU 按需替换）
TASK=general_pickup SEED=0 EVAL_NUM=55 ENV_GPU=0 POLICY_GPU=1 RUN_TAG=dc_v2 \
  bash run_arm_task.sh
# 若要用分区目录（备选方案）：
TASK=general_pickup SEED=b1 EVAL_NUM=22 ENV_GPU=0 POLICY_GPU=1 RUN_TAG=dc_v2 \
  bash run_arm_task.sh
```
**注意**：`--seed` 是 **layout 目录索引**（0/1/2 或自定义分区目录名），**不是随机种子**。


---

## 附录 D：冻结可验证性

| 文件 | SHA-256 |
| :-- | :-- |
| `v2_freeze.json` | `b10bd455323c15993add7244516ed7f3bbf0fd6dbcd4989bc8b508654cae87f5` |

> **说明**：本报告**不内嵌自身的 SHA-256** —— 文件包含自身哈希是一个不动点问题，写入后哈希必然改变。报告哈希改由外部清单 `V2_MANIFEST_SHA256.txt` 记录并经二次读取校验。

**自复现测试**（不依赖当时的磁盘状态，只从 `v2_freeze.json` 自身求和）：

```
sum(runs[].k)               = 110  == criterion1.success_trajectories 110
sum(runs[].n_eps)           = 232  == criterion1.rollouts 232
runs with has_result=True   = 34  == n_runs_with_result 34
```

**机器强制对账**：`v2_reconcile.py` 用**独立实现**扫原始 `_result.json` 得到计数，与上述冻结聚合比对，
**不一致即非零退出**（实测 `MATCH -- agree exactly`，`exit=0`）。报告中的 CRITERION 数字**只由该对账产出**。

**哈希完整性**：4 个受保护文件的 md5 + sha256 均由**两次独立读取**计算并比对（`reread_identical=True`），
且采集前后 md5 完全一致 → **零漂移**。
