# 四卡实验运行手册（TRIDENT / RSI 认证架构）

本手册供一台 Linux x86_64 多卡机器上的操作者使用。命令从项目根目录执行。默认项目放在 `/data2/cjtest_beat/rsi`。**只运行一个调度器**；GPU lane 固定分工，每条 lane 内按依赖顺序运行，每张卡同一时刻最多一个进程。

仓库不含数据集、模型权重与运行结果，按本手册准备外部资产。

## 实验范围和排程

| 组 | 任务 | 并行和依赖 |
| --- | --- | --- |
| `base` | OpenVLA 基线复现、OFT 复现（25k / 60k 检查点），10 任务 × 50 回合，seed 7 | 可并行；各占一卡 |
| `cert` | 认证机制操作特性：真阳性（3 组反转恢复）、假阳性（实测零假设重采样）、两级筛选→认证 | 依赖 `base` 的冠军检查点 |
| `axis` | 三轴消融：仅 Model / 仅 Harness / 仅 Env / 三轴联合 | 依赖 `base`；各轴独立可并行 |
| `lineage` | 谱系认证：弱起点（30k/60k）出发，逐代累积，认证"第 k 代 vs 祖先" | 依赖 `base` 的弱检查点；串行链 |
| `meta` | 有界元层：bandit 只调族预算分配，元改动由外层认证接受 | 依赖 `lineage` 产物 |
| `bench2` | 第二 benchmark：LIBERO-Spatial（MDE 5.49pp）、LIBERO-Plus 相机/机器人维度 | 与 `lineage` 并行；需新数据 |

### 固定 GPU 分工

| GPU | 固定任务 | 队列规模 |
| --- | --- | ---: |
| GPU0 | `base` 的 OFT 训练与检查点评测 | 6 |
| GPU1 | `cert` 全部（真/假阳性、两级认证） | 9 |
| GPU2 | `axis` 四轴消融 + `bench2` Spatial | 12 |
| GPU3 | `lineage` 谱系链 + `meta` 元层 | 8 |

任务在任务图中带明确 `gpu` 字段，调度器不会把某条 lane 的任务挪到其他卡。各 lane 任务数不代表同等耗时：GPU0 是 7B 训练、GPU2 是 500 回合评测为主。**先跑 smoke 记录每 episode 秒数再估算**（本机实测 LIBERO-Long 约 81 秒/episode，含 409 环境步）。

资产缺失的任务记为 `blocked`，其余照常运行；初次启动建议 `--allow-blocked`。标准完成标志是输出目录中的 `completed.json`；smoke 不计入正式结果。

## 1. 主机和目录准备

需要 Ubuntu 22.04/24.04、支持 CUDA 12.6 的驱动、**至少 4 张 ≥ 80 GB 显存**的卡、≥128 GB 内存、≥500 GB 磁盘。

```bash
df -h /data2                      # 本机 /data 已满，一律写 /data2
nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv
uptime                            # load > 100 时不要启动训练
```

**目录约定**

```
/data2/cjtest_beat/
  repos/{openvla,LIBERO}        代码（会被其他租户删除，必须自留副本）
  envs/libero_v                 运行环境（不可用 sibyl_skill-mobility 代替）
  oft/                          OFT 复现（检查点、逐 episode 记录）
  rsi/{e0,v2,design,plan,plan2} RSI 实验、设计审计、计划
```

## 2. Python 环境

**必须用 `/data2/cjtest_beat/envs/libero_v`**：transformers 4.40.1、numpy 1.24.4、timm 0.9.10、draccus 0.8.0、mujoco 2.3.7、robosuite 1.4.1。`sibyl_skill-mobility` 缺 timm/mujoco/robosuite，**跑不起来**。

```bash
source /data2/cjtest_beat/envs/libero_v/bin/activate
export PYTHONPATH=/data2/cjtest_beat/repos/openvla:/data2/cjtest_beat/repos/LIBERO
export LIBERO_CONFIG_PATH=/data2/cjtest_beat/rsi/e0/repos/LIBERO/libero/libero
```

## 3. 模型、数据和检查点资产

| 资产 | 位置 | 校验 |
| --- | --- | --- |
| OpenVLA-7B 检查点 | HF 缓存 | 三个 LIBERO 微调版，每个约 15 GB |
| LIBERO 演示 | `rsi/ref/demos` | h5py 打开数 demo，**不要只看文件大小** |
| OFT 冠军检查点 | `oft/ckpt/step_25000.pt` | sha256 76d22313…，76.40% |
| 弱起点检查点 | `oft/ckpt/step_30000.pt` | 用作谱系起点 |
| 归档基线 | `oft/res/*.jsonl` | 500 条唯一 `(task_id, episode_idx)`，258 成功 |

**初始状态只有 50 个/任务**（`<task>.init` 形状 (50,k)），所以配对上限 = 10 × 50 = **500**，不存在第 501 个状态。

## 4. smoke 与队列预览

```bash
python code/smoke.py --bench long --episodes 2      # 期望 ~2 分钟
python code/check_preproc.py                        # 必须 ALL_PASS，否则停
python code/queue.py --root outputs/run_$(date +%m%d) --dry-run
```

`check_preproc.py` 校验：训练变换 == 评测 `get_libero_image` 逐位相等、180° 翻转生效、`build_inputs_eval` 与 `vla_tools.build_inputs` 逐位相等、训练像素路径与检查点自带 `PrismaticImageProcessor` 相等。**曾经抓出骨干前 3 通道用了 ImageNet 均值方差而非 0.5 的 bug。**

## 5. 启动和监控

```bash
nohup python code/queue.py --root outputs/run_$(date +%m%d) --allow-blocked > logs/driver.log 2>&1 &
tail -f logs/driver.log
```

**守护进程**：每 120 秒校验交付文件哈希；发现被删/被改立即从 `rsi/ref` 恢复。其他租户会删 `/data2/cjtest_beat/repos` 并对 `train_oft.py` 做 pkill 清扫——**训练脚本用改名副本**，且基础设施杀进程不计入科学中止预算。

## 6. 显存与耗时安排

- 7B 策略推理显存约 15.6 GB；训练 LoRA r=32 时约 60–70 GB，**要求单卡 >80 GB 且空闲**
- 实测：LIBERO-Long **81.1 秒/episode**（409 环境步）；500 回合 ≈ **11.3 GPU 小时**
- batch 32 时 **0.95–1.28 秒/步**；75k 步 ≈ 24–27 GPU 小时
- **不要在一张卡上同时训练和评测**——已被实证过：并发把它从 0.95 拖到 1.55 秒/步

四卡只增加墙钟并行度，不减少总 GPU 时数。

## 7. 结果汇总

仅当每个实验目录出现 `completed.json` 后再汇总：

```bash
python code/summarize.py --root outputs/run_$(date +%m%d) --output outputs/run_$(date +%m%d)/summary
```

汇总跳过 smoke 与未完成项。**写入论文前核对**：配对数是否 500 全配、`(task_id, episode_idx)` 有无重复、CI 是按回合还是按任务重采样、MDE 是否按该候选自己的 `p_d` 计算、**是否用了 teacher-forced L1 选检查点（绝对禁止，已四次反向）**。

## 可直接运行的边界

代码与队列可迁移，但首次运行仍需操作者提供：四卡环境、模型快照、LIBERO 演示与初始状态、归档基线记录。**下列资产缺失即视为 blocked，不得计入结果**：

- LIBERO-Plus 数据（第二 benchmark 依赖）
- CALVIN 移植（可选第三家族）

只有 smoke 与真实权重评测全部通过后，才可称该机器上的完整矩阵就绪。