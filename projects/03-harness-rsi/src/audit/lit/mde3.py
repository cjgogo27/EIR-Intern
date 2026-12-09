import sys
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
from power_long import mde
for pd in (0.41, 0.33, 0.82, 0.42, 0.34):
    print(pd, None if mde(60, pd) is None else round(mde(60, pd), 2))