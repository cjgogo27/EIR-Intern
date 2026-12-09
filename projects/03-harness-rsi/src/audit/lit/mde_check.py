import sys
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
from power_long import mde, power
for pd in (0.06, 0.10, 0.117, 0.133, 0.20, 0.28, 0.34, 0.384, 0.44, 0.783):
    print("p_d", pd, "mde60", mde(60, pd), "mde50", mde(50, pd))
print("check H07 (p_d_first 0.28):", mde(60, 0.28))
print("check H01 (p_d_first 0.44):", mde(60, 0.44))
print("check H12 (p_d 0.783):", mde(60, 0.783))