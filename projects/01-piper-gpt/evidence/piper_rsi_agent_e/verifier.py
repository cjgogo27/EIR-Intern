#!/usr/bin/env python3
"""Route E -- a reusable, importable VERIFIER for PiPER low-level primitives.

WHY THIS EXISTS
---------------
Every control route (O baseline / A strict IK / B multi-candidate / C differential
IK / D OSC) needs the same honest answer to one question per primitive call:
"what did I ask for, what did I actually get, and if it failed, WHY?"

This module is that single answer.  It is deliberately *read-only with respect to
the control stack*: it calls the route's own primitives (`RobotArm.move`,
`RobotArm.grasp`, `RobotArm.release`) and then MEASURES.  It never re-implements,
patches or relaxes the route's controller, and it never changes a threshold.

The contract
------------
Every primitive call returns ONE structured record (`VResult`) with these fields:

    seq              monotonically increasing call index (1-based, per Verifier)
    ts               wall-clock seconds
    primitive        "move" | "align" | "grasp" | "release" | "close_gripper" |
                     "home_pose" | "verify_hold" | "hidden:<name>"
    hidden           True for diagnostic / non-task actions (still logged)
    attempt          1-based attempt index (recovery raises this)
    recovery         whether the recovery switch was ON for this call
    requested        dict  -- what the caller asked for
    achieved         dict  -- what the physics actually did
    landed           bool | None   -- pose primitive reached the request
    timeout          bool | None   -- control loop exhausted its step budget
    grasp_confirmed  bool | None   -- FULL grasp evidence (see below)
    failure_reason   machine-readable enum, or None when clean
    detail           dict  -- supporting evidence

`VResult.to_text()` and `VResult.to_dict()` are generated from the SAME dict and
`assert_agree()` proves it (the text carries the canonical JSON verbatim, and every
human-readable token is re-derived from that JSON).  The trajectory log stores both
so a third party can re-check agreement offline (`--check-log`).

Grasp verification (requirement, not decoration)
------------------------------------------------
`grasp_confirmed` is True only when ALL of the following hold on measured state:

 1. BOUND TARGET IDENTITY -- the primitive was called with a target object; both
    pads must contact THAT body (or one of its descendants).  Contacting some other
    object is `grasp_wrong_object`, not a grasp.
 2. BOTH PADS on the SAME target -- pad A and pad B each touch the bound target.
    Pads touching each other is `grasp_pads_self_contact`; one pad only is
    `grasp_no_bilateral_contact`.
 3. SIGNED RISE of the TARGET -- the target body's world z must increase by more
    than `min_rise_m` during a commanded lift (not merely "the gripper moved").
 4. RELATIVE-POSE STABILITY over time -- |target - pad_center| must not drift by
    more than `stab_tol_m` across several sampled instants of the lift.
 5. RELEASE (separate `release()` primitive) -- the pads must open and the target
    must stop following the gripper.

Gripper closure alone, "the gripper stalled", or "some object moved" are NOT
sufficient and never set `grasp_confirmed`.

All gripper anatomy is resolved BY NAME from the live MuJoCo model -- finger
joints, finger bodies, pad geoms, the EEF body and the robot-side body namespace.
There is no hardcoded body/geom/actuator index anywhere in this file.

Recovery
--------
Recovery is a SEPARATE experimental switch, OFF by default.  When ON it may
re-issue a failed primitive from the *current measured state*, never more than
`RECOVERY_MAX_RETRIES_PER_CALL` extra attempts per call and never more than
`RECOVERY_MAX_RETRIES_PER_EPISODE` extra attempts per episode.  It never changes a
target, a tolerance or a gate.  Every attempt is logged with `attempt > 1`.

CLI
---
    python verifier.py --demo                 # synthetic cases on the real sim
    python verifier.py --check-log LOG.jsonl  # re-prove text/JSON agreement
    python verifier.py --version
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

VERSION = "1.0.0"

# --------------------------------------------------------------------------- #
# Fixed budgets / thresholds owned by the VERIFIER (not by any control route).
# The plan gate (5 mm / 2 deg) remains owned by the shared harness measure.py.
# --------------------------------------------------------------------------- #
RECOVERY_MAX_RETRIES_PER_CALL = 2       # => at most 3 attempts for one primitive
RECOVERY_MAX_RETRIES_PER_EPISODE = 6    # => at most 6 extra attempts per episode
MIN_RISE_M = 0.010                      # target must rise >= 10 mm to count
MIN_GRIPPER_RISE_M = 0.005              # and the gripper must actually have lifted
MIN_FOLLOW_RATIO = 0.50                 # target rise / gripper rise
STAB_TOL_M = 0.008                      # max |rel - rel0| during the lift
STABILITY_SAMPLES = 5
STABILITY_SETTLE_STEPS = 5
RELEASE_MIN_OPEN_M = 0.005              # pads must open at least this much
# Jaw gap at which the PiPER fingers physically meet with NOTHING between them.
# Measured on the frozen model by free closure: 2.5 mm.  Per-gripper constant,
# overridable; it is a VERIFIER threshold, not a control threshold.
EMPTY_CLOSE_GAP_M = 0.004

# Machine-readable failure reasons.  `None` means "clean".
R_IK_REJECT = "ik_reject"
R_NOT_LANDED = "not_landed"
R_TRACK_TIMEOUT = "track_timeout"
R_CONTACT_BLOCKED = "contact_blocked"
R_ALIGN_NOT_REACHED = "align_not_reached"
R_TARGET_DISPLACED = "target_displaced_during_approach"
R_GRASP_NO_BILATERAL_CONTACT = "grasp_no_bilateral_contact"
R_GRASP_PADS_SELF_CONTACT = "grasp_pads_self_contact"
R_GRASP_WRONG_OBJECT = "grasp_wrong_object"
R_GRASP_TARGET_NOT_CONTACTED = "grasp_target_not_contacted"
R_GRASP_NO_SIGNED_RISE = "grasp_no_signed_rise"
R_GRASP_PARTIAL_FOLLOW = "grasp_partial_follow"
R_GRASP_RELATIVE_SLIP = "grasp_relative_slip"
R_GRASP_NOT_CLOSED = "grasp_not_closed"
R_RELEASE_NOT_OPENED = "release_not_opened"
R_RELEASE_STILL_HELD = "release_object_still_held"
R_RECOVERY_EXHAUSTED = "recovery_budget_exhausted"
R_VERIFIER_ERROR = "verifier_error"

ALL_REASONS = (
    R_IK_REJECT, R_NOT_LANDED, R_TRACK_TIMEOUT, R_CONTACT_BLOCKED,
    R_ALIGN_NOT_REACHED, R_TARGET_DISPLACED, R_GRASP_NO_BILATERAL_CONTACT,
    R_GRASP_PADS_SELF_CONTACT, R_GRASP_WRONG_OBJECT, R_GRASP_TARGET_NOT_CONTACTED,
    R_GRASP_NO_SIGNED_RISE, R_GRASP_PARTIAL_FOLLOW, R_GRASP_RELATIVE_SLIP,
    R_GRASP_NOT_CLOSED, R_RELEASE_NOT_OPENED, R_RELEASE_STILL_HELD,
    R_RECOVERY_EXHAUSTED, R_VERIFIER_ERROR,
)

_JSON_MARK = "json="


# --------------------------------------------------------------------------- #
# JSON-safe scalar helpers
# --------------------------------------------------------------------------- #
def _f(x: Any, nd: int = 6):
    """Finite float or None.  Keeps the record strict-JSON (no Infinity/NaN)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, nd)


