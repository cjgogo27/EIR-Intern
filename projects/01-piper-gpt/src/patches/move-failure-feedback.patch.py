#!/usr/bin/env python3
"""Make arm.move() report *whether it actually got there*.

PROBLEM
-------
`RobotArm.move()` returns the literal string "success" unconditionally.  It never
checks the achieved pose, and the IK/control path can miss by hundreds of
millimetres (measured: a target 0.47 m out of reach silently "succeeded" while the
TCP stopped 471 mm short -- see the PiPER section of Guava??????.md).  Because
`tools.move()` returns the same string, the model has no way to tell a good move
from a failed one, and the resulting episodes fail with no diagnostic.

FIX
---
After commanding the joints, read the achieved EEF pose back and compare it with
the requested one.  Record the result on the arm (`last_move_error_m`,
`last_move_ok`) and have `tools.move()` include it in its JSON return, so the model
can see the miss.  A miss beyond `move_error_tolerance_m` also prints a warning.

This is purely additive: the return value stays "success" so existing callers and
the action schema are unchanged.

USAGE
-----
    python3 move-failure-feedback.patch.py /path/to/guava-release [--dry-run]
"""
from __future__ import annotations

import argparse
import py_compile
import shutil
import sys
from pathlib import Path

CONFIG_OLD = """    motion_debug: bool = False
    \"\"\"Print IK target/FK and joint-controller tracking residuals each move.\"\"\"
"""
CONFIG_NEW = """    motion_debug: bool = False
    \"\"\"Print IK target/FK and joint-controller tracking residuals each move.\"\"\"
    move_error_tolerance_m: float = 0.005
    \"\"\"A `move()` whose achieved TCP misses the request by more than this is
    reported as a failure (the arm then sets `last_move_ok = False` and
    `tools.move()` returns the measured error).  The IK/control path can miss by
    hundreds of millimetres when a target is out of reach, without raising.\"\"\"
"""

ARM_OLD = """        return \"success\"

    def _move_to_joints(self, target: np.ndarray, tolerance: float = 0.02, max_steps: int = 100) -> None:
"""

ARM_NEW = """        # Verify we actually got there.  The IK/control path can converge far from
        # the request (e.g. an out-of-reach target) without raising, so record the
        # miss instead of reporting success blindly.
        achieved, _ = self.env.eef_pose_base()
        self.last_move_error_m = float(np.linalg.norm(np.asarray(achieved, dtype=np.float64) - target))
        self.last_move_target = np.asarray(target, dtype=np.float64).copy()
        tol = float(getattr(self.cfg, "move_error_tolerance_m", 0.005))
        self.last_move_ok = bool(self.last_move_error_m <= tol)
        if not self.last_move_ok:
            print(f"  [move] MISSED target by {self.last_move_error_m * 1000:.1f} mm "
                  f"(tolerance {tol * 1000:.1f} mm): requested {np.round(target, 4).tolist()} "
                  f"achieved {np.round(achieved, 4).tolist()}", flush=True)
        elif getattr(self.cfg, "motion_debug", False):
            print(f"  [move] reached target within {self.last_move_error_m * 1000:.2f} mm", flush=True)

        return \"success\"

    def _move_to_joints(self, target: np.ndarray, tolerance: float = 0.02, max_steps: int = 100) -> None:
"""

MOVE_TOOL_OLD = '''def move(ctx: ToolContext, target_position: list[float]) -> str:
    """Move gripper TCP to [x,y,z] target (robot base frame), keeping orientation."""
    return ctx.arm.move(target_position)
'''

MOVE_TOOL_NEW = '''def _move_feedback(ctx: ToolContext, result: str) -> str:
    """Report whether the move actually landed, not just that it was commanded.

    `RobotArm.move()` can converge hundreds of millimetres short of the request
    (out-of-reach target) without raising, so surface the measured miss to the
    model instead of an unconditional "success".
    """
    ok = getattr(ctx.arm, "last_move_ok", None)
    err = getattr(ctx.arm, "last_move_error_m", None)
    if ok is None:
        return result
    out = {"move": result, "landed": bool(ok)}
    if err is not None:
        out["error_m"] = round(float(err), 5)
    if not ok:
        out["warning"] = (
            "target not reached - the arm stopped short. The target is probably "
            "outside this robot's reachable workspace; re-read the object pose and "
            "choose a closer target.")
    return json.dumps(out)


def move(ctx: ToolContext, target_position: list[float]) -> str:
    """Move gripper TCP to [x,y,z] target (robot base frame), keeping orientation."""
    return _move_feedback(ctx, ctx.arm.move(target_position))
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    repo = a.repo.resolve()
    if not (repo / "guava/robot/arm.py").is_file():
        print(f"ERROR: {repo} is not a guava-release checkout", file=sys.stderr)
        return 2

    edits = [
        ("guava/config.py", CONFIG_OLD, CONFIG_NEW, "move_error_tolerance_m"),
        ("guava/robot/arm.py", ARM_OLD, ARM_NEW, "verify move()"),
        ("guava/tools/tools.py", MOVE_TOOL_OLD, MOVE_TOOL_NEW, "report move() miss"),
    ]
    staged, originals, plan = {}, {}, []
    for rel, old, new, label in edits:
        p = repo / rel
        if p not in originals:
            originals[p] = p.read_text(encoding="utf-8")
            staged[p] = originals[p]
        n = staged[p].count(old)
        if n != 1:
            print(f"ERROR: [{label}] {rel}: expected 1 occurrence, found {n}.", file=sys.stderr)
            if n == 0 and new.strip() and new.strip() in staged[p]:
                print("       (already applied?)", file=sys.stderr)
            return 1
        staged[p] = staged[p].replace(old, new, 1)
        plan.append((rel, label))

    if a.dry_run:
        print(f"dry-run OK: {len(plan)} edits match uniquely")
        for rel, label in plan:
            print(f"  {rel}  ({label})")
        return 0

    for p in originals:
        b = p.with_suffix(p.suffix + ".pre-movefail-patch")
        if not b.exists():
            shutil.copy2(p, b)
            print(f"backup -> {b.relative_to(repo)}")
    for p in originals:
        p.write_text(staged[p], encoding="utf-8")
    print(f"wrote {len(originals)} files ({len(plan)} edits)")
    for p in originals:
        try:
            py_compile.compile(str(p), doraise=True, cfile=str(p) + ".pyc-check")
        except py_compile.PyCompileError as exc:
            print(f"ERROR: {p.relative_to(repo)} does not compile:\n{exc}", file=sys.stderr)
            return 1
        finally:
            Path(str(p) + ".pyc-check").unlink(missing_ok=True)
    print("OK: all edited files compile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())