# EIR-Intern

Six embodied-AI projects from a 12-week internship (2026-09-17 → 2026-12-09): a GPT-driven Piper arm, distillation into a 4B policy, harness self-evolution experiments, a PaXini dexterous-hand stack, a WebXR teleoperation layer, and a half-humanoid (EHR21G) workbench built on NVIDIA ENPIRE.

This repository contains **code, configs, small evidence files and hand-off docs**. Datasets, checkpoints and videos are on Hugging Face — see [DATA.md](DATA.md).

> Internal work archive. Contains references to company infrastructure and unpublished paper material. Keep private; do not redistribute.

## Projects

| # | Project | What it is | Status |
|---|---|---|---|
| 01 | [Piper GPT](projects/01-piper-gpt) | Guava harness ported from Panda to AgileX PiPER: simulator integration, real-robot adapter + control panel, 20-case evidence, grasp experiments | Tool level verified; task level 0 success; real-robot calibration invalid |
| 02 | [Astra distill](projects/02-astra-distill) | 1,041 teacher trajectories (GPT-6 Astra) → full-parameter SFT of Qwen3.5-4B → `ckpt-99` | Trained (99 steps); sim 7.33% → 30.44%, real 25% → 45.83% |
| 03 | [Harness RSI](projects/03-harness-rsi) | Recursive self-improvement of the agent harness: paired statistics, guardrails, LIBERO and PRO-600 experiments | Research complete; mostly negative results, documented |
| 04 | [DexH13](projects/04-dexh13) | Driver + games + web console + teleop recording + force grasp + 1,140-point tactile for a PaXini DexH13 hand | Working stack |
| 05 | [VR PICOFinger](projects/05-vr-picofinger) | PICO/Quest WebXR hand tracking → dexterous hand, no APK/Unity/ROS | Working, tested on PICO 4 Ultra |
| 06 | [Enpire EHR21](projects/06-enpire-ehr21) | EICaP workbench on top of ENPIRE: Piper real-robot stack + EHR21G half-humanoid simulation (MotionStream) | Feedback + mode service + bounded probes; no grasping yet |

## Repository layout

```
.
├── README.md
├── DATA.md                     # large assets and where they live
├── docs/handoff/               # internship hand-off report (Chinese), storage report, server map
└── projects/
    ├── 01-piper-gpt/
    │   ├── README.md
    │   ├── src/                # control panel, patches, guava source snapshot
    │   ├── docs/               # design / migration / real-robot audit documents
    │   └── evidence/           # 20-case audit, grasp baseline, runs
    ├── 02-astra-distill/
    │   ├── README.md
    │   ├── reproducibility/    # SFT config + data inclusion audit + generator schema
    │   ├── paper_sections/     # appendix / result status / generator details
    │   ├── results/            # per-task tables, plot data, editorial notes
    │   └── data_meta/          # dataset manifests (no images)
    ├── 03-harness-rsi/
    │   ├── README.md
    │   ├── src/                # rsi_work, audit harness, harness check, whale/svrg/trident
    │   ├── server/             # results / preregistration fetched from the training server
    │   └── results/            # rsi_RESULTS.md, validation, randk curves
    ├── 04-dexh13/              # driver package, games, web console, lessons, docs
    ├── 05-vr-picofinger/       # xr_server.py, xr.html, protocol.py
    └── 06-enpire-ehr21/        # enpire forge (piper/ehr21), tools, outputs, configs
```

## Quick start

Each project README has the exact commands. The short version:

- **01 Piper GPT** — real-robot panel: `python server.py --port 18733 --deployment deployment.json --runs runs` (Linux + SocketCAN; see README for the calibration warning).
- **02 Astra distill** — read `reproducibility/recorded_sft_configuration.json` and `sft_inclusion_audit.json`; training was 8×H200, full fine-tune, 99 steps.
- **03 Harness RSI** — scripts expect the remote LIBERO/OFT environment; `src/rsi_work/` is the loop, `src/audit/` is the statistical guardrail.
- **04 DexH13** — `pip install -r requirements.txt && python3 scripts/check_env.py && python3 web/app.py`.
- **05 VR PICOFinger** — `python3 xr_server.py` over HTTPS, open `https://<host>:8443/xr` in the headset.
- **06 Enpire** — `bash tools/start_workbench.sh` → `http://127.0.0.1:18734` (Ubuntu 22.04 + uv; see README).

## What is not in this repository

- Virtual environments, `node_modules`, caches, model weights, datasets and videos.
- 600+ session transcripts from the original workspace (they contain credentials and unrelated personal data).
- Any credentials: every password/API key in the copied documents has been redacted (`REDACTED` / `<ask the owner>`). Server addresses are kept because the hand-off doc needs them.

## Provenance

- 04 and 05 are also mirrored at `github.com/cjgogo27/DexFingerGuessing` and `github.com/cjgogo27/PICOFinger`; this repo keeps a snapshot without `.git`.
- 01 is based on [hdacnw/guava-release](https://github.com/hdacnw/guava-release); 06 is based on [NVlabs/ENPIRE](https://github.com/NVlabs/ENPIRE).
- Paper material in 02/03 relates to a submission under review; treat it as confidential.

## Reading order

1. `docs/handoff/01_交接总文档.md` — the full hand-off (Chinese, 22 pages): what was done, what is blocked, what to do next.
2. The README of the project you care about.
3. `DATA.md` if you need weights or data.
