"""summary.py - one line per scored candidate: n, delta, CI, MDE, both rules."""
import glob
import json

for p in sorted(glob.glob("/data2/cjtest_beat/rsi/res/stats_*.json")):
    d = json.load(open(p))
    v = d["vs_champion"]
    mde = d.get("mde80_pp")
    print(f"{d['id']:16s} n={v['n']:3d} champ={v['base']:3d} cand={v['arm']:3d} "
          f"delta={v['delta_pp']:+7.2f} CI=[{v['boot_ci_pp'][0]:+7.2f},{v['boot_ci_pp'][1]:+7.2f}] "
          f"p={v['mcnemar_p']:.3g} p_d={v['discordance']:.3f} "
          f"MDE={'n/a' if mde is None else f'{mde:.1f}'} "
          f"GR={'PROMOTE' if d['PROMOTE'] else 'reject'} NV={'promote' if d['PROMOTE_NAIVE'] else 'reject'}")
