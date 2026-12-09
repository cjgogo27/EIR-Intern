"""audit_diag.py - flag contaminated records left by the broken-environment window (03:05-03:40Z).

During that window the evaluator's `get_libero_image` signature did not match, every episode raised
inside the step loop and was recorded as a failure after the 10 wait-steps. Such a record has
n_env_steps == num_steps_wait (10) and is instantly identifiable. Valid records always take at least
a full episode.
"""
import glob
import json
import sys

pat = sys.argv[1] if len(sys.argv) > 1 else "/data2/cjtest_beat/rsi/logs/diag_*.jsonl"
for f in sorted(glob.glob(pat)):
    if "arch" in f:
        continue
    bad = 0
    n = 0
    for line in open(f):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        n += 1
        if int(r.get("n_env_steps", 999)) <= 12 and not r.get("success"):
            bad += 1
    print(f"{f.split('/')[-1]:45s} records={n:3d} contaminated={bad:3d}")