def _tri(x: Any) -> str:
    if x is None:
        return "unknown"
    return "true" if x else "false"


def _dflt(o: Any) -> Any:
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


# --------------------------------------------------------------------------- #
# Name-resolved gripper anatomy
# --------------------------------------------------------------------------- #
class GripperParts:
    """Gripper anatomy resolved entirely BY NAME from the live MuJoCo model.

    Nothing here indexes a body/geom/actuator by a literal integer.  Verified on
    the frozen PiPER model: 2 finger joints (`*finger_joint1/2`) -> 2 finger bodies
    (`gripper0_right_link7/8`) -> 2 pad geoms (`*_pad_collision`).
    """

    def __init__(self, model):
        self.m = model
        m = model
        jn = [m.joint_id2name(j) or "" for j in range(m.njnt)]
        finger_ids = [j for j, n in enumerate(jn)
                      if "finger" in n.lower() and "joint" in n.lower()]
        if not finger_ids:
            raise RuntimeError("verifier: no finger joints found by name")
        self.finger_joint_ids = finger_ids
        self.finger_joint_names = [jn[j] for j in finger_ids]
        seen, finger_bodies = set(), []
        for j in finger_ids:
            b = int(m.jnt_bodyid[j])
            if b not in seen:
                seen.add(b)
                finger_bodies.append(b)
        self.finger_bodies = finger_bodies
        self.finger_body_names = [m.body_id2name(b) for b in finger_bodies]
        self.finger_qpos_adr = [int(m.jnt_qposadr[j]) for j in finger_ids]
        # `open_sign`: +1 when the joint's positive direction opens the jaw.
        self.open_sign = [1.0 if float(m.jnt_range[j][1]) > 0.0 else -1.0
                          for j in finger_ids]
        self.finger_ranges = [[_f(m.jnt_range[j][0]), _f(m.jnt_range[j][1])]
                              for j in finger_ids]

        gb = np.asarray(m.geom_bodyid).ravel()
        gnames = [m.geom_id2name(g) or "" for g in range(m.ngeom)]
        fset = set(finger_bodies)
        on_finger = [g for g in range(m.ngeom) if int(gb[g]) in fset]
        pads = [g for g in on_finger if "pad" in gnames[g].lower()]
        if not pads:
            pads = [g for g in on_finger if "collision" in gnames[g].lower()]
        if not pads:
            raise RuntimeError("verifier: no pad/collision geom found on finger bodies")
        self.pad_geoms, self.pad_geom_names = [], []
        for fb in finger_bodies:
            cand = [g for g in pads if int(gb[g]) == fb]
            if not cand:
                raise RuntimeError("verifier: finger body %s has no pad geom"
                                   % m.body_id2name(fb))
            pref = [g for g in cand if "pad" in gnames[g].lower()] or cand
            self.pad_geoms.append(pref[0])
            self.pad_geom_names.append(gnames[pref[0]])
        self.n_pads = len(self.pad_geoms)

        # Robot-side body namespace: ancestors of the finger bodies (+ mounts).
        prefixes = set()
        for fb in finger_bodies:
            b = fb
            while b is not None and b >= 0:
                nm = m.body_id2name(b) or ""
                if nm:
                    prefixes.add(nm.split("_")[0])
                p = int(m.body_parentid[b])
                if p == b or p < 0:
                    break
                b = p
        for b in range(m.nbody):
            nm = m.body_id2name(b) or ""
            if nm.startswith("fixed_mount") or nm.startswith("mount"):
                prefixes.add(nm.split("_")[0])
        prefixes.discard("world")
        self.robot_prefixes = prefixes

    # -- state ------------------------------------------------------------- #
    def pad_gap_m(self, data):
        """Signed jaw opening from the finger joints, sign-corrected by range.

        `RobotArm.gripper_width()` (= 2 * qpos[finger_joint1]) is NOT usable on the
        PiPER: the two finger joints are antagonistic (ranges [0,+0.035] and
        [-0.035,0]) so that expression goes NEGATIVE once the jaws close past the
        ~2.5 mm rest gap.  This uses the physically correct difference.
        """
        try:
            q = [float(data.qpos[a]) for a in self.finger_qpos_adr]
        except Exception:
            return None
        if len(q) < 2:
            return None
        s = [sg * v for sg, v in zip(self.open_sign, q)]
        return float(sum(s))

    def pad_center_world(self, data) -> np.ndarray:
        return np.mean([np.asarray(data.geom_xpos[g], dtype=float)
                        for g in self.pad_geoms], axis=0)

    def pad_centers_world(self, data):
        return [np.asarray(data.geom_xpos[g], dtype=float) for g in self.pad_geoms]

    def is_robot_side(self, body_name) -> bool:
        if not body_name:
            return True
        return body_name.split("_")[0] in self.robot_prefixes

    def describe(self) -> dict:
        return {
            "finger_joint_names": list(self.finger_joint_names),
            "finger_body_names": list(self.finger_body_names),
            "pad_geom_names": list(self.pad_geom_names),
            "finger_qpos_adr": list(self.finger_qpos_adr),
            "finger_ranges": self.finger_ranges,
            "open_sign": self.open_sign,
            "robot_namespace_prefixes": sorted(self.robot_prefixes),
            "resolved_by": "name",
        }


