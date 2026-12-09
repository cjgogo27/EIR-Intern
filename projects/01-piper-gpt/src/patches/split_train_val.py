#!/usr/bin/env python3
"""Split scored SFT jsonl into train/val WITHOUT parent-trajectory leakage.

WHY
---
Perturbation branches are continuations of a parent rollout: a branch record
shares its parent's prefix, system prompt and most of its turns.  Splitting such
records i.i.d. puts the same situation on both sides of the split and inflates
validation.  `guava/collection/branch.py` already records the linkage
(`metadata.branch.parent_path` / `parent_sha256`); nothing consumed it for
splitting, so this script does.

Grouping rule
-------------
* A branch record is grouped by its `metadata.branch.parent_sha256`.
* Any other record is its own group (keyed by its `id`).
All records of a group land on the same side.

Usage
-----
    python3 scripts/split_train_val.py DATA.jsonl [--val-frac 0.15] [--seed 13]
                                                  [--out-prefix DATA]
Writes DATA.train.jsonl / DATA.val.jsonl and prints the group accounting.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def group_key(record: dict, line_no: int) -> str:
    md = record.get("metadata") or {}
    if isinstance(md, str):
        try:
            md = json.loads(md)
        except Exception:
            md = {}
    branch = md.get("branch") or {}
    parent = branch.get("parent_sha256")
    if parent:
        return f"parent:{parent}"
    rid = record.get("id")
    if rid:
        return f"id:{rid}"
    return f"line:{line_no}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", type=Path)
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--out-prefix", type=Path, default=None)
    a = ap.parse_args()
    if not a.data.is_file():
        print(f"ERROR: {a.data} is not a file", file=sys.stderr)
        return 2
    if not 0.0 < a.val_frac < 1.0:
        print("ERROR: --val-frac must be in (0,1)", file=sys.stderr)
        return 2

    groups: dict[str, list] = {}
    lines = a.data.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        rec = json.loads(line)
        groups.setdefault(group_key(rec, i), []).append(rec)

    # Deterministic, content-derived shuffle so the split is reproducible on any
    # machine without depending on file order.
    def rank(key: str) -> str:
        return hashlib.sha256(f"{a.seed}:{key}".encode()).hexdigest()

    ordered = sorted(groups, key=rank)
    n_groups = len(ordered)
    n_val_groups = max(1, int(round(n_groups * a.val_frac))) if n_groups > 1 else 0
    val_keys = set(ordered[:n_val_groups])

    train, val = [], []
    for key in ordered:
        (val if key in val_keys else train).extend(groups[key])

    prefix = a.out_prefix or a.data
    train_path = Path(str(prefix) + ".train.jsonl") if a.out_prefix else \
        a.data.with_suffix(".train.jsonl")
    val_path = Path(str(prefix) + ".val.jsonl") if a.out_prefix else \
        a.data.with_suffix(".val.jsonl")
    train_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in train),
                          encoding="utf-8")
    val_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in val),
                        encoding="utf-8")

    n_branch = sum(1 for k in groups if k.startswith("parent:"))
    print(f"records      : {len(train) + len(val)}")
    print(f"groups       : {n_groups}  (branch-parent groups: {n_branch})")
    print(f"train        : {len(train)} records / {n_groups - n_val_groups} groups -> {train_path}")
    print(f"val          : {len(val)} records / {n_val_groups} groups -> {val_path}")
    # leakage self-check: no parent key may appear on both sides
    t_keys = {group_key(r, -1) for r in train}
    v_keys = {group_key(r, -1) for r in val}
    overlap = t_keys & v_keys
    print(f"leakage check: {'CLEAN - no group on both sides' if not overlap else f'FAIL {sorted(overlap)[:3]}'}")
    return 0 if not overlap else 1


if __name__ == "__main__":
    raise SystemExit(main())