"""Opt-in live station for the configured yellow-cube/red-basket task.

No policy or task action sequence is embedded. Actual agent Python is consumed
through the same AgentSession bridge. Recorder implementation is unchanged.
"""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from .cube_station import CubeStation
from .piper import PiperPrimitives, StationServices
from .piper_readonly import assemble, close_components
from .session import AgentSession


class EvidencePiper(PiperPrimitives):
    def __init__(self, source, station):
        super().__init__(
            source.robot,
            source.geometry,
            source.tip_offset_m,
            services=StationServices(
                preflight=station.preflight,
                observe=station.observe,
                localize=station.localize,
                reference_valid=station.reference_valid,
                validate_scene=station.validate_scene,
                validate_gripper=station.validate_gripper,
                verify=station.verify,
                home=station.home,
            ),
            tip_floor_mm=station.tip_floor_mm,
            gripper_max_m=source.gripper_max_m,
            evidence_refs=source.evidence_refs,
        )
        self.station = station
        station.backend = self

    def plan_motion(self, poses, references, purpose):
        if self.station.recovery_only:
            raise ValueError("受限恢复会话禁止机械臂运动规划")
        return super().plan_motion(poses, references, purpose)

    def execute_motion(self, plan):
        if self.station.recovery_only:
            raise ValueError("受限恢复会话禁止机械臂运动")
        return super().execute_motion(plan)

    def home(self):
        if self.station.recovery_only:
            raise ValueError("受限恢复仅支持已处于近零位置的空爪闭合")
        return super().home()

    def set_gripper(self, opening_m):
        if self.station.recovery_only and opening_m != 0.0:
            raise ValueError("受限恢复只允许空爪闭合到0")
        result = super().set_gripper(opening_m)
        self.station.gripper_completed(opening_m, result)
        return result


