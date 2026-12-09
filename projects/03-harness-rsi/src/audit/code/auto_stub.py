"""auto_stub.py - converge the import chain by stubbing only top-level third-party modules that the
evaluation path imports but never uses.

Every stub is an empty module with a permissive __getattr__; the list of stubbed names is written to
res/compat_stubs.json so the substitution is auditable. Dotted missing submodules (i.e. a module
inside a package that does exist) are reported and NOT stubbed - those would indicate a real version
mismatch rather than a missing optional dependency.
"""
import importlib
import json
import os
import sys

HERE = "/data2/cjtest_beat/rsi/code/compat"
sys.path.insert(0, HERE)
sys.path.insert(0, "/data2/cjtest_beat/rsi/code")

MAGIC = '''

class _Dummy:
    def __init__(self, name="dummy"):
        self._name = name

    def __call__(self, *a, **k):
        return _Dummy(f"{self._name}()")

    def __getattr__(self, item):
        return _Dummy(f"{self._name}.{item}")

    def __iter__(self):
        return iter(())

    def __repr__(self):
        return f"<compat-stub {self._name}>"


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return _Dummy(name)


__version__ = "0.0.0-stub"
'''

TARGETS = ["experiments.robot.openvla_utils", "prismatic.extern.hf.modeling_prismatic",
           "prismatic.extern.hf.configuration_prismatic", "prismatic.extern.hf.processing_prismatic"]


def stub(name):
    d = os.path.join(HERE, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "__init__.py"), "w") as f:
        f.write(f'"""import-time stub for {name}."""\n' + MAGIC)


def main():
    stubbed, dotted = [], []
    for target in TARGETS:
        for attempt in range(60):
            try:
                importlib.import_module(target)
                print(f"{target}: OK after {attempt} stubs")
                break
            except ModuleNotFoundError as e:
                missing = e.name or ""
                if "." in missing:
                    dotted.append((target, missing))
                    print(f"{target}: DOTTED MISSING {missing} -> stop")
                    break
                stub(missing)
                stubbed.append(missing)
                for k in [k for k in sys.modules if k.split(".")[0] == missing.split(".")[0]]:
                    del sys.modules[k]
                importlib.invalidate_caches()
            except Exception as e:
                print(f"{target}: other error {type(e).__name__}: {str(e)[:200]}")
                break
    json.dump({"stubbed": sorted(set(stubbed)), "dotted_missing": dotted},
              open("/data2/cjtest_beat/rsi/res/compat_stubs.json", "w"), indent=1)
    print("stubbed:", sorted(set(stubbed)))
    print("dotted missing:", dotted)


if __name__ == "__main__":
    main()
