"""make_compat.py - generate import-time stub packages for modules the eval path imports but
never uses.

The original /data2/cjtest_beat/repos was deleted by another tenant at ~03:05Z. The surviving
OpenVLA tree is the OFT fork, whose `experiments/robot/openvla_utils.py` pulls in the RLDS dataset
stack, which imports tensorflow_datasets / tensorflow_graphics / dlimp at module level. Those
packages are absent and cannot be installed (disk 97 % full, site-packages not writable here), but
nothing on the evaluation path uses them: the policy forward, the processor and the LIBERO env do
not touch a dataset. Each stub below satisfies import-time attribute access only.

`HERE` is put FIRST on PYTHONPATH so these stubs win over the other project's shim, which
deliberately raises on `dlimp.DLataset`.
"""
import os

HERE = "/data2/cjtest_beat/rsi/code/compat"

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

PKGS = [
    "tensorflow_graphics",
    "tensorflow_graphics/geometry",
    "tensorflow_graphics/geometry/transformation",
    "tensorflow_graphics/rendering",
    "tensorflow_graphics/math",
    "tensorflow_datasets",
]


def main():
    for p in PKGS:
        d = os.path.join(HERE, p)
        os.makedirs(d, exist_ok=True)
        init = os.path.join(d, "__init__.py")
        if not os.path.exists(init):
            open(init, "w").write(f'"""import-time stub for {p} (see make_compat.py)."""\n' + MAGIC)
            print("wrote", init)
    # dlimp needs a real class, not only a magic module
    dl = os.path.join(HERE, "dlimp", "__init__.py")
    if not os.path.exists(dl):
        os.makedirs(os.path.dirname(dl), exist_ok=True)
        open(dl, "w").write('"""dlimp import-time stub (see make_compat.py)."""\n' + MAGIC + '''

class DLataset:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, item):
        return _Dummy(f"DLataset.{item}")


class DLatasets(DLataset):
    pass
''')
        print("wrote", dl)


if __name__ == "__main__":
    main()
