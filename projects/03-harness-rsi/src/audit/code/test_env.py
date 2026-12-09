"""test_env.py - does a child spawned exactly the way launch.py spawns shards inherit PYTHONPATH?"""
import os
import subprocess
import sys

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
import launch  # noqa: E402

print("parent PYTHONPATH:", os.environ.get("PYTHONPATH"))
print("ENV_EXTRA PYTHONPATH:", launch.ENV_EXTRA.get("PYTHONPATH"))
env = dict(os.environ)
env.update(launch.ENV_EXTRA)
print("child env PYTHONPATH:", env.get("PYTHONPATH"))
code = ("import os, sys\n"
        "print('CHILD PYTHONPATH=', os.environ.get('PYTHONPATH'))\n"
        "import libero\n"
        "print('libero ok', libero.__file__)\n")
for i in range(3):
    p = subprocess.run([launch.PY, "-c", code], env=env, capture_output=True, text=True)
    print(f"run {i}: rc={p.returncode}")
    print(" ", p.stdout.strip().replace("\n", " | ")[:300])
    if p.returncode:
        print("  stderr:", p.stderr.strip().splitlines()[-1][:200])
print("PY =", launch.PY, "exists:", os.path.exists(launch.PY))
print("libero_v python realpath:", os.path.realpath(launch.PY))
