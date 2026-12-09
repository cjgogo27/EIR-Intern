"""inspect_diag.py - per-episode cost and query counts for one candidate tag."""
import glob
import json
import sys

tag = sys.argv[1]
pat = sys.argv[2] if len(sys.argv) > 2 else f"/data2/cjtest_beat/rsi/logs/diag_{tag}__t*.jsonl"
rows = []
for f in sorted(glob.glob(pat)):
    for line in open(f):
        line = line.strip()
        if line:
            rows.append(json.loads(line))
rows.sort(key=lambda r: (r["task_id"], r["episode_idx"]))
print(f"{len(rows)} records for {tag}")
if rows:
    w = [r.get("wall_s", 0) for r in rows]
    q = [r.get("n_queries", 0) for r in rows]
    s = [r.get("n_env_steps", 0) for r in rows]
    print(f"  wall_s: mean {sum(w)/len(w):.1f} min {min(w):.1f} max {max(w):.1f} "
          f"total {sum(w)/3600:.3f} GPU-h")
    print(f"  queries/episode: mean {sum(q)/len(q):.1f}   env steps: mean {sum(s)/len(s):.1f}")
    print(f"  successes: {sum(1 for r in rows if r['success'])}/{len(rows)}")
    print("  first 5:", [(r["task_id"], r["episode_idx"], round(r.get("wall_s", 0), 1),
                          r.get("n_queries")) for r in rows[:5]])
