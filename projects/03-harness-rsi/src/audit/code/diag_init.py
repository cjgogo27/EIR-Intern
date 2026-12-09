"""diag_init.py - show the first bytes of every stub __init__.py to find a malformed one."""
import glob
import os

base = "/data2/cjtest_beat/rsi/code/compat"
for f in sorted(glob.glob(os.path.join(base, "**", "__init__.py"), recursive=True)):
    b = open(f, "rb").read(80)
    print(os.path.relpath(f, base), "|", repr(b[:60]))
