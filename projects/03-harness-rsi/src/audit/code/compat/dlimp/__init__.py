"""dlimp - import-time stub with real class objects.

The evaluation path never touches a dlimp dataset. Two things are needed at import time only:
`dlimp.DLataset` must exist as a *class* (it is used as a base class in type definitions inside
prismatic's RLDS dataset module) and attribute lookups must not raise. Nothing here is used for
measurement.
"""


class DLataset:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, item):
        return _Dummy(f"DLataset.{item}")


class DLatasets:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, item):
        return _Dummy(f"DLatasets.{item}")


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
        return f"<dlimp-stub {self._name}>"


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return _Dummy(name)


__version__ = "0.0.0-stub"
