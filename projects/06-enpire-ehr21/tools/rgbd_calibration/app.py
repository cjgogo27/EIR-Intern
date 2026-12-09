"""Local RGB-D capture/solve/validate web app. No CAN or robot-control API."""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import cv2
import numpy as np

from enpire.env.forge.piper.projection import align_native_depth
from tools.calibration_capture import DEFAULT_STATION, CaptureConfig
from tools.camera_calibration.core import Board, atomic_json, detect, pixel_rms
from tools.handeye_calibration.core import load_intrinsics
from tools.piper_realign_depth import overlay_edges
from tools.rgbd_calibration import capture, core

HERE = Path(__file__).resolve().parent


def identifier():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8]


class Live:
    def __init__(self, config, intrinsics):
        self.config, self.intrinsics = config, intrinsics
        self.lock = threading.Lock()
        self.frames = deque(maxlen=12)
        self.thread = None
        self.stop_event = threading.Event()
        self.role, self.error, self.jpeg = None, None, None

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(6)
            if self.thread.is_alive():
                raise RuntimeError("相机正在退出，请稍后再试")
        with self.lock:
            self.frames.clear()
            self.jpeg = None
        self.thread = None

    def start(self, role):
        if role not in ("top", "wrist"):
            raise ValueError("请选择 top 或 wrist")
        self.stop()
        self.role, self.error, self.stop_event = role, None, threading.Event()

        def publish(frame):
            core.check_capture(frame, self.intrinsics[role])
            corners = detect(frame["color"], Board())
            frame["corners"] = None if corners is None else corners.reshape(-1, 2)
            shown = frame["color"].copy()
            if corners is not None:
                cv2.drawChessboardCorners(shown, Board().pattern, corners, True)
            z = frame["depth"] * frame["scale_mm"] / 1000
            level = np.uint8(np.clip((z - 0.2) / 1.3, 0, 1) * 255)
            heat = cv2.applyColorMap(255 - level, cv2.COLORMAP_TURBO)
            heat[z <= 0] = 0
            heat = cv2.resize(heat, (640, 400))
            panel = np.zeros((480, 1280, 3), np.uint8)
            panel[:, :640] = shown
            panel[40:440, 640:] = heat
            cv2.putText(panel, "RAW RGB | corners", (10, 25), 0, 0.6, (0, 180, 255), 2)
            cv2.putText(panel, "NATIVE DEPTH (not aligned)", (650, 25), 0, 0.6, (0, 180, 255), 2)
            ok, encoded = cv2.imencode(".jpg", panel, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                raise RuntimeError("预览编码失败")
            with self.lock:
                self.frames.append(frame)
                self.jpeg = encoded.tobytes()

        def worker():
            try:
                capture.stream(self.config, role, self.stop_event, publish)
            except Exception as exc:
                self.error = str(exc)

        self.thread = threading.Thread(target=worker, daemon=True, name="rgbd-native-camera")
        self.thread.start()

    def state(self):
        with self.lock:
            last = self.frames[-1] if self.frames else None
        return dict(
            role=self.role,
            running=bool(self.thread and self.thread.is_alive()),
            error=self.error,
            age_s=None if last is None else time.monotonic() - last["stamp"],
            corners=0 if last is None or last["corners"] is None else len(last["corners"]),
        )

    def collect(self, count=3):
        start = time.monotonic()
        selected = []
        seen = set()
        while time.monotonic() - start < 20:
            if self.error:
                raise RuntimeError(self.error)
            with self.lock:
                frames = list(self.frames)
            for frame in frames:
                key = (frame["color_index"], frame["depth_index"])
                if frame["stamp"] > start and key not in seen:
                    selected.append(frame)
                    seen.add(key)
            if len(selected) >= count:
                return selected[:count]
            time.sleep(0.08)
        raise TimeoutError("等待新鲜 RGB-D 帧超时，请检查相机连接")


class Workbench:
    def __init__(self, config, intrinsics, root):
        self.config, self.intrinsics = config, intrinsics
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.busy, self.message, self.error = False, "请选择相机并连接，开始新一组摆放。", None
        self.live = Live(config, intrinsics)
        self.batch_cancel = threading.Event()
        self.edge_batch = None
        self.operation_thread = None
        self.closing = False
        latest = self.root / "latest.json"
        if latest.exists():
            sid = json.loads(latest.read_text())["session"]
            self.load(sid)
        else:
            self.new()

    def save(self):
        atomic_json(self.directory / "session.json", self.session)
        atomic_json(self.root / "latest.json", {"session": self.directory.name})

    def new(self):
        self.directory = self.root / identifier()
        self.directory.mkdir()
        self.session = dict(
            schema_version=1,
            id=self.directory.name,
            intrinsics=self.intrinsics,
            board=dict(columns=9, rows=6, square_mm=19.5),
            groups=[],
            results={},
            validations={},
            edge_groups=[],
        )
        self.save()

    def load(self, sid):
        if not sid or Path(sid).name != sid or sid in (".", ".."):
            raise ValueError("无效会话编号")
        directory = self.root / sid
        data = json.loads((directory / "session.json").read_text())
        for role in ("top", "wrist"):
            if data["intrinsics"][role]["sha256"] != self.intrinsics[role]["sha256"]:
                raise ValueError("恢复会话的内参不同，请使用原内参或新建输出目录")
        data.setdefault("edge_groups", [])
        self.directory, self.session = directory, data
        self.save()

    def state(self):
        with self.lock:
            return dict(
                busy=self.busy,
                message=self.message,
                error=self.error,
                live=self.live.state(),
                edge_batch=self.edge_batch,
                session=self.session,
                output=str(self.directory),
                available_sessions=[
                    p.name for p in sorted(self.root.iterdir()) if (p / "session.json").is_file()
                ],
            )

    def submit(self, action, data):
        if action == "cancel_edge_batch":
            self.batch_cancel.set()
            return
        with self.lock:
            if self.closing:
                raise ValueError("工作台正在关闭")
            if self.busy:
                raise ValueError("正在处理上一项操作，请稍候")
            self.busy, self.error = True, None
            self.batch_cancel.clear()

        def run():
            try:
                message = self.perform(action, data)
                with self.lock:
                    self.message = message
            except Exception as exc:
                with self.lock:
                    self.error = str(exc)
            finally:
                with self.lock:
                    self.busy = False

        with self.lock:
            if self.closing:
                self.busy = False
                raise ValueError("工作台正在关闭")
            self.operation_thread = threading.Thread(target=run, daemon=True, name="rgbd-workbench-operation")
            self.operation_thread.start()

    def close(self):
        """Finish the current write before releasing camera ownership."""
        with self.lock:
            self.closing = True
            self.batch_cancel.set()
            worker = self.operation_thread
        if worker is not None:
            worker.join(35)
            if worker.is_alive():
                raise RuntimeError("深度标定仍在保存或求解，请等待完成后重试关闭")
        self.live.stop()

    def groups(self, role, split):
        return [
            g
            for g in self.session["groups"]
            if g["role"] == role and g["split"] == split and g["enabled"]
        ]

    def invalidate(self, role, training=True):
        if training:
            self.session["results"].pop(role, None)
        self.session["validations"].pop(role, None)

    def perform(self, action, data):
        role = data.get("role", "top")
        if role not in ("top", "wrist"):
            raise ValueError("未知相机角色")
        if action == "connect":
            self.live.start(role)
            return f"{role} 正在连接原始 RGB 与深度流"
        if action == "disconnect":
            self.live.stop()
            return "相机已释放"
        if action == "new":
            self.new()
            return "已新建会话，旧数据保留"
        if action == "resume":
            self.load(data["id"])
            return "已恢复会话"
        if action == "capture_edges":
            return self.capture_edges(role, data)
        if action == "capture":
            return self.capture_group(role, data)
        if action == "toggle":
            group = next(g for g in self.session["groups"] if g["id"] == data["id"])
            group["enabled"] = not group["enabled"]
            self.invalidate(group["role"], group["split"] == "train")
            self.save()
            return "已更新样本使用状态，相关结果需要重新计算"
        if action == "solve":
            groups = self.groups(role, "train")
            observations = [core.read_observation(self.directory, g) for g in groups]
            if not groups:
                raise ValueError("尚无求解组")
            result = core.solve(
                observations,
                groups[0]["parameters"]["transform"],
                bool(data.get("fit_depth", False)),
            )
            result.update(
                group_ids=[g["id"] for g in groups],
                role=role,
                id=identifier(),
                intrinsics_sha256=self.intrinsics[role]["sha256"],
            )
            result.update(
                rgb_intrinsics=self.intrinsics[role]["data"],
                native_camera_parameters=groups[0]["parameters"],
                source_session=self.session["id"],
                transform_direction="p_color = R_depth_to_color @ p_depth + t",
                transform_translation_unit="mm",
                depth_correction="z_corrected_m = depth_scale_factor * z_native_m + depth_offset_m",
            )
            result["file"] = f"results/{role}_{result['id']}.json"
            (self.directory / "results").mkdir(exist_ok=True)
            atomic_json(self.directory / result["file"], result)
            self.session["results"][role] = result
            self.session["validations"].pop(role, None)
            self.save()
            return f"{role} 候选已求解，训练 RMS {result['after']['rms_mm']:.2f} mm；请用独立验证组检验"
        if action == "validate":
            candidate = self.session["results"].get(role)
            if candidate is None:
                raise ValueError("请先求解候选")
            groups = self.groups(role, "validation")
            if set(candidate["group_ids"]) & {g["id"] for g in groups}:
                raise ValueError("求解组与验证组不能重叠")
            report = core.validate(
                candidate,
                [core.read_observation(self.directory, g) for g in groups],
                float(data.get("tolerance_mm", 5)),
            )
            report.update(
                candidate_id=candidate["id"], group_ids=[g["id"] for g in groups], id=identifier()
            )
            report["overlays"] = [
                self.render_validation(g, candidate, report["id"]) for g in groups
            ]
            report["file"] = f"results/{role}_validation_{report['id']}.json"
            atomic_json(self.directory / report["file"], report)
            self.session["validations"][role] = report
            self.save()
            return f"{role} 独立平面验证{'通过' if report['plane_validation_passed'] else '未通过'}；仍须查看轮廓对齐图"
        raise ValueError("未知操作")

    def capture_group(self, role, data):
        split = data.get("split", "train")
        if split not in ("train", "validation"):
            raise ValueError("请选择求解组或独立验证组")
        state = self.live.state()
        if state["role"] != role or not state["running"]:
            raise ValueError("请先连接所选相机")
        delay = int(data.get("delay", 3))
        if not 0 <= delay <= 10:
            raise ValueError("倒计时范围为 0～10 秒")
        for remaining in range(delay, 0, -1):
            self.message = f"{remaining} 秒后采集，请让棋盘和相机停稳"
            time.sleep(1)
        frames = self.live.collect()
        if any(f["corners"] is None for f in frames):
            raise ValueError("本组有画面未找到完整的 54 个角点，请调整后重试")
        first = frames[0]
        corners = first["corners"]
        movement = max(
            min(pixel_rms(corners, f["corners"]), pixel_rms(corners, f["corners"][::-1]))
            for f in frames
        )
        if movement > 1:
            raise ValueError(f"采集期间角点移动 {movement:.2f} px，请固定并停稳后再保存")
        existing = [g for g in self.session["groups"] if g["role"] == role]
        if core.duplicate(corners, existing):
            raise ValueError("与已保存摆放太接近，请改变距离或倾角；连续帧不能算多个独立组")
        parameters = first["metadata"]["parameters"]
        if any(core.fingerprint(g["parameters"]) != core.fingerprint(parameters) for g in existing):
            raise ValueError("设备原始参数已改变，请新建会话")
        observation, annotated = core.extract(first, corners, self.intrinsics[role])
        gid = identifier()
        folder = self.directory / "groups" / gid
        folder.mkdir(parents=True)
        for index, frame in enumerate(frames):
            cv2.imwrite(str(folder / f"color_{index}.png"), frame["color"])
            cv2.imwrite(str(folder / f"depth_{index}.png"), frame["depth"])
        cv2.imwrite(str(folder / "annotated.png"), annotated)
        atomic_json(folder / "observation.json", observation)
        metadata = [
            {k: v for k, v in f.items() if k not in ("color", "depth", "corners")} for f in frames
        ]
        atomic_json(folder / "capture.json", metadata)
        group = dict(
            id=gid,
            role=role,
            split=split,
            enabled=True,
            corners=corners.tolist(),
            parameters=parameters,
            scale_mm=first["scale_mm"],
            observation_file=f"groups/{gid}/observation.json",
            observation_sha256=hashlib.sha256(
                (folder / "observation.json").read_bytes()
            ).hexdigest(),
            raw_sha256={
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in folder.iterdir()
                if p.suffix == ".png"
            },
            image=f"groups/{gid}/annotated.png",
            movement_px=movement,
            pnp_rms_px=observation["pnp_rms_px"],
            native_point_count=observation["native_point_count"],
            distance_mm=observation["plane_offset_m"] * 1000,
            normal=observation["normal"],
        )
        self.session["groups"].append(group)
        self.invalidate(role, split == "train")
        self.save()
        return f"已保存 {role} {'求解' if split == 'train' else '独立验证'}组，3 帧原始图像；请改变棋盘摆放"

    def capture_edges(self, role, data):
        """Capture ordinary objects using a pinned candidate; no board/PnP required."""
        candidate = self.session["results"].get(role)
        if candidate is None:
            raise ValueError("请先求解当前相机候选")
        state = self.live.state()
        if state["role"] != role or not state["running"]:
            raise ValueError("请先连接所选相机")
        count, interval, delay = (int(data.get(k, default)) for k, default in
                                  (("count", 1), ("interval", 10), ("delay", 3)))
        if not 1 <= count <= 30 or not 3 <= interval <= 120 or not 0 <= delay <= 10:
            raise ValueError("组数需为 1～30，组间等待 3～120 秒，首次倒计时 0～10 秒")
        label = str(data.get("label", "")).strip()[:120]
        batch_id = identifier()
        snapshot = f"results/edges_{batch_id}_candidate.json"
        (self.directory / "results").mkdir(exist_ok=True)
        atomic_json(self.directory / snapshot, candidate)
        self.edge_batch = dict(id=batch_id, total=count, completed=0, active=True)
        try:
            for index in range(count):
                seconds = delay if index == 0 else interval
                for remaining in range(seconds, 0, -1):
                    self.message = f"轮廓批量采集 {index + 1}/{count}：{remaining} 秒后拍摄，请摆好并停稳"
                    if self.batch_cancel.wait(1):
                        return f"批量采集已停止，保留 {index} 组数据"
                if self.batch_cancel.is_set():
                    return f"批量采集已停止，保留 {index} 组数据"
                self.message = f"轮廓批量采集 {index + 1}/{count}：正在保存 3 帧，请保持静止"
                frames = self.live.collect()
                for frame in frames:
                    core.check_capture(frame, self.intrinsics[role])
                    if core.fingerprint(frame["metadata"]["parameters"]) != core.fingerprint(
                        candidate["native_camera_parameters"]
                    ):
                        raise ValueError("原始相机参数与候选不同，请检查相机配置")
                gid = identifier()
                folder = self.directory / "groups" / gid
                folder.mkdir(parents=True)
                for i, frame in enumerate(frames):
                    for kind in ("color", "depth"):
                        if not cv2.imwrite(str(folder / f"{kind}_{i}.png"), frame[kind]):
                            raise OSError("原始图像保存失败")
                metadata = [{k: v for k, v in f.items() if k not in ("color", "depth", "corners")}
                            for f in frames]
                atomic_json(folder / "capture.json", metadata)
                group = dict(id=gid, role=role, batch_id=batch_id, label=label,
                             candidate_id=candidate["id"], candidate_file=snapshot,
                             candidate_sha256=hashlib.sha256((self.directory / snapshot).read_bytes()).hexdigest(),
                             parameters=frames[0]["metadata"]["parameters"],
                             scale_mm=frames[0]["scale_mm"], frame_count=len(frames),
                             physical_edge_alignment_verified=False,
                             raw_sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                                         for f in folder.glob("*.png")})
                group["image"] = self.render_validation(group, candidate, "edge_" + batch_id)
                group["file"] = f"groups/{gid}/edge_capture.json"
                atomic_json(self.directory / group["file"], group)
                self.session["edge_groups"].append(group)
                self.edge_batch["completed"] = index + 1
                self.save()
            return f"已保存 {count} 组 {role} 物体轮廓数据和新旧对比图；待检查轮廓，不自动判通过"
        finally:
            self.edge_batch["active"] = False

    def render_validation(self, group, candidate, validation_id):
        folder = self.directory / "groups" / group["id"]
        for name, digest in group["raw_sha256"].items():
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise ValueError("原始图像已变化，不能继续验证")
        depth = cv2.imread(str(folder / "depth_0.png"), cv2.IMREAD_UNCHANGED)
        image = cv2.imread(str(folder / "color_0.png"))
        p = group["parameters"]
        ref = self.intrinsics[group["role"]]["data"]
        before = align_native_depth(
            depth, group["scale_mm"], p["depthIntrinsic"], p["depthDistortion"], p["transform"], ref
        )
        # Re-encode corrected axial depth at micrometre precision only for the
        # shared uint16 projector; choose scale dynamically to cover range.
        z = depth * group["scale_mm"] / 1000
        corrected = z * candidate["depth_scale_factor"] + candidate["depth_offset_m"]
        corrected[(depth == 0) | (corrected <= 0)] = 0
        unit = max(float(corrected.max()) / 65534, 1e-6)
        encoded = np.rint(corrected / unit).astype(np.uint16)
        after = align_native_depth(
            encoded,
            unit * 1000,
            p["depthIntrinsic"],
            p["depthDistortion"],
            candidate["depth_to_color"],
            ref,
        )
        a, _ = overlay_edges(image, z, before)
        b, _ = overlay_edges(image, corrected, after)
        cv2.putText(a, "Factory D2C + measured RGB", (8, 22), 0, 0.5, (0, 0, 255), 1)
        cv2.putText(b, "Candidate D2C + measured RGB", (8, 22), 0, 0.5, (0, 0, 255), 1)
        relative = f"results/{group['role']}_{validation_id}_{group['id']}.jpg"
        cv2.imwrite(str(self.directory / relative), np.hstack((a, b)))
        return relative


