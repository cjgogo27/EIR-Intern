#!/usr/bin/env python3
"""Clamp `align(position="top")` to the robot's straight-down reach.

WHY
---
Measured closed-loop on the AgileX PiPER (command with `arm.move()`, then read back
`eef_pose_base()`), the tool can only be held straight down for table heights
z <= ~0.15 m.  Above that the pose is unreachable and the commanded point is missed
by tens of millimetres *without any error being raised*:

    clearance   target z   |eef-target|
    small (0.05)   0.15 m     0.98 mm
    medium(0.08)   0.18 m    16.57 mm
    large (0.15)   0.25 m    59.37 mm   <-- silent 6 cm miss

The upstream system prompt tells the model to use `large` clearance when carrying a
large object, which on the PiPER therefore produces a silently wrong move.  This
patch adds a robot-specific cap and makes `align()` clamp and *report* it.

USAGE
-----
    python3 align-downward-cap.patch.py /path/to/guava-release [--cap 0.15] [--dry-run]

Apply after piper-integration.patch.py.  Backs up as `*.pre-tcpcap-patch`.
"""
from __future__ import annotations

import argparse
import py_compile
import shutil
import sys
from pathlib import Path

CONFIG_IMPORT_OLD = """from __future__ import annotations
from dataclasses import dataclass, field
"""
CONFIG_IMPORT_NEW = """from __future__ import annotations
import os
from dataclasses import dataclass, field
"""

CONFIG_OLD = "    tcp_offset: list[float] = field(default_factory=lambda: [0.0, 0.0, -0.097])\n"

CONFIG_NEW = '''    tcp_offset: list[float] = field(default_factory=lambda: [0.0, 0.0, -0.097])
    max_downward_z: float | None = field(
        default_factory=lambda: {cap} if os.environ.get("GUAVA_ROBOT", "Piper") == "Piper" else None)
    """Highest TCP height (m, robot base frame) at which the tool can still be held
    pointing straight down.  `align(position="top")` must not raise the target above
    this, or the IK/control loop misses by tens of millimetres without erroring.

    Measured closed-loop on the AgileX PiPER: the downward pose is reliable only up to
    z ~= 0.15 m (0.8 mm), and unreachable at z >= 0.20 m (>20 mm).  The Franka Panda
    reaches the whole tabletop, so the default is None whenever GUAVA_ROBOT != Piper."""
'''

TOOLS_OLD = """    ctx.arm.move(target_pos.tolist())
    return json.dumps({"center": obj_center, "extents": obj_extents})
"""

TOOLS_NEW = '''    # Some arms cannot hold the tool straight down high above the table; a raised
    # `top` target then misses silently by centimetres.  Clamp and report it.
    cap = getattr(ctx.arm.cfg, "max_downward_z", None)
    clamped = None
    if cap is not None and position == "top" and float(target_pos[2]) > float(cap):
        clamped = float(target_pos[2])
        target_pos = np.asarray(target_pos, dtype=np.float64).copy()
        target_pos[2] = float(cap)

    ctx.arm.move(target_pos.tolist())
    out = {"center": obj_center, "extents": obj_extents}
    if clamped is not None:
        out["clamped_z"] = {"requested": round(clamped, 4),
                            "applied": round(float(cap), 4),
                            "reason": "above the robot straight-down reach"}
    return json.dumps(out)
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=Path)
    ap.add_argument("--cap", type=float, default=0.15, help="cap in metres (default 0.15)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    repo = a.repo.resolve()
    if not (repo / "guava/config.py").is_file():
        print(f"ERROR: {repo} is not a guava-release checkout", file=sys.stderr)
        return 2

    edits = [
        ("guava/config.py", CONFIG_IMPORT_OLD, CONFIG_IMPORT_NEW, "os import"),
        ("guava/config.py", CONFIG_OLD, CONFIG_NEW.format(cap=repr(a.cap)), "max_downward_z"),
        ("guava/tools/tools.py", TOOLS_OLD, TOOLS_NEW, "clamp top align"),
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
            if rel == "guava/config.py" and "tcp_offset" not in staged[p]:
                print("       (run piper-integration.patch.py first)", file=sys.stderr)
            return 1
        staged[p] = staged[p].replace(old, new, 1)
        plan.append((rel, label))

    if a.dry_run:
        print(f"dry-run OK: {len(plan)} edits match uniquely")
        for rel, label in plan:
            print(f"  {rel}  ({label})")
        return 0

    for p in originals:
        b = p.with_suffix(p.suffix + ".pre-tcpcap-patch")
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