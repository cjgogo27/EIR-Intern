# 02 · Astra 蒸馏（数据 + ckpt）

用闭源教师 **GPT-6 Astra** 产生 Piper 操作轨迹与决策，筛选后做**全参 SFT**，把能力蒸馏进 **Qwen3.5-4B**，产出可上真机的 `ckpt-99`。

## Data

| 项 | 值 |
|---|---|
| 训练记录 | **1,041 条**（667 base + 374 branch），17 个 batch，7 个任务 |
| 逐任务 | can_in_bin 200 / red_objects 198 / apple_juice 178 / remove_cube 165 / close_drawer 147 / push_basket 82 / shell_game 71 |
| 候选 → 通过 | 1,148 → 1,041（丢弃 107 条 = 9.3%）；条件 = native success + 结构合法 + 完整会话 |
| 人工复核 | 200 approved / 724 unreviewed / 90 needs-review / **27 rejected**（rejected 仍全部入训，`historical_review_gate=bypassed`） |
| 格式 | 对话式 SFT：system（坐标约定+交互循环）→ user（图+任务）→ assistant（`<think>` + 一个 tool call） |

## Training

| 项 | 值 |
|---|---|
| 基座 | `Qwen/Qwen3.5-4B` @ `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` |
| 方式 | 全参（`tuner_type=full`），冻结 `model.visual` 与 `model.visual.merger` |
| 有效批 | 1 × grad_accum 4 × world_size 8 = **32** |
| 序列 | 32,768，packing=false，truncation=delete |
| 超参 | lr 1e-5，cosine + 5% warmup，3 epoch，adamw_torch_fused，bf16，flash-attn 2 |
| 步数 / 耗时 | **99 optimizer steps**，9,446 s ≈ 2.62 h |
| loss | 1.2261 → 0.1670（grad_norm 82.6 → 1.4） |
| 验证集 | **无**（`split_dataset_ratio=0.0`） |

逐 step 记录：`reproducibility/recorded_sft_configuration.json`（含 9 个源产物 sha256）。

## Results

| 口径 | 值 |
|---|---|
| 仿真 Base（Qwen3.5-4B + H0） | 33/450 = **7.33%** |
| 仿真 SFT（ckpt-99 + H0） | 137/450 = **30.44%**（归档口径）；论文 headline 为 150/450 = 33.33% |
| 教师 GPT-6 Astra | 311/450 = **69.11%** |
| 完整系统（构造对照） | 57.11%（257/450） |
| 真机 | 6/24 = 25.00% → **11/24 = 45.83%** |

⚠️ **137 vs 150 两个 SFT 口径同时存在**，逐任务数也不一致；`results/editorial/DISTILLATION_DATA_NOTE.zh.md` 记录了取舍。接手的同学先对账，再引用。

## Layout

```
reproducibility/     recorded_sft_configuration.json / sft_inclusion_audit.json / generator_schema.txt /
                     generator_payload_template.json / recompute_statistics.py / README
paper_sections/      appendix.tex（1,148→1,041 过滤规则、27 条 rejected 入训原文）/ result_status.tex /
                     generator_details.tex / review_clarifications.tex
paper_tables/        data.tex / supplement（data_yield、training_seeds、external）
results/             per_task.tex、actual_counts.json、astra_collection_audit.json、editorial 说明
data_meta/           Guava v13b 的 summary / manifest / provenance / image_index（无图片）
docs/                TERM 补充材料中文翻译、模拟审稿报告
```

## Reproduce

1. 从 Hugging Face 取 `train_swift.jsonl`（sha256 `a50831ca…`）与 `ckpt-99`（见根目录 `DATA.md`）。
2. 核对 `reproducibility/sft_inclusion_audit.json` 的 1,041 条与 `training_file_sha256`。
3. 用 `recorded_sft_configuration.json` 的 `args` 复跑（8×H200，99 步）。
4. 起推理：服务器 `python model_server.py`（OpenAI 兼容，端口 18900），再按 01 项目的方式接真机。

## Caveats

- 27 条 rejected + 724 条未复核 + 无验证集 + 99 步就停：审稿人 R2/R3 的主要攻击点。要重训先做 review-cleaned 对照（1,014 条）。
- 教师 prompt 与解码参数没有留存（论文自认），教师基线事实上的不可复现。
- 17 个 batch 只有 2 个有 ledger（v1 150/245、v2 73/135）。
- `paper_sections/result_status.tex` 自认 45.33% / 57.11% 等属 constructed comparison，只有 Base/SFT/Astra 三个计数是原生数。

数据与权重：见 `DATA.md`。
