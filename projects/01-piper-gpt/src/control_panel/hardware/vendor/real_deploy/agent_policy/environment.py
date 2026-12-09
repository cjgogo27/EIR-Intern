"""Task-neutral, environment-owned tools. No target names or task sequence."""

import copy
import math
import time
import uuid

from .errors import PreExecutionRejected


class Environment:
    def __init__(self, backend, *, motion_authorized=False, reference_max_age_s=30.0):
        if not math.isfinite(reference_max_age_s) or reference_max_age_s <= 0:
            raise ValueError("invalid environment reference lifetime")
        self.backend = backend
        self.motion_authorized = motion_authorized
        self.reference_max_age_s = reference_max_age_s
        self.run_id = uuid.uuid4().hex
        self.objects = {}
        self.scene_revision = 0
        self.reference_epoch = 0
        self.motion_blocked = False
        self.closed = False
        self.last_feedback = None

    def _store(self, kind, value, **metadata):
        handle = self.run_id + ":" + kind + ":" + str(len(self.objects) + 1)
        self.objects[handle] = {
            "kind": kind,
            "value": copy.deepcopy(value),
            "monotonic_s": time.monotonic(),
            **metadata,
        }
        return handle

    def _get(self, handle, kind):
        item = self.objects.get(handle)
        if item is None or item["kind"] != kind:
            raise ValueError("unknown, foreign-run or wrong-kind handle")
        return item

    def _preflight(self):
        if not self.motion_authorized:
            raise PermissionError("physical motion was not opted in")
        if self.motion_blocked or self.closed:
            raise RuntimeError("session requires environment recovery or is finished")
        report = self.backend.preflight()
        if not all(report.get(k) is True for k in ("station", "calibration", "safety")):
            raise RuntimeError("station/calibration/safety preflight failed")
        return report

    def observe(self):
        value = self.backend.observe()
        self.scene_revision += 1
        handle = self._store("observation", value)
        stamps = [
            m["host_arrival_time_s"] for m in value.get("media", []) if "host_arrival_time_s" in m
        ]
        if stamps:
            age = max(0.0, time.time() - min(stamps))
            self.objects[handle]["monotonic_s"] -= age
        return {"observation_id": handle, **copy.deepcopy(value)}

    def get_state(self):
        return copy.deepcopy(self.backend.get_state())

    def localize(self, query, observation_id, camera="wrist", region=None):
        if not isinstance(query, str) or not query.strip() or len(query) > 512:
            raise ValueError("query must identify the intended object")
        if camera not in ("wrist", "top"):
            raise ValueError("camera must be wrist or top")
        observation = self._get(observation_id, "observation")
        if time.monotonic() - observation["monotonic_s"] > self.reference_max_age_s:
            raise ValueError("observation too old for a new measurement")
        value = self.backend.localize(copy.deepcopy(observation["value"]), query, camera, region)
        # Partial/occluded/missing observations do not erase a valid reference.
        if value.get("status") != "measured":
            return copy.deepcopy(value)
        xyz = value.get("position_m")
        if (
            not isinstance(xyz, list)
            or len(xyz) != 3
            or not all(type(v) in (float, int) and math.isfinite(v) for v in xyz)
        ):
            raise ValueError("localizer returned invalid base-frame position")
        if value.get("frame") != "base_link":
            raise ValueError("localizer frame mismatch")
        reference = self._store(
            "object",
            {**value, "query": query, "camera": camera, "source_observation_id": observation_id},
            reference_epoch=self.reference_epoch,
            # Validity starts at observation acquisition, not when localized.
        )
        self.objects[reference]["monotonic_s"] = observation["monotonic_s"]
        return {
            "object_id": reference,
            **copy.deepcopy(value),
            "camera": camera,
            "position_source": "measured",
            "source_observation_id": observation_id,
        }

    def get_reference(self, object_id):
        item = self._get(object_id, "object")
        age = time.monotonic() - item["monotonic_s"]
        if (
            item["reference_epoch"] != self.reference_epoch
            or age > self.reference_max_age_s
            or not self.backend.reference_valid(copy.deepcopy(item["value"]))
        ):
            raise ValueError("same-run reference invalidated, stale or contradicted")
        return {
            **copy.deepcopy(item["value"]),
            "object_id": object_id,
            "position_source": "same_run_reference",
            "is_current_measurement": False,
            "age_s": age,
        }

    def plan_motion(self, poses, reference_ids=None, purpose="free_space"):
        if not isinstance(poses, list) or not 1 <= len(poses) <= 64:
            raise ValueError("provide 1..64 explicit fingertip poses")
        if purpose not in self.backend.capabilities()["motion_purposes"]:
            raise ValueError("station does not support this motion/contact purpose")
        references = [self.get_reference(h) for h in (reference_ids or [])]
        value = self.backend.plan_motion(copy.deepcopy(poses), references, purpose)
        if value.get("validated") is not True:
            raise ValueError("environment path validation did not pass")
        handle = self._store(
            "plan",
            value,
            scene_revision=self.scene_revision,
            reference_epoch=self.reference_epoch,
            reference_ids=list(reference_ids or []),
            consumed=False,
        )
        return {
            "plan_id": handle,
            "summary": copy.deepcopy(value.get("summary", {})),
            "poses": copy.deepcopy(poses),
            "purpose": purpose,
        }

    def execute_motion(self, plan_id):
        plan = self._get(plan_id, "plan")
        if plan["consumed"]:
            raise ValueError("plan already consumed")
        if (
            plan["scene_revision"] != self.scene_revision
            or plan["reference_epoch"] != self.reference_epoch
        ):
            raise ValueError("scene changed since planning; generate a new plan")
        for reference in plan["reference_ids"]:
            self.get_reference(reference)
        self._preflight()
        self.backend.validate_plan(copy.deepcopy(plan["value"]))
        plan["consumed"] = True
        try:
            result = self.backend.execute_motion(copy.deepcopy(plan["value"]))
            if result.get("ok") is not True:
                raise RuntimeError("execution did not confirm completion")
        except Exception:
            self.motion_blocked = True
            raise
        self.scene_revision += 1
        if plan["value"].get("purpose") != "free_space":
            self.reference_epoch += 1
        return result

    def set_gripper(self, opening_m):
        if type(opening_m) not in (float, int) or not math.isfinite(opening_m):
            raise ValueError("opening must be a finite number in metres")
        limit = self.backend.capabilities()["gripper_max_m"]
        if not 0 <= opening_m <= limit:
            raise ValueError("opening exceeds verified station gripper range")
        self._preflight()
        self.reference_epoch += 1  # Contact may move an object: never reuse its old pose blindly.
        self.scene_revision += 1
        try:
            result = self.backend.set_gripper(opening_m)
            if result.get("ok") is not True:
                raise RuntimeError("gripper execution not confirmed")
            return result
        except PreExecutionRejected:
            # References/plans remain invalidated; retry needs fresh checks.
            raise
        except Exception:
            self.motion_blocked = True
            raise

    def verify(self, predicate, arguments=None):
        if predicate == "task_complete":
            raise ValueError("final task label is only evaluated after finish")
        return copy.deepcopy(self.backend.verify(predicate, copy.deepcopy(arguments or {})))

    def home(self):
        self._preflight()
        self.reference_epoch += 1
        self.scene_revision += 1
        try:
            result = self.backend.home()
            if result.get("ok") is not True:
                raise RuntimeError("Home execution not confirmed")
            return result
        except Exception:
            self.motion_blocked = True
            raise

    def finish(self, claim):
        if claim not in ("success", "failed", "needs_help"):
            raise ValueError("claim must be success, failed or needs_help")
        result = self.backend.verify("task_complete", {})
        self.closed = True
        return {
            "agent_claim": claim,
            "environment_verification": result,
            "verified_success": result.get("status") == "passed",
            "automatic_home_or_release": False,
        }

    def feedback(self):
        # Every completed action returns new observation/state before another
        # teacher decision. A feedback failure locks further motion.
        try:
            result = {"observation": self.observe(), "state": self.get_state()}
            self.last_feedback = copy.deepcopy(result)
            return result
        except Exception:
            self.motion_blocked = True
            raise
