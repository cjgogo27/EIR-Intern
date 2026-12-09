"""json_numpy - import-time stub (only dumps/loads are meaningful)."""


class _Dummy:
    def __init__(self, name="dummy"):
        self._name = name

    def __call__(self, *a, **k):
        return _Dummy(self._name + "()")

    def __getattr__(self, item):
        return _Dummy(self._name + "." + item)

    def __repr__(self):
        return f"<compat-stub {self._name}>"


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return _Dummy(name)


def dumps(*a, **k):
    import json
    return json.dumps(*a, **k)


def loads(*a, **k):
    import json
    return json.loads(*a, **k)


__version__ = "0.0.0-stub"
