# Large assets

Code lives in this repository; anything above ~20 MB lives on Hugging Face. The links below are the intended layout — update them once the upload finishes.

Expected Hugging Face repo: **`cjgogo27/EIR-Intern`** (private or gated recommended).

| Asset | Size | Original location | Notes / checksum |
|---|---|---:|---|
| `ckpt-99` (Qwen3.5-4B full fine-tune) | 8.5 GB | `ehr123@10.16.10.31:/home/ehr123/models/checkpoint-99` | Only deployable weight. Serve with `model_server.py`, port 18900 |
| `train_swift.jsonl` (1,041 distilled records) | ~40 MB | H200 training output (path not recorded) | sha256 `a50831cadb601d05ea23411bf84a71021f26a8e57b75758a9b8740cd22cbe36d` |
| Guava v13b SFT subset | 40 MB (text) + 3.6 GB (images) | `_guava_data/` | 2,268 episodes, 16 tasks, 15,397 images; sha256 `dd33b7c53016905570d48ad0bfcedc9cd9a8aae9a2add1fcb00718ca4028a26f` |
| Piper dataset (7 tasks) | 766 MB | `guava/Piper_dataset_20261015/` | sampled episodes; `training_ready=false` |
| 947 paired trajectories | 163 GB | `r1@203.160.93.78:/data/alice/cjtest/guava_collection_pair_20261018_v1` | 172 successful / 15 tasks. Do **not** upload raw; export the selected subset |
| Astra collection archive | 118 GB | H200 `/data7t-root/alice/cjtest/piper_storage_20261017_v1/archive` | source corpus of the 1,041 records |
| ENPIRE local copy export | 66 MB | `enpire-piper-export.tar.gz` | code-only copy of `ENPIRE_NEW` |
| ENPIRE full runtime | ~40 GB | `ubuntu@10.16.10.31:/home/ubuntu/ENPIRE-transfer/ENPIRE_NEW` | venv + models + ROS binaries; rebuild from `pyproject.toml`/`uv.lock` instead of uploading |
| DexH13 hand landmark model | 7.8 MB | `DexFingerGuessing/models/hand_landmarker.task` | also fetched by `scripts/fetch_model.sh` |
| Demo videos / screenshots | several GB | workspace `*.mp4` / `*.png` | optional, upload separately |

## What *not* to put on Hugging Face

- The 118 GB / 163 GB raw archives: export only the episodes referenced by `train_swift.jsonl` / the 947-trajectory manifest.
- Anything containing credentials, `server.log`, session exports or personal data.

## Restoring a working copy

1. Clone this repo.
2. Download the assets you need from Hugging Face into the paths above (or edit the configs to point at your local copies).
3. Follow the project README (`projects/*/README.md`) — each one lists the exact commands and the expected directory layout.
