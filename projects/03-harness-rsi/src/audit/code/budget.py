"""budget.py - the GPU-hour ledger, computed from the per-episode wall times and the training logs.

GPU-hours are counted the way the delivered phase counted them: the sum of per-episode wall seconds
(one episode occupies one card for its wall time), plus the measured training segment time. Wall
clock under contention inflates this figure, and the inflated figure is the one reported.
"""
import glob
import json
import os
import re

LOGS = "/data2/cjtest_beat/rsi/logs"
CKPT = "/data2/cjtest_beat/rsi/ckpt"


def diag_hours(pattern):
    tot, n = 0.0, 0
    for f in glob.glob(pattern):
        for line in open(f):
            line = line.strip()
            if line:
                r = json.loads(line)
                tot += float(r.get("wall_s", 0.0))
                n += 1
    return tot / 3600.0, n


def main():
    rows = []
    seen = set()
    for f in sorted(glob.glob(f"{LOGS}/diag_*.jsonl")):
        b = os.path.basename(f)
        tag = b.split("__")[0].replace("diag_", "")
        grid = "pilot" if "__rep200__" not in b and "arch" not in b else (
            "rep200" if "__rep200__" in b else "arch")
        key = (tag, grid)
        if key in seen:
            continue
        seen.add(key)
        pat = (f"{LOGS}/diag_{tag}__rep200__t*.jsonl" if grid == "rep200"
               else f"{LOGS}/diag_{tag}__t*.jsonl")
        if "arch" in pat:
            continue
        h, n = diag_hours(pat)
        rows.append((tag, grid, n, h))
    total = 0.0
    print("| what | episodes | GPU-h |")
    print("|---|---|---|")
    for tag, grid, n, h in rows:
        print(f"| `{tag}` ({grid}) | {n} | {h:.3f} |")
        total += h
    # training
    train_h = 0.0
    for f in sorted(glob.glob(f"{LOGS}/train_*.log")):
        ev = [json.loads(l) for l in open(f) if l.startswith("{")]
        saved = [e for e in ev if e.get("event") == "saved"]
        if saved:
            print(f"| training `{os.path.basename(f)[6:-4]}` | {saved[-1]['step']} steps | "
                  f"{saved[-1]['gpu_h']:.3f} |")
            train_h += saved[-1]["gpu_h"]
        else:
            mx = [e for e in ev if e.get("event") in ("max_hours_stop", "schedule_end")]
            last = [e for e in ev if e.get("event") == "step"]
            print(f"| training `{os.path.basename(f)[6:-4]}` (running) | "
                  f"{last[-1]['step'] if last else '?'} steps | n/a |")
    total += train_h
    print(f"| **total measured** | | **{total:.2f}** |")
    print(f"\ntraining GPU-h: {train_h:.2f}; evaluation GPU-h: {total - train_h:.2f}; "
          f"cap 30 GPU-h")


if __name__ == "__main__":
    main()
