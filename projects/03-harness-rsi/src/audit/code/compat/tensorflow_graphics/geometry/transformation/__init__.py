"""import-time stub for tensorflow_graphics/geometry/transformation (see make_compat.py)."""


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
