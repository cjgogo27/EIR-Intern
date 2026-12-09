"""Versioned policy API. Positions are metres in calibrated robot base frame."""

import inspect

API_VERSION = "agent-code-v2.1"
MUTATIONS = {"execute_motion", "set_gripper", "home"}
TERMINALS = MUTATIONS | {"finish"}
DESCRIPTIONS = {
    "observe": "Acquire RGB-D/images and synchronized state evidence. No robot motion.",
    "get_state": "Read fresh controller/gripper state. No motion.",
    "localize": "Measure an agent-named object in an existing observation; no revealing motion.",
    "get_reference": "Read a still-valid position measured earlier in THIS run; never report it as fresh.",
    "plan_motion": "Plan explicit agent-selected poses and clearances; validate IK/table/scene; no automatic pose adjustment or motion.",
    "execute_motion": "Execute one immutable checked plan, possibly many continuous waypoints; no grasp/place/home chaining.",
    "set_gripper": "Set opening in metres; no arm motion; contact alone does not prove grasp.",
    "verify": "Environment-owned, read-only evidence check; may return unknown.",
    "home": "Environment-owned checked Home primitive; no release and no task retry.",
    "finish": "Record agent completion claim and independent environment result; no motion/reset.",
}


def catalog(environment):
    return {
        "version": API_VERSION,
        "coordinates": {
            "position_unit": "m",
            "joint_unit": "rad",
            "frame": "base_link (NOT camera-relative or tabletop zero)",
            "pose_origin": "calibrated fingertip midpoint",
            "orientation": "R_base_link6, 3x3 proper rotation",
            "table_height": "environment calibration; never a policy-set safety threshold",
        },
        "decision_boundaries": {
            "agent_selects": [
                "approach direction and clearance from observed geometry",
                "fingertip poses, descent depth, lift height and obstacle-avoiding waypoints",
                "gripper opening, placement, release and whether to retry",
            ],
            "station_enforces": [
                "calibrated table, joint/workspace and body/gripper/payload constraints",
                "controller protection, checked recovery/Home and independent verification",
            ],
            "automatic_pose_adjustment": False,
            "capability_declaration_is_preflight_evidence": False,
            "grasp_evidence": "Object visibly leaves support and moves with the gripper; closure/contact alone is insufficient.",
            "after_plan_rejection": "If no motion was sent and motion is not blocked, choose a new observation or plan from the rejection reason.",
            "after_execution_fault": "Read-only inspection and environment recovery/help; never assume automatic controller recovery or retry.",
        },
        "tools": {
            name: {
                "signature": str(inspect.signature(getattr(environment, name))),
                "description": description,
                "physical_action": name in MUTATIONS,
                "ends_decision": name in TERMINALS,
            }
            for name, description in DESCRIPTIONS.items()
        },
    }
