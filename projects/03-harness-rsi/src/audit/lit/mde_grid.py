import sys, json
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
from power_long import mde
rows = []
for n in (60, 100, 200, 400, 500):
    for pd in (0.06, 0.08, 0.10, 0.117, 0.133, 0.15, 0.20, 0.30, 0.384):
        m = mde(n, pd)
        rows.append({"n": n, "p_d": pd, "mde_pp": (None if m is None else round(m, 2)),
                     "max_pp": round(100 * pd, 1),
                     "window_pp": (None if m is None else round(100 * pd - m, 1))})
json.dump(rows, open("/data2/cjtest_beat/rsi/design/_lit/mde_grid.json", "w"), indent=1)
for r in rows:
    print(r["n"], r["p_d"], r["mde_pp"], r["max_pp"], r["window_pp"])