# --------------------------------------------------------------------------- #
# Result record
# --------------------------------------------------------------------------- #
@dataclass
class VResult:
    seq: int
    primitive: str
    hidden: bool = False
    attempt: int = 1
    recovery: bool = False
    requested: dict = field(default_factory=dict)
    achieved: dict = field(default_factory=dict)
    landed: object = None
    timeout: object = None
    grasp_confirmed: object = None
    failure_reason: object = None
    detail: dict = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        """Canonical, strict-JSON, deterministic record.  Single source of truth."""
        return {
            "seq": int(self.seq),
            "ts": _f(self.ts, 3),
            "primitive": str(self.primitive),
            "hidden": bool(self.hidden),
            "attempt": int(self.attempt),
            "recovery": bool(self.recovery),
            "requested": json.loads(json.dumps(self.requested, default=_dflt,
                                               sort_keys=True)),
            "achieved": json.loads(json.dumps(self.achieved, default=_dflt,
                                              sort_keys=True)),
            "landed": None if self.landed is None else bool(self.landed),
            "timeout": None if self.timeout is None else bool(self.timeout),
            "grasp_confirmed": (None if self.grasp_confirmed is None
                                else bool(self.grasp_confirmed)),
            "failure_reason": self.failure_reason,
            "detail": json.loads(json.dumps(self.detail, default=_dflt,
                                            sort_keys=True)),
        }

    # -- text and JSON are two renderings of the SAME dict ---------------- #
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, default=_dflt)

    def to_text(self) -> str:
        d = self.to_dict()
        head = ("[V seq=%d] %s attempt=%d hidden=%s recovery=%s"
                % (d["seq"], d["primitive"], d["attempt"],
                   _tri(d["hidden"]), _tri(d["recovery"])))
        verdict = (" landed=%s timeout=%s grasp_confirmed=%s reason=%s"
                   % (_tri(d["landed"]), _tri(d["timeout"]),
                      _tri(d["grasp_confirmed"]), d["failure_reason"] or "ok"))
        body = ("\n  requested=%s\n  achieved=%s"
                % (json.dumps(d["requested"], sort_keys=True, default=_dflt),
                   json.dumps(d["achieved"], sort_keys=True, default=_dflt)))
        return head + verdict + body + "\n" + _JSON_MARK + self.to_json()


def assert_agree(res: VResult) -> bool:
    """Prove the human-readable text and the JSON describe the SAME verdict.

    Re-derives the text from the JSON payload and checks every verdict token.
    Raises AssertionError on the first disagreement.
    """
    d = res.to_dict()
    t = res.to_text()
    idx = t.rindex(_JSON_MARK)
    parsed = json.loads(t[idx + len(_JSON_MARK):])
    assert parsed == d, "text JSON payload disagrees with VResult.to_dict()"
    for key in ("landed", "timeout", "grasp_confirmed"):
        tok = "%s=%s" % (key, _tri(d[key]))
        assert tok in t, "text does not report %s consistently" % key
    reason = d["failure_reason"] or "ok"
    assert ("reason=%s" % reason) in t, "text does not report the failure reason"
    if d["failure_reason"] is not None:
        assert d["failure_reason"] in ALL_REASONS, \
            "unknown machine-readable reason %r" % d["failure_reason"]
    return True


def self_contact_flag(per_pad_geoms, pad_geom_set, pad_geoms) -> bool:
    """True when one pad geom touches another pad geom (jaws closed on each other)."""
    for i, geoms in enumerate(per_pad_geoms):
        for g in geoms:
            if g in pad_geom_set and g != pad_geoms[i]:
                return True
    return False


