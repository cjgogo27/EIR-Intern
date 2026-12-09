"""tensorflow_datasets - import-time stub.

The evaluation path never builds a TFDS dataset; it only imports a module that itself imports
`tensorflow_datasets` at module level. The real package is absent from this environment and cannot
be installed (the site-packages tree is not writable for this phase and the disk is 97 % full).
This stub satisfies any attribute/call access so that imports succeed; nothing here is used for
measurement.
"""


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
        return f"<tfds-stub {self._name}>"


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return _Dummy(name)


def builder(*a, **k):
    raise RuntimeError("tensorflow_datasets stub: dataset building is not available")


__version__ = "0.0.0-stub"