def handler_for(workbench):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, payload, kind="application/json; charset=utf-8"):
            raw = (
                payload
                if isinstance(payload, bytes)
                else json.dumps(payload, ensure_ascii=False).encode()
            )
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            try:
                if path == "/":
                    self.reply(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
                elif path == "/status":
                    self.reply(200, workbench.state())
                elif path == "/preview.jpg":
                    with workbench.live.lock:
                        jpeg = workbench.live.jpeg
                    if jpeg is None:
                        self.reply(404, {"error": "相机尚无画面"})
                    else:
                        self.reply(200, jpeg, "image/jpeg")
                elif path.startswith("/files/"):
                    target = (workbench.directory / path.removeprefix("/files/")).resolve()
                    if not target.is_relative_to(workbench.directory) or not target.is_file():
                        raise ValueError("文件不存在")
                    kinds = {".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg"}
                    if target.suffix not in kinds:
                        raise ValueError("不支持的文件")
                    self.reply(200, target.read_bytes(), kinds[target.suffix])
                else:
                    self.reply(404, {"error": "Not found"})
            except (ValueError, OSError) as exc:
                self.reply(400, {"error": str(exc)})

        def do_POST(self):
            try:
                # Loopback-only UI, same-origin mutations.
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    raise ValueError("仅接受本页面请求")
                if self.path != "/action" or not self.headers.get("Content-Type", "").startswith(
                    "application/json"
                ):
                    raise ValueError("需要 JSON 操作请求")
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size < 16384:
                    raise ValueError("无效请求大小")
                data = json.loads(self.rfile.read(size))
                workbench.submit(data.pop("action"), data)
                self.reply(202, {"accepted": True})
            except (ValueError, KeyError) as exc:
                self.reply(400, {"error": str(exc)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", type=Path, default=DEFAULT_STATION)
    parser.add_argument("--top-intrinsics", type=Path, required=True)
    parser.add_argument("--wrist-intrinsics", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=18736)
    args = parser.parse_args()
    intrinsics = {r: load_intrinsics(getattr(args, r + "_intrinsics"), r) for r in ("top", "wrist")}
    workbench = Workbench(CaptureConfig.load(args.station), intrinsics, args.output)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(workbench))
    print(f"RGB-D calibration: http://127.0.0.1:{args.port}/", flush=True)
    try:
        server.serve_forever()
    finally:
        workbench.close()
        server.server_close()


if __name__ == "__main__":
    main()
