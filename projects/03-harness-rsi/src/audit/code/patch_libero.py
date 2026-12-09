"""patch_libero.py - the one compatibility patch the restored LIBERO clone needs.

`libero/libero/benchmark/__init__.py` calls `torch.load(init_states_path)` with no `weights_only`
argument. This environment has torch >= 2.6, where that default flipped to True, and the
`.pruned_init` files are pickled numpy arrays, so the call raises `UnpicklingError`. The original
checkout under /data2/cjtest_beat/repos (deleted by another tenant at 03:05Z) had been patched the
same way - every archived episode was produced through a working `get_task_init_states`.

The patch is asserted to match exactly once and to change nothing else.
"""
import sys

P = "/data2/cjtest_beat/rsi/ref/repos/LIBERO/libero/libero/benchmark/__init__.py"
OLD = "init_states = torch.load(init_states_path)"
NEW = "init_states = torch.load(init_states_path, weights_only=False)"


def main():
    s = open(P).read()
    n = s.count(OLD)
    if n == 0 and NEW in s:
        print("already patched")
        return
    if n != 1:
        raise SystemExit(f"expected exactly 1 match, found {n}")
    open(P, "w").write(s.replace(OLD, NEW))
    print("patched", P)
    print("verified:", NEW in open(P).read())


if __name__ == "__main__":
    main()