# --------------------------------------------------------------------------- #
# The verifier
# --------------------------------------------------------------------------- #
class Verifier:
    """Single structured verdict per primitive call, for every control route.

    Parameters
    ----------
    env, arm : the route's live `RoboEnv` and `RobotArm`.  The verifier calls the
        route's own primitives; it does not replace them.
    log_path : optional JSONL trajectory log.  EVERY call is appended, including
        hidden/diagnostic actions (`hidden=True`).
    recovery : the separate experimental switch.  DEFAULT OFF.
    """

    def __init__(self, env, arm, log_path=None, recovery: bool = False,
                 retry_budget_per_call: int = RECOVERY_MAX_RETRIES_PER_CALL,
                 retry_budget_per_episode: int = RECOVERY_MAX_RETRIES_PER_EPISODE,
                 min_rise_m: float = MIN_RISE_M,
                 stab_tol_m: float = STAB_TOL_M,
                 memory_frozen: bool = True,
                 move_call=None,
                 empty_close_gap_m: float = EMPTY_CLOSE_GAP_M):
        self.env = env
        self.arm = arm
        self.model = env.rob.sim.model
        self.parts = GripperParts(self.model)
        self.log_path = log_path
        self.recovery = bool(recovery)
        self.retry_budget_per_call = int(retry_budget_per_call)
        self.retry_budget_per_episode = int(retry_budget_per_episode)
        self.min_rise_m = float(min_rise_m)
        self.stab_tol_m = float(stab_tol_m)
        self.empty_close_gap_m = float(empty_close_gap_m)
        # FREEZE MEMORY DURING EVALUATION: the verifier never writes experience /
        # memory from any result and never tunes a rule from observed outcomes.
        self.memory_frozen = bool(memory_frozen)
        self.results = []
        self.retries_used_episode = 0
        self.seq = 0
        # Optional injected pose primitive.  Routes A/B/C/D pass their own move
        # implementation here so the SAME verification contract applies to every
        # route; leaving it None uses `arm.move` (the route's own primitive).
        self._move_call = move_call
        self._eef_body = self._resolve_eef_body()

    def _call_move(self, pos, quat=None):
        if self._move_call is not None:
            return self._move_call(list(pos), quat)
        return self.arm.move(list(pos), quat)

    # ------------------------------------------------------------------ #
    # name resolution helpers
    # ------------------------------------------------------------------ #
    def _resolve_eef_body(self) -> int:
        m = self.model
        gprefix = (self.parts.finger_body_names[0] or "").split("_")[0]
        cands = []
        for b in range(m.nbody):
            nm = m.body_id2name(b) or ""
            if nm.endswith("eef") and (not gprefix or nm.startswith(gprefix)):
                cands.append((b, nm))
        if not cands:
            for b in range(m.nbody):
                nm = m.body_id2name(b) or ""
                if nm.endswith("eef"):
                    cands.append((b, nm))
        if not cands:
            raise RuntimeError("verifier: no EEF body found by name")
        cands.sort(key=lambda t: len(t[1]))
        self._eef_body_name = cands[0][1]
        return int(cands[0][0])

    def eef_world(self) -> np.ndarray:
        return np.asarray(self.env.rob.sim.data.body_xpos[self._eef_body],
                          dtype=float)

    def resolve_target(self, target):
        """Bound target identity: root body id, name, and its whole body closure."""
        m = self.model
        try:
            aliases = dict(getattr(self.env.cfg, "object_aliases", {}) or {})
        except Exception:
            aliases = {}
        if isinstance(target, (int, np.integer)):
            root = int(target)
            name = m.body_id2name(root)
        else:
            name = str(target)
            cands = []
            if name in aliases:
                cands.append(aliases[name])
            cands += [name, name + "_main", name + "_body", name + "_root"]
            root, resolved = None, None
            for c in cands:
                for v in (c, c.replace(" ", "_")):
                    try:
                        root = int(m.body_name2id(v))
                        resolved = v
                        break
                    except Exception:
                        continue
                if root is not None:
                    break
            if root is None:
                raise KeyError("verifier: cannot bind target %r to a body" % target)
            name = resolved
        closure = {root}
        changed = True
        while changed:
            changed = False
            for b in range(m.nbody):
                if int(m.body_parentid[b]) in closure and b not in closure:
                    closure.add(b)
                    changed = True
        return root, name, closure

    def body_of_geom(self, gid: int):
        gb = np.asarray(self.model.geom_bodyid).ravel()
        try:
            return self.model.body_id2name(int(gb[int(gid)]))
        except Exception:
            return None

    def touch_snapshot(self) -> dict:
        """Per-pad contact evidence, resolved to BODY NAMES."""
        d = self.env.rob.sim.data
        per_pad_geoms = [set() for _ in range(self.parts.n_pads)]
        for c in range(d.ncon):
            con = d.contact[c]
            g1, g2 = int(con.geom1), int(con.geom2)
            for i, pg in enumerate(self.parts.pad_geoms):
                other = g2 if g1 == pg else (g1 if g2 == pg else None)
                if other is not None:
                    per_pad_geoms[i].add(other)
        pad_geom_set = set(self.parts.pad_geoms)
        per_pad, raw = [], []
        for i, geoms in enumerate(per_pad_geoms):
            bodies = set()
            for g in geoms:
                if g in pad_geom_set and g != self.parts.pad_geoms[i]:
                    continue
                bn = self.body_of_geom(g)
                if bn is None:
                    continue
                if self.parts.is_robot_side(bn):
                    continue
                bodies.add(bn)
            per_pad.append(sorted(bodies))
            raw.append(sorted({self.body_of_geom(g) or "?" for g in geoms}))
        return {
            "pad_bodies": per_pad,
            "pad_raw_bodies": raw,
            "pads_self_contact": self_contact_flag(per_pad_geoms, pad_geom_set,
                                                   self.parts.pad_geoms),
            "ncon": int(d.ncon),
        }

    def _pads_closed_on_each_other(self, snap, gap_after, per_pad) -> bool:
        """True when the jaws met with NOTHING between them.

        Two independent signals, both measured:
          * the two pad geoms are literally in contact with each other, or
          * neither pad touches any non-robot body AND the jaw reached its
            physical minimum gap (`empty_close_gap_m`, a per-gripper constant).
        Without the second signal a fully closed empty jaw would be reported as
        merely `grasp_no_bilateral_contact` and the pads-on-each-other case would
        be invisible.
        """
        if snap.get("pads_self_contact"):
            return True
        clean = all(len(b) == 0 for b in per_pad)
        return bool(clean and gap_after is not None
                    and gap_after <= self.empty_close_gap_m)

    def target_world(self, root: int) -> np.ndarray:
        return np.asarray(self.env.rob.sim.data.body_xpos[int(root)], dtype=float)

    def pad_center(self) -> np.ndarray:
        return self.parts.pad_center_world(self.env.rob.sim.data)

    def pad_gap(self):
        return self.parts.pad_gap_m(self.env.rob.sim.data)

    # ------------------------------------------------------------------ #
    # logging
    # ------------------------------------------------------------------ #
    def _emit(self, res: VResult) -> VResult:
        assert_agree(res)
        self.results.append(res)
        if self.log_path:
            rec = res.to_dict()
            rec["_text"] = res.to_text()
            d = os.path.dirname(os.path.abspath(self.log_path))
            if d:
                os.makedirs(d, exist_ok=True)
            with open(self.log_path, "a") as fh:
                fh.write(json.dumps(rec, sort_keys=True, default=_dflt) + "\n")
        return res

    def _next(self, primitive: str, hidden: bool, recovery: bool,
              attempt: int = 1) -> VResult:
        self.seq += 1
        return VResult(seq=self.seq, primitive=primitive, hidden=hidden,
                       attempt=attempt, recovery=recovery)

    def hidden(self, name: str, detail=None, requested=None, achieved=None,
               failure_reason=None) -> VResult:
        """Record a hidden/diagnostic action in the trajectory log.

        Hidden actions (gripper pre-open, lift probe, stability settles, fault
        injection) MUST appear in the log -- they change the physics and a reader
        has to be able to see them.
        """
        r = self._next("hidden:" + name, True, self.recovery)
        r.requested = requested or {}
        r.achieved = achieved or {}
        r.detail = detail or {}
        r.failure_reason = failure_reason
        return self._emit(r)

    def dump(self, path=None) -> str:
        p = path or self.log_path
        if not p:
            raise ValueError("no log path")
        with open(p, "w") as fh:
            for r in self.results:
                rec = r.to_dict()
                rec["_text"] = r.to_text()
                fh.write(json.dumps(rec, sort_keys=True, default=_dflt) + "\n")
        return p

    # ------------------------------------------------------------------ #
    # primitive: move / align
    # ------------------------------------------------------------------ #
    def _arm_control_fields(self) -> dict:
        ctl = getattr(self.arm, "last_control", None) or {}
        return {
            "joint_residual_rad": _f(ctl.get("joint_residual_rad")),
            "torque_saturated": (None if ctl.get("torque_saturated") is None
                                 else bool(ctl.get("torque_saturated"))),
            "contact_blocked": (None if ctl.get("contact_blocked") is None
                                else bool(ctl.get("contact_blocked"))),
        }

    def _move_tol_m(self) -> float:
        return float(getattr(self.arm.cfg, "move_error_tolerance_m", 0.010))

    def _move_verdict(self, primitive, target_pos, target_quat, status,
                      requested_extra=None, hidden=False, attempt=1) -> VResult:
        env = self.env
        achieved_pos, achieved_quat = env.eef_pose_base()
        req = np.asarray(target_pos, dtype=float)
        ach = np.asarray(achieved_pos, dtype=float)
        err_m = float(np.linalg.norm(ach - req))
        ctl = getattr(self.arm, "last_control", None) or {}
        ik_rejected = str(status).startswith("ik_rejected")
        timeout = None if ik_rejected else bool(ctl.get("timeout"))
        landed = (not ik_rejected) and bool(err_m <= self._move_tol_m())
        reason = None
        if ik_rejected:
            reason = R_IK_REJECT
        elif not landed:
            if ctl.get("contact_blocked"):
                reason = R_CONTACT_BLOCKED
            elif ctl.get("timeout"):
                reason = R_TRACK_TIMEOUT
            else:
                reason = R_NOT_LANDED
            if primitive == "align":
                reason = R_ALIGN_NOT_REACHED
        requested = {"target_pos_m": [_f(v) for v in req],
                     "target_quat_wxyz": (None if target_quat is None
                                          else [_f(v) for v in
                                                np.asarray(target_quat, dtype=float)])}
        if requested_extra:
            requested.update(requested_extra)
        achieved_d = {
            "eef_pos_m": [_f(v) for v in ach],
            "eef_quat_wxyz": [_f(v) for v in np.asarray(achieved_quat, dtype=float)],
            "pad_center_m": [_f(v) for v in np.asarray(self.pad_center(), dtype=float)],
            "pad_gap_m": _f(self.pad_gap()),
            "residual_mm": _f(err_m * 1000.0, 4),
            "arm_status": str(status),
            "projected": bool(getattr(self.arm, "last_move_projected", False)),
        }
        r = self._next(primitive, hidden, self.recovery, attempt)
        r.requested = requested
        r.achieved = achieved_d
        r.landed = bool(landed)
        r.timeout = timeout
        r.grasp_confirmed = None
        r.failure_reason = reason
        moved = getattr(self.arm, "_last_moved_to", None)
        r.detail = {
            "control": self._arm_control_fields(),
            "move_error_tolerance_m": _f(self._move_tol_m()),
            "moved_to_m": [] if moved is None else [_f(v) for v in moved],
        }
        return self._emit(r)

    def _recovery_move(self, target_pos, target_quat, status, primitive,
                       requested_extra=None, hidden=False):
        """Bounded re-issue of a failed pose primitive.  Never relaxes anything."""
        res = self._move_verdict(primitive, target_pos, target_quat, status,
                                 requested_extra, hidden=hidden, attempt=1)
        if not (self.recovery and res.landed is False):
            return res
        attempt = 1
        while (attempt <= self.retry_budget_per_call
               and self.retries_used_episode < self.retry_budget_per_episode):
            attempt += 1
            self.retries_used_episode += 1
            self.hidden("recovery_reissue_move",
                        detail={"primitive": primitive,
                                "previous_reason": res.failure_reason,
                                "attempt": attempt,
                                "episode_retries_used": self.retries_used_episode},
                        requested={"target_pos_m": [_f(v) for v in target_pos]})
            # Re-solve from the CURRENT measured joints (arm.move already does this).
            status = self._call_move(target_pos, target_quat)
            res = self._move_verdict(primitive, target_pos, target_quat, status,
                                     requested_extra, hidden=hidden, attempt=attempt)
            if res.landed:
                break
        if res.landed is False and attempt > self.retry_budget_per_call:
            res.detail["recovery"] = {"budget_per_call": self.retry_budget_per_call,
                                      "attempts": attempt, "exhausted": True}
        return res

    def move(self, target_pos, target_quat=None, hidden: bool = False) -> VResult:
        """Pose primitive: request a TCP point (base frame), verify it landed."""
        quat = None if target_quat is None else np.asarray(target_quat, dtype=float)
        status = self._call_move(target_pos, quat)
        return self._recovery_move(target_pos, quat, status, "move", hidden=hidden)

    def align(self, target_pos, target_quat=None, name=None,
              hidden: bool = False) -> VResult:
        """Alignment primitive.

        Deliberately has NO separate notion of "aligned": an alignment is aligned
        iff the pose primitive LANDED.  When it did not, the real residual is
        propagated in `achieved.residual_mm` and the reason is `align_not_reached`.
        """
        quat = None if target_quat is None else np.asarray(target_quat, dtype=float)
        status = self._call_move(target_pos, quat)
        return self._recovery_move(target_pos, quat, status, "align",
                                   requested_extra=({"name": name} if name else None),
                                   hidden=hidden)

    def align_down(self, name=None, hidden: bool = False) -> VResult:
        cur_pos, cur_q = self.env.eef_pose_base()
        w, x, y, z = np.asarray(cur_q, dtype=float)
        yaw = float(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
        down = np.array([0.0, np.cos(yaw / 2), np.sin(yaw / 2), 0.0])
        return self.align(cur_pos, down, name=name, hidden=hidden)

    def home_pose(self, hidden: bool = False) -> VResult:
        before = np.asarray(self.env.eef_pose_base()[0], dtype=float)
        self.arm.home_pose()
        after = np.asarray(self.env.eef_pose_base()[0], dtype=float)
        r = self._next("home_pose", hidden, self.recovery)
        r.requested = {"home_joints": [_f(v) for v in
                                       np.asarray(self.arm.cfg.home_joints, dtype=float)]}
        q = np.asarray(self.env.joint_positions(), dtype=float)
        tgt = np.asarray(self.arm.cfg.home_joints, dtype=float)[:len(q)]
        res = float(np.max(np.abs(tgt - q)))
        r.achieved = {"joints_rad": [_f(v) for v in q],
                      "max_joint_residual_rad": _f(res),
                      "eef_pos_m": [_f(v) for v in after]}
        r.landed = bool(res <= float(getattr(self.arm.cfg,
                                             "joint_tolerance_rad", 0.02)))
        r.timeout = bool((getattr(self.arm, "last_control", None) or {}).get("timeout"))
        r.failure_reason = None if r.landed else R_NOT_LANDED
        r.detail = {"control": self._arm_control_fields(),
                    "eef_delta_m": [_f(v) for v in (after - before)]}
        return self._emit(r)

    # ------------------------------------------------------------------ #
    # primitive: grasp
    # ------------------------------------------------------------------ #
    def _grasp_fail(self, res: VResult, reason: str) -> VResult:
        res.grasp_confirmed = False
        res.failure_reason = reason
        return self._emit(res)

    def _open_fingers(self, hidden: bool = True) -> None:
        before = self.pad_gap()
        try:
            self.env._gripper_fraction = 1.0
            for _ in range(30):
                self.env._settle(1)
        except Exception:
            pass
        if hidden:
            self.hidden("open_fingers", detail={"purpose": "pre-grasp open"},
                        requested={"gripper_fraction": 1.0},
                        achieved={"pad_gap_m": _f(self.pad_gap()),
                                  "pad_gap_before_m": _f(before)})

    def grasp(self, target, lift_m: float = 0.045, target_quat=None,
              fault_inject=None, hidden: bool = False) -> VResult:
        """Close the gripper on `target` and return the FULL evidence verdict.

        `fault_inject` is a TEST-ONLY hook invoked AFTER the closure snapshot and
        BEFORE the verifier's lift probe; the injected action is impossible to miss
        in the log.
        """
        root, tname, closure = self.resolve_target(target)
        attempt = 1
        while True:
            res = self._grasp_once(root, tname, closure, lift_m, target_quat,
                                   fault_inject, hidden, attempt)
            if res.grasp_confirmed or not self.recovery:
                return res
            if (attempt > self.retry_budget_per_call
                    or self.retries_used_episode >= self.retry_budget_per_episode):
                res.detail["recovery"] = {
                    "budget_per_call": self.retry_budget_per_call,
                    "attempts": attempt, "exhausted": True,
                    "episode_retries_used": self.retries_used_episode}
                return res
            attempt += 1
            self.retries_used_episode += 1
            self.hidden("recovery_reopen_and_reseat",
                        detail={"previous_reason": res.failure_reason,
                                "attempt": attempt,
                                "episode_retries_used": self.retries_used_episode},
                        requested={"target": tname})
            self._open_fingers(hidden=True)
            cur, q = self.env.eef_pose_base()
            self._call_move(np.asarray(cur, dtype=float), np.asarray(q, dtype=float))

    def _grasp_once(self, root, tname, closure, lift_m, target_quat,
                    fault_inject, hidden, attempt) -> VResult:
        env, arm = self.env, self.arm
        sim = env.rob.sim
        res = self._next("grasp", hidden, self.recovery, attempt)
        res.requested = {
            "target": tname,
            "target_closure_bodies": sorted(
                self.model.body_id2name(b) or "?" for b in closure),
            "lift_m": _f(lift_m),
            "min_rise_m": _f(self.min_rise_m),
            "stab_tol_m": _f(self.stab_tol_m),
            "target_quat_wxyz": (None if target_quat is None
                                 else [_f(v) for v in np.asarray(target_quat)]),
        }
        try:
            self._open_fingers(hidden=True)
            t_before = self.target_world(root).copy()
            pads_before = self.pad_center().copy()
            gap_before = self.pad_gap()
            eef_before = self.eef_world()

            arm_status = arm.grasp()
            snap = self.touch_snapshot()
            gap_after = self.pad_gap()

            closure_names = {self.model.body_id2name(b) for b in closure}
            per_pad = [list(b) for b in snap["pad_bodies"]]
            pad_hits_target = [bool(set(b) & closure_names) for b in per_pad]
            both_pads = all(len(b) > 0 for b in per_pad)
            identity_ok = all(pad_hits_target)
            self_contact = self._pads_closed_on_each_other(snap, gap_after, per_pad)
            other = sorted({b for b in sum(per_pad, [])
                            if b not in closure_names})

            res.achieved = {
                "arm_grasp_status": str(arm_status),
                "pad_gap_before_m": _f(gap_before),
                "pad_gap_after_m": _f(gap_after),
                "pad_centers_world_m": [[_f(v) for v in p]
                                        for p in self.parts.pad_centers_world(sim.data)],
                "pad_contact_bodies": per_pad,
                "pad_contact_raw_bodies": snap["pad_raw_bodies"],
                "pad_hits_target": pad_hits_target,
                "both_pads": bool(both_pads),
                "pads_self_contact": self_contact,
                "identity_ok": bool(identity_ok),
                "non_target_contact_bodies": other,
                "target_pos_world_before_m": [_f(v) for v in t_before],
                "ncon": snap["ncon"],
            }
            res.detail = {
                "gripper_parts": self.parts.describe(),
                "eef_world_before_m": [_f(v) for v in eef_before],
                "pad_center_world_before_m": [_f(v) for v in pads_before],
                "pad_center_offset_from_eef_m": [_f(v) for v in (pads_before - eef_before)],
            }

            # ---- (1)+(2) identity and bilateral contact ------------------ #
            if not both_pads:
                if self_contact and not identity_ok:
                    return self._grasp_fail(res, R_GRASP_PADS_SELF_CONTACT)
                return self._grasp_fail(res, R_GRASP_NO_BILATERAL_CONTACT)
            if not identity_ok:
                if other:
                    return self._grasp_fail(res, R_GRASP_WRONG_OBJECT)
                return self._grasp_fail(res, R_GRASP_TARGET_NOT_CONTACTED)

            # ---- (3)+(4) signed rise and relative stability -------------- #
            if fault_inject is not None:
                self.hidden("fault_inject",
                            detail={"hook": "post_close_pre_lift",
                                    "purpose": "fault injection for the slip case"},
                            requested={"test_only": True})
                fault_inject()
            rel0 = t_before - pads_before
            cur, cur_q = env.eef_pose_base()
            quat = (np.asarray(cur_q, dtype=float) if target_quat is None
                    else np.asarray(target_quat, dtype=float))
            lift_target = (np.asarray(cur, dtype=float)
                           + np.array([0.0, 0.0, float(lift_m)]))
            lift_status = self._call_move(lift_target, quat)
            rels = []
            for _ in range(int(STABILITY_SAMPLES)):
                env._settle(int(STABILITY_SETTLE_STEPS))
                rels.append(self.target_world(root) - self.pad_center())
            t_after = self.target_world(root).copy()
            pads_after = self.pad_center().copy()
            target_dz = float(t_after[2] - t_before[2])
            gripper_dz = float(pads_after[2] - pads_before[2])
            stability = float(max(np.linalg.norm(r - rel0) for r in rels))
            follow = (target_dz / gripper_dz) if abs(gripper_dz) > 1e-9 else None

            res.achieved.update({
                "lift_arm_status": str(lift_status),
                "target_dz_m": _f(target_dz),
                "gripper_dz_m": _f(gripper_dz),
                "follow_ratio": _f(follow, 4),
                "relative_stability_m": _f(stability),
                "relative_offset_before_m": [_f(v) for v in rel0],
                "target_pos_world_after_m": [_f(v) for v in t_after],
                "pad_center_world_after_m": [_f(v) for v in pads_after],
            })
            res.detail["stability_samples_m"] = [[_f(v) for v in r] for r in rels]
            res.landed = None
            res.timeout = bool((getattr(arm, "last_control", None) or {}).get("timeout"))

            ok_rise = target_dz >= self.min_rise_m
            ok_lift = gripper_dz >= MIN_GRIPPER_RISE_M
            ok_follow = (follow is not None and follow >= MIN_FOLLOW_RATIO)
            ok_stab = stability <= self.stab_tol_m
            if not (ok_rise and ok_lift):
                return self._grasp_fail(res, R_GRASP_NO_SIGNED_RISE)
            if not ok_follow:
                return self._grasp_fail(res, R_GRASP_PARTIAL_FOLLOW)
            if not ok_stab:
                return self._grasp_fail(res, R_GRASP_RELATIVE_SLIP)
            res.grasp_confirmed = True
            res.failure_reason = None
            return self._emit(res)
        except Exception as exc:  # never let the verifier lie by raising
            res.grasp_confirmed = False
            res.failure_reason = R_VERIFIER_ERROR
            res.detail["error"] = "%s: %s" % (type(exc).__name__, exc)
            return self._emit(res)

    # ------------------------------------------------------------------ #
    # primitive: close_gripper (closure only -- explicitly NOT a grasp)
    # ------------------------------------------------------------------ #
    def close_gripper(self, hidden: bool = False) -> VResult:
        res = self._next("close_gripper", hidden, self.recovery)
        gap0 = self.pad_gap()
        status = self.arm.grasp()
        snap = self.touch_snapshot()
        gap1 = self.pad_gap()
        res.requested = {"gripper_fraction": 0.0}
        res.achieved = {"arm_grasp_status": str(status),
                        "pad_gap_before_m": _f(gap0), "pad_gap_after_m": _f(gap1),
                        "pad_contact_bodies": snap["pad_bodies"],
                        "pads_self_contact": bool(snap["pads_self_contact"])}
        res.landed = None
        res.timeout = None
        # Closure is never a grasp: grasp_confirmed stays False by contract.
        res.grasp_confirmed = False
        self_contact = self._pads_closed_on_each_other(snap, gap1,
                                                       snap["pad_bodies"])
        res.achieved["pads_closed_on_each_other"] = bool(self_contact)
        res.failure_reason = (R_GRASP_PADS_SELF_CONTACT if self_contact
                              else R_GRASP_NO_BILATERAL_CONTACT)
        res.detail = {"note": "closure only -- NOT evidence of a grasp"}
        return self._emit(res)

    # ------------------------------------------------------------------ #
    # primitive: release (+ release check)
    # ------------------------------------------------------------------ #
    def release(self, target=None, retract_m: float = 0.03,
                hidden: bool = False) -> VResult:
        root = tname = closure = None
        if target is not None:
            root, tname, closure = self.resolve_target(target)
        res = self._next("release", hidden, self.recovery)
        env = self.env
        gap0 = self.pad_gap()
        t0 = self.target_world(root).copy() if root is not None else None
        pads0 = self.pad_center().copy()
        status = self.arm.release()
        for _ in range(int(STABILITY_SAMPLES)):
            env._settle(int(STABILITY_SETTLE_STEPS))
        gap1 = self.pad_gap()
        snap = self.touch_snapshot()
        pads1 = self.pad_center().copy()
        t1 = self.target_world(root).copy() if root is not None else None

        # A release must (a) open the pads and (b) not leave the target carried.
        cur, q = env.eef_pose_base()
        retract_status = None
        t2 = None
        if root is not None:
            retract_status = self._call_move(
                np.asarray(cur, dtype=float)
                + np.array([0.0, 0.0, float(retract_m)]), np.asarray(q, dtype=float))
            for _ in range(int(STABILITY_SAMPLES)):
                env._settle(int(STABILITY_SETTLE_STEPS))
            t2 = self.target_world(root).copy()

        opened = (gap1 is not None and gap0 is not None
                  and (gap1 - gap0) >= RELEASE_MIN_OPEN_M)
        still_held = None
        follow_after = None
        if root is not None:
            cnames = {self.model.body_id2name(b) for b in closure}
            hits = [bool(set(b) & cnames) for b in snap["pad_bodies"]]
            still_held = bool(all(hits) and all(len(b) > 0
                                                for b in snap["pad_bodies"]))
            if t1 is not None and t2 is not None:
                follow_after = _f(float(t2[2] - t1[2]))
        res.requested = {"target": tname, "retract_m": _f(retract_m),
                         "min_open_m": _f(RELEASE_MIN_OPEN_M)}
        res.achieved = {
            "arm_release_status": str(status),
            "pad_gap_before_m": _f(gap0), "pad_gap_after_m": _f(gap1),
            "pad_gap_delta_m": _f((None if (gap0 is None or gap1 is None)
                                   else gap1 - gap0)),
            "pad_contact_bodies": snap["pad_bodies"],
            "opened": bool(opened),
            "still_held": still_held,
            "target_dz_after_retract_m": follow_after,
            "target_pos_world_before_m": (None if t0 is None
                                          else [_f(v) for v in t0]),
            "target_pos_world_after_m": (None if t2 is None
                                         else [_f(v) for v in t2]),
            "pad_center_before_m": [_f(v) for v in pads0],
            "pad_center_after_m": [_f(v) for v in pads1],
            "retract_arm_status": (None if retract_status is None
                                   else str(retract_status)),
        }
        res.landed = None
        res.timeout = bool((getattr(self.arm, "last_control", None) or {}).get("timeout"))
        if not opened:
            res.failure_reason = R_RELEASE_NOT_OPENED
        elif still_held:
            res.failure_reason = R_RELEASE_STILL_HELD
        else:
            res.failure_reason = None
        res.grasp_confirmed = None
        res.detail = {"note": "release check: pads opened AND target no longer carried"}
        return self._emit(res)

    # ------------------------------------------------------------------ #
    # standalone hold re-verification (used by the slip case)
    # ------------------------------------------------------------------ #
    def verify_hold(self, target, lift_m: float = 0.03,
                    hidden: bool = True) -> VResult:
        root, tname, closure = self.resolve_target(target)
        res = self._next("verify_hold", hidden, self.recovery)
        before = self.target_world(root).copy()
        pads_before = self.pad_center().copy()
        snap = self.touch_snapshot()
        closure_names = {self.model.body_id2name(b) for b in closure}
        per_pad = [list(b) for b in snap["pad_bodies"]]
        pad_hits_target = [bool(set(b) & closure_names) for b in per_pad]
        both = all(len(b) > 0 for b in per_pad)
        ident = all(pad_hits_target)
        rel0 = before - pads_before
        cur, q = self.env.eef_pose_base()
        st = self._call_move(np.asarray(cur, dtype=float)
                             + np.array([0.0, 0.0, float(lift_m)]),
                             np.asarray(q, dtype=float))
        rels = []
        for _ in range(int(STABILITY_SAMPLES)):
            self.env._settle(int(STABILITY_SETTLE_STEPS))
            rels.append(self.target_world(root) - self.pad_center())
        after = self.target_world(root).copy()
        pads_after = self.pad_center().copy()
        tdz = float(after[2] - before[2])
        gdz = float(pads_after[2] - pads_before[2])
        stab = float(max(np.linalg.norm(r - rel0) for r in rels))
        res.requested = {"target": tname, "lift_m": _f(lift_m)}
        closure_names = {self.model.body_id2name(b) for b in closure}
        res.achieved = {"both_pads": bool(both), "identity_ok": bool(ident),
                        "pad_contact_bodies": per_pad,
                        "non_target_contact_bodies": sorted(
                            {b for b in sum(per_pad, [])
                             if b not in closure_names}),
                        "target_dz_m": _f(tdz), "gripper_dz_m": _f(gdz),
                        "relative_stability_m": _f(stab),
                        "lift_arm_status": str(st)}
        res.landed = None
        res.timeout = None
        if not both:
            res.grasp_confirmed, res.failure_reason = False, R_GRASP_NO_BILATERAL_CONTACT
        elif not ident:
            res.grasp_confirmed, res.failure_reason = False, R_GRASP_WRONG_OBJECT
        elif tdz < self.min_rise_m:
            res.grasp_confirmed, res.failure_reason = False, R_GRASP_NO_SIGNED_RISE
        elif stab > self.stab_tol_m:
            res.grasp_confirmed, res.failure_reason = False, R_GRASP_RELATIVE_SLIP
        else:
            res.grasp_confirmed, res.failure_reason = True, None
        res.detail = {"note": "standalone hold re-verification"}
        return self._emit(res)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def check_log(path: str) -> dict:
    """Re-prove text/JSON agreement for every record in a trajectory log."""
    n, bad, reasons = 0, [], {}
    with open(path) as fh:
        for ln, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            text = rec.pop("_text", None)
            n += 1
            r = VResult(seq=rec["seq"], primitive=rec["primitive"],
                        hidden=rec["hidden"], attempt=rec["attempt"],
                        recovery=rec["recovery"], requested=rec["requested"],
                        achieved=rec["achieved"], landed=rec["landed"],
                        timeout=rec["timeout"],
                        grasp_confirmed=rec["grasp_confirmed"],
                        failure_reason=rec["failure_reason"], detail=rec["detail"],
                        ts=rec["ts"] or 0.0)
            try:
                assert_agree(r)
                if text is not None and text != r.to_text():
                    raise AssertionError("stored text differs from re-derived text")
            except AssertionError as exc:
                bad.append({"line": ln, "error": str(exc)})
            key = rec["failure_reason"] or "ok"
            reasons[key] = reasons.get(key, 0) + 1
    return {"records": n, "disagreements": bad, "reason_histogram": reasons,
            "agree": not bad}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Route E primitive verifier (v%s)" % VERSION)
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--demo", action="store_true",
                    help="run the synthetic positive/negative cases on the real sim")
    ap.add_argument("--check-log", default=None,
                    help="re-prove text/JSON agreement for a JSONL trajectory log")
    ap.add_argument("--out", default=None, help="write the demo verdicts to JSON")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--task", default="can_in_bin")
    ap.add_argument("--log", default=None, help="trajectory log path for --demo")
    ap.add_argument("--recovery", action="store_true",
                    help="enable the recovery switch (default OFF)")
    a = ap.parse_args(argv)

    if a.version:
        print("verifier %s" % VERSION)
        return 0
    if a.check_log:
        rep = check_log(a.check_log)
        print(json.dumps(rep, indent=1)[:4000])
        return 0 if rep["agree"] else 2
    if a.demo:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import demo_cases
        rep = demo_cases.run_all_cases(seed=a.seed, task=a.task, log_path=a.log,
                                       recovery=a.recovery)
        txt = json.dumps(rep, indent=1, default=_dflt)
        if a.out:
            with open(a.out, "w") as fh:
                fh.write(txt)
            print("WROTE", a.out)
        print(txt)
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
