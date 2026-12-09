"""test_env2.py - why can the libero_v interpreter not import libero when PYTHONPATH is set?"""
import os
import subprocess
import sys

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
import launch  # noqa: E402

code = ("import os, sys\n"
        "print('sys.path[:6]=', sys.path[:6])\n"
        "print('PYTHONPATH=', os.environ.get('PYTHONPATH'))\n"
        "print('PYTHONHOME=', os.environ.get('PYTHONHOME'))\n"
        "print('exe=', sys.executable)\n"
        "print('ver=', sys.version.split()[0])\n"
        "print('listdir repo:', os.listdir('/data2/cjtest_beat/repos/LIBERO')[:5])\n"
        "import importlib.util as u\n"
        "print('spec libero:', u.find_spec('libero'))\n")

env = dict(os.environ)
env.update(launch.ENV_EXTRA)
p = subprocess.run([launch.PY, "-c", code], env=env, capture_output=True, text=True)
print(p.stdout)
print("stderr:", p.stderr[-600:])

print("=== now the same thing without ENV_EXTRA (inherit only) ===")
env2 = dict(os.environ)
env2["PYTHONPATH"] = "/data2/cjtest_beat/repos/LIBERO"
p2 = subprocess.run([launch.PY, "-c", "import libero; print('ok', libero.__file__)"],
                    env=env2, capture_output=True, text=True)
print("rc", p2.returncode, p2.stdout.strip(), p2.stderr.strip().splitlines()[-1:] if p2.stderr else "")