def query_continuous_firmware(robot):
    """Read-only query preserved from the former connection setup.

    GetPiperFirmwareVersion only reads the SDK cache. Connection intentionally
    uses piper_init=False, so the explicit query is needed on every new connection.
    """
    robot._sdk.SearchPiperFirmwareVersion()
    deadline = time.monotonic() + 2.0
    while robot._sdk.GetPiperFirmwareVersion() != "S-V1.8-2" and time.monotonic() < deadline:
        time.sleep(0.05)
    version = robot._sdk.GetPiperFirmwareVersion()
    report = {
        "event": "continuous_firmware_preflight",
        "time": time.time(),
        "firmware": version,
        "motion_command_sent": False,
        "controller_configuration_written": False,
    }
    robot._log(report)
    if version != "S-V1.8-2":
        raise ValueError("连续路径固件核验未通过: " + str(version))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--authorize-motion", action="store_true")
    parser.add_argument(
        "--recover-open-from",
        type=Path,
        help="Environment-only prior run evidence; restricts session to closing an empty gripper",
    )
    parser.add_argument(
        "--resume-empty-from",
        type=Path,
        help="Environment-reviewed continuation of a completed empty-gripper approach",
    )
    parser.add_argument(
        "--resume-validation-from",
        type=Path,
        help="Environment audit of the reviewed open-pose wrist precheck rejection",
    )
    parser.add_argument("--timeout-s", type=float, default=600)
    args = parser.parse_args()
    if not 0 < args.timeout_s <= 3600:
        parser.error("timeout must be in (0, 3600]")
    if (
        sum(
            v is not None
            for v in (args.recover_open_from, args.resume_empty_from, args.resume_validation_from)
        )
        > 1
    ):
        parser.error("recovery and continuation modes are mutually exclusive")
    source, robot, cameras, recorder = assemble(args.run_dir / "station")
    session = None
    try:
        firmware = query_continuous_firmware(robot) if args.recover_open_from is None else None
        extrinsics_path = Path(os.environ["ENPIRE_EXTRINSICS"])
        extrinsics = json.loads(extrinsics_path.read_text())
        calibration_session_path = extrinsics_path.parent / extrinsics["session"]
        if (
            hashlib.sha256(calibration_session_path.read_bytes()).hexdigest()
            != extrinsics["session_sha256"]
        ):
            raise ValueError("手眼标定来源会话哈希不一致")
        calibration_session = json.loads(calibration_session_path.read_text())
        urdf = Path(__file__).resolve().parents[1] / "assets/piper_description.urdf"
        if hashlib.sha256(urdf.read_bytes()).hexdigest() != calibration_session["urdf_sha256"]:
            raise ValueError("当前URDF与标定来源不一致")
        intrinsics = {}
        for role in ("top", "wrist"):
            path = Path(os.environ["ENPIRE_" + role.upper() + "_INTRINSICS"])
            if (
                hashlib.sha256(path.read_bytes()).hexdigest()
                != calibration_session["intrinsics"][role]["sha256"]
            ):
                raise ValueError("RGB内参与手眼标定版本不一致")
            data = json.loads(path.read_text())
            if data.get("role") != role or data.get("image_size") != [640, 480]:
                raise ValueError("RGB内参与相机角色/尺寸不匹配")
            intrinsics[role] = data
            (args.run_dir / "station" / f"{role}_intrinsics.json").write_bytes(path.read_bytes())
        station = CubeStation(
            source,
            intrinsics,
            args.run_dir / "station/evidence",
            recovery_from=args.recover_open_from,
            resume_from=args.resume_empty_from,
            validation_resume_from=args.resume_validation_from,
        )
        station.recording_check = lambda: (
            recorder.thread is not None
            and recorder.thread.is_alive()
            and not recorder.errors
            and all(recorder.counts.get(role, 0) > 0 for role in ("top", "wrist"))
        )
        initial = station.observe()
        station._require_scene()
        backend = EvidencePiper(source, station)
        # Current Home itself must pass geometry and scene checks before arming.
        q = robot.read_state(require_enabled=True).joints_rad
        backend._check_table(q, [q])
        station.validate_scene(q, [q], [], "free_space")
        if station.verify("empty_gripper", {})["status"] != "passed":
            raise ValueError("初始空爪证据不足")
        report = backend.preflight()
        if not all(report.get(k) is True for k in ("station", "calibration", "safety")):
            raise ValueError("真实站点预检未通过")
        readiness = args.run_dir / "station/live_readiness.json"
        readiness.write_text(
            json.dumps(
                {
                    "preflight": report,
                    "initial_observation": initial,
                    "motion_authorized": args.authorize_motion,
                    "continuous_firmware": firmware,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        backend.evidence_refs = {
            **source.evidence_refs,
            "station": str(readiness.resolve()),
            "safety": str(readiness.resolve()),
        }
        session = AgentSession(
            args.run_dir / "session",
            backend,
            args.task,
            motion_authorized=args.authorize_motion,
            decision_source="teacher_model",
        )
        inbox = session.root / "responses"
        inbox.mkdir()
        (session.root / "deliveries").mkdir()
        while not session.env.closed:
            session.capture_feedback()
            request = session.request()
            print(
                json.dumps(
                    {"request": str(session.root / "requests" / (request["request_id"] + ".json"))}
                ),
                flush=True,
            )
            response = inbox / (request["request_id"] + ".json")
            deadline = time.monotonic() + args.timeout_s
            while not response.exists():
                if time.monotonic() >= deadline:
                    session._event({"type": "teacher_timeout", "automatic_motion": False})
                    return 2
                time.sleep(0.1)
            delivery = session.root / "deliveries" / (request["request_id"] + ".json")
            if delivery.exists():
                item = json.loads(delivery.read_text())
                session.record_media_delivery(
                    request["request_id"], item["media"], item["preprocessing"]
                )
            result = session.submit(json.loads(response.read_text()))
            print(
                json.dumps({"decision_id": result["decision_id"], "status": result["status"]}),
                flush=True,
            )
        return 0
    finally:
        if session is not None:
            try:
                session._event({"type": "final_live_state", "state": session.env.get_state()})
            except Exception as exc:
                session._event({"type": "final_state_unavailable", "error": str(exc)})
        close_components(robot, cameras, recorder)


if __name__ == "__main__":
    raise SystemExit(main())
