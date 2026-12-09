"""Two-stage fixed-board workbench. Hardware opens only on Connect."""
import argparse
import json
import queue
import threading
import time
import tkinter as tk
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image, ImageTk

from tools.calibration_capture import (
    DEFAULT_STATION,
    CaptureConfig,
    check_frame_intrinsics,
    ensure_profile_match,
    frame_metadata,
    sdk_camera_worker,
)
from tools.camera_calibration.core import Board, atomic_json

from .core import (
    board_pose,
    digest,
    load_intrinsics,
    load_reused_wrist,
    locate_board_with_known_wrist,
    solve_top,
    solve_wrist,
    validate_reused_wrist,
)
from .feedback import Receiver, forward, stable_pose


class App:
    def __init__(self, root, output, wrist=None, top=None, urdf=None, session=None, station=None):
        from enpire.env.forge.piper.kinematics import PiperKinematics
        self.capture_config = CaptureConfig.load(station or DEFAULT_STATION)
        wrist = wrist or self.capture_config.asset("wrist_intrinsics")
        top = top or self.capture_config.asset("top_intrinsics")
        self.root = root
        self.urdf = Path(urdf or self.capture_config.asset("urdf")).resolve()
        self.geometry = PiperKinematics(self.urdf, np.eye(4))
        self.output = Path(output).expanduser().resolve()
        self.directory = None
        self.intrinsics = {}
        self.samples = []
        self.results = {}
        self.reused_wrist = None
        self.live = self.frozen = None
        self.camera_thread = self.receiver = None
        self.stop = threading.Event()
        self.mailbox = queue.Queue(maxsize=1)
        self.busy = False
        self.role = tk.StringVar(value="wrist")
        self.can = tk.StringVar(value=self.capture_config.data.get("can_interface", ""))
        self.source = tk.StringVar()
        self.status = tk.StringVar(value="先加载两台相机内参，确认准备后连接 wrist。")
        self.info = tk.StringVar()
        self.feedback = tk.StringVar(value="关节反馈：未连接")
        self.ready = tk.BooleanVar(value=False)
        self.wrist_mount_unchanged = tk.BooleanVar(value=False)
        self.origin_ok = tk.BooleanVar(value=False)
        self.image_tk = None
        self.scale = 1
        root.title("手眼标定 · wrist 辅助 top · 固定棋盘")
        root.geometry("1280x900")
        root.minsize(1100, 820)
        outer = ttk.Frame(root, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="手眼标定：先 wrist → 再 top", font=("sans-serif", 18, "bold")).pack(anchor="w")
        ttk.Label(outer, text="棋盘始终固定在桌面 · 9×6 内角点 · 格长 19.5 mm · 世界坐标系 = base_link").pack(anchor="w", pady=5)
        bar = ttk.Frame(outer)
        bar.pack(fill="x")
        self.config_buttons = []
        for role in ("wrist", "top"):
            button = ttk.Button(bar, text=f"加载 {role} 内参…", command=lambda r=role: self.guard(lambda: self.load(r)))
            button.pack(side="left", padx=3)
            self.config_buttons.append(button)
        ttk.Button(bar, text="恢复采集组…", command=lambda: self.guard(self.restore_dialog)).pack(side="left", padx=3)
        ttk.Button(bar, text="仅更新 top：加载已有 wrist 外参…",
                   command=lambda: self.guard(self.load_wrist_dialog)).pack(side="left", padx=3)
        ttk.Checkbutton(outer, variable=self.wrist_mount_unchanged,
                        text="复用 wrist 时确认：同一腕部相机与 link6 的安装、镜头设置及机器人几何/零位未改变").pack(anchor="w", pady=3)
        ttk.Label(outer, textvariable=self.info, wraplength=1200).pack(anchor="w", pady=6)
        ttk.Checkbutton(outer, variable=self.ready,
                        text="已确认：实机与当前标准 Piper 模型一致；相机牢固；棋盘固定且原点已标记（两阶段不移动棋盘）").pack(anchor="w")
        control = ttk.Frame(outer)
        control.pack(fill="x", pady=7)
        self.stage_combo = ttk.Combobox(control, textvariable=self.role, values=("wrist", "top"), state="readonly", width=8)
        self.stage_combo.pack(side="left")
        self.stage_combo.bind("<<ComboboxSelected>>", lambda _: self.change_role())
        ttk.Label(control, text="彩色设备").pack(side="left", padx=4)
        self.device_entry = ttk.Entry(control, textvariable=self.source, width=50)
        self.device_entry.pack(side="left", fill="x", expand=True)
        self.device_entry.configure(state="readonly")
        ttk.Label(control, text="CAN").pack(side="left", padx=4)
        interfaces = [p.name for p in Path('/sys/class/net').glob('*') if (p / 'type').read_text().strip() == '280']
        self.can_combo = ttk.Combobox(control, textvariable=self.can, values=interfaces, width=14)
        self.can_combo.pack(side="left")
        if len(interfaces) == 1:
            self.can.set(interfaces[0])
        self.connect_button = ttk.Button(control, text="连接 / 只读反馈", command=lambda: self.guard(self.connect))
        self.connect_button.pack(side="left", padx=4)
        ttk.Button(control, text="断开", command=self.disconnect).pack(side="left")
        ttk.Label(outer, textvariable=self.feedback).pack(anchor="w")
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True, pady=6)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(left, width=640, height=480, bg="#182735", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.select_origin)
        self.canvas.bind("<Configure>", lambda _: self.render())
        ttk.Label(left, text="冻结后：点击靠近实体标记的内角点原点。红圈 O 为原点，X 沿长边，Y 沿短边。", wraplength=730).pack(anchor="w", pady=5)
        actions = ttk.Frame(left)
        actions.pack(fill="x")
        ttk.Button(actions, text="① 停稳后冻结", command=lambda: self.guard(self.freeze)).pack(side="left", padx=3)
        ttk.Button(actions, text="恢复预览 / 重拍", command=self.resume).pack(side="left", padx=3)
        ttk.Button(actions, text="② 保存这一组", command=lambda: self.guard(self.save_sample)).pack(side="left", padx=3)
        ttk.Checkbutton(left, text="原点 O 和 X/Y 方向与棋盘实体标记一致；棋盘仍在原位", variable=self.origin_ok).pack(anchor="w", pady=5)
        right = ttk.Frame(body, width=320)
        right.pack(side="left", fill="both", padx=(12, 0))
        ttk.Label(right, text="已保存样本（自动保存原图和位姿）").pack(anchor="w")
        self.tree = ttk.Treeview(right, columns=("role", "use", "rms"), show="headings", height=12, selectmode="browse")
        for key, label, width in (("role", "相机 / 序号", 110), ("use", "使用", 45), ("rms", "像素 RMS", 80)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, stretch=False)
        self.tree.pack(fill="both", expand=True)
        ttk.Button(right, text="查看选中样本", command=lambda: self.guard(self.review)).pack(fill="x", pady=3)
        ttk.Button(right, text="排除 / 恢复选中样本", command=lambda: self.guard(self.toggle)).pack(fill="x", pady=5)
        self.wrist_solve_button = ttk.Button(right, text="③ 求解 wrist", command=lambda: self.guard(lambda: self.solve("wrist")))
        self.wrist_solve_button.pack(fill="x", pady=3)
        ttk.Button(right, text="④ 求解 top 并导出", command=lambda: self.guard(lambda: self.solve("top"))).pack(fill="x", pady=3)
        self.report = tk.Text(right, width=36, height=10, wrap="word")
        self.report.pack(fill="x", pady=5)
        ttk.Label(outer, textvariable=self.status, wraplength=1220, foreground="#135a80").pack(anchor="w", pady=5)
        ttk.Label(outer, text="完整标定：wrist 20～30 组 → 求解 wrist → top 3～5 张。仅更新 top：加载旧 wrist 外参 → wrist 3～5 组定位新棋盘 → top 3～5 张。\n只用 RGB；拟合残差用于诊断，未执行最终抓取验证。此界面通过你已有的操作方式配合变换机械臂姿态。").pack(anchor="w")
        for role, path in (("wrist", wrist), ("top", top)):
            if path:
                self.intrinsics[role] = load_intrinsics(path, role)
        if session:
            self.restore(session)
        self.change_role()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)

    def guard(self, action):
        try:
            action()
        except Exception as exc:
            self.status.set(str(exc))
            messagebox.showerror("未完成", str(exc), parent=self.root)

    def load(self, role):
        if self.samples or self.connected() or self.reused_wrist:
            raise ValueError("采集组内参已锁定；请新开工作台以使用另一套内参")
        path = filedialog.askopenfilename(title=f"选择 {role} intrinsics.json", filetypes=[("JSON", "*.json")])
        if path:
            self.intrinsics[role] = load_intrinsics(path, role)
            self.change_role()
            self.refresh()

    def load_wrist_dialog(self):
        path = filedialog.askopenfilename(title="选择已有 extrinsics.json（仅复用 wrist）",
                                          filetypes=[("JSON", "*.json")])
        if path:
            self.import_wrist(path)

    def import_wrist(self, path):
        if self.connected() or self.samples or self.directory or self.results:
            raise ValueError("请在未采集、已断开的新窗口加载旧 wrist 外参；不能混合旧棋盘样本")
        if len(self.intrinsics) != 2:
            raise ValueError("请先加载两台相机内参")
        source = load_reused_wrist(path, self.intrinsics["wrist"], digest(self.urdf))
        self.reused_wrist = source
        self.wrist_mount_unchanged.set(False)
        self.ready.set(False)
        self.role.set("wrist")
        self.change_role()
        self.refresh()
        self.status.set("已加载旧 wrist 外参，未复用旧棋盘或 top 坐标。确认 wrist 安装未变后，采集新棋盘 3～5 组 wrist 停稳观测。")

    def check_reused_wrist(self):
        if self.reused_wrist:
            validate_reused_wrist(self.reused_wrist, self.intrinsics["wrist"], digest(self.urdf))
            if not self.wrist_mount_unchanged.get():
                raise ValueError("请确认 wrist 相机安装、镜头设置及机器人几何/零位未改变；否则需要完整标定")

    def workflow(self):
        return "fixed_board_reused_wrist_top" if self.reused_wrist else "fixed_board_wrist_assisted_top"

    def connected(self):
        return self.camera_thread is not None and self.camera_thread.is_alive()

    def change_role(self):
        self.resume()
        self.live = None
        self.canvas.delete("all")
        self.source.set(self.capture_config.source(self.role.get()))
        self.status.set("wrist：棋盘不动，改变腕部视角，停稳后冻结。" if self.role.get() == "wrist"
                        else "top：保持棋盘原位，用与 wrist 相同的实体原点。重复拍 3～5 张即可。")

    def connect(self):
        if self.connected():
            raise ValueError("相机已连接或正在退出，请稍候")
        if not self.ready.get() or len(self.intrinsics) != 2:
            raise ValueError("请先加载两台内参并确认场景和模型")
        self.check_reused_wrist()
        role = self.role.get()
        if role == "top" and "wrist" not in self.results:
            raise ValueError("先完成 wrist 求解或新棋盘定位，再连接 top")
        self.capture_config.check_intrinsics_identity(role, self.intrinsics[role])
        if role == "wrist" and not self.can.get().strip():
            raise ValueError("请选择已配置的 CAN 接口")
        self.stop = threading.Event()
        self.mailbox = queue.Queue(maxsize=1)
        self.live = self.frozen = None
        if role == "wrist":
            self.receiver = Receiver(self.can.get().strip())
            self.receiver.thread.start()
        self.camera_thread = threading.Thread(target=sdk_camera_worker,
            args=(self.capture_config, role, Board(), self.stop, self.mailbox), daemon=True)
        self.camera_thread.start()
        self.stage_combo.configure(state="disabled")
        self.device_entry.configure(state="disabled")
        self.can_combo.configure(state="disabled")
        self.status.set("已开始连接；等待实时图像和反馈。移动结束后请静止至少 2 秒。")

    def disconnect(self):
        self.stop.set()
        if self.receiver:
            self.receiver.close()
        self.live = None
        self.frozen = None
        self.busy = False
        self.origin_ok.set(False)
        self.canvas.delete("all")
        self.status.set("正在释放连接。已保存的数据保留。")

    def poll(self):
        try:
            while True:
                kind, value = self.mailbox.get_nowait()
                if kind == "error":
                    self.disconnect()
                    self.status.set(value)
                elif not self.stop.is_set():
                    self.live = value
                    if self.frozen is None:
                        self.render()
        except queue.Empty:
            pass
        if not self.connected():
            self.stage_combo.configure(state="readonly")
            self.device_entry.configure(state="readonly")
            self.can_combo.configure(state="normal")
            if self.receiver:
                self.receiver.close()
        if self.receiver and self.role.get() == "wrist":
            history = self.receiver.snapshot()
            if self.receiver.error:
                self.feedback.set("反馈错误：" + self.receiver.error)
            elif history:
                age = time.monotonic() - history[-1][0]
                angles = "  ".join(f"{v:.1f}" for v in np.rad2deg(history[-1][1]))
                self.feedback.set(f"六关节 / deg：{angles}    反馈年龄 {age:.2f} s")
            else:
                self.feedback.set("等待六关节反馈；本工具不会配置 CAN 或请求使能")
        elif self.role.get() == "top":
            self.feedback.set("top 阶段使用本组 wrist 求得的棋盘基座位姿")
        self.root.after(80, self.poll)

    def freeze(self):
        if self.busy:
            raise ValueError("正在检查停稳，请稍候")
        if not self.connected() or self.stop.is_set() or self.live is None:
            raise ValueError("请先连接并获取图像")
        image, corners, stamp, seq = self.live[:4]
        metadata = frame_metadata(self.live)
        if metadata:
            check_frame_intrinsics(self.intrinsics[self.role.get()], metadata)
        if time.monotonic() - stamp > 0.5 or corners is None:
            raise ValueError("图像过期或未检测到全部 54 个角点")
        self.frozen = {"image": image.copy(), "corners": corners.copy(), "stamp": stamp,
                       "sequence": seq, "role": self.role.get(), "pose": None,
                       "origin_selected": False, "source": self.source.get(),
                       "capture_metadata": metadata}
        self.origin_ok.set(False)
        self.render()
        self.busy = True
        self.status.set("正在检查图像前后关节是否停稳…")
        frozen = self.frozen
        self.root.after(550, lambda: self.guard(lambda: self.finish_freeze(frozen)))

    def finish_freeze(self, frozen):
        if self.frozen is not frozen:
            return
        self.busy = False
        if frozen["role"] == "wrist":
            if self.receiver is None or self.receiver.error:
                raise ValueError("关节反馈不可用，请检查 CAN 后重拍")
            q, timing = stable_pose(self.receiver.snapshot(), frozen["stamp"])
            frozen["pose"] = forward(self.geometry, q)
            frozen["joints_rad"] = q.tolist()
            frozen["timing"] = timing
        self.status.set("已冻结。点击与实体标记对应的棋盘内角点原点，核对 O/X/Y，然后勾选确认并保存。")

    def select_origin(self, event):
        if self.frozen is None or self.busy or self.frozen.get("review"):
            return
        points = self.frozen["corners"].reshape(-1, 2)
        click = np.array([event.x, event.y]) / self.scale
        distance = np.linalg.norm(points - click, axis=1)
        index = int(np.argmin(distance))
        if distance[index] > 20 or index not in (0, 53):
            self.status.set("请选择红圈或对角端点所对应的内角点；应与实体标记一致。")
            return
        if index == 53:
            self.frozen["corners"] = self.frozen["corners"][::-1].copy()
        self.frozen["origin_selected"] = True
        self.origin_ok.set(False)
        self.render()
        self.status.set("原点已选定。核对 O 与 X/Y 方向，勾选下方确认，再保存这一组。")

    def resume(self):
        self.frozen = None
        self.busy = False
        self.origin_ok.set(False)
        self.canvas.delete("all")
        self.render()

    def review(self):
        selected = self.tree.selection()
        if not selected:
            return
        sample = next(s for s in self.samples if s["id"] == selected[0])
        image = cv2.imread(str(self.directory / sample["image"]))
        if image is None:
            raise ValueError("原图缺失或无法读取")
        self.busy = False
        self.origin_ok.set(False)
        self.frozen = {"image": image, "corners": np.asarray(sample["corners"], np.float32).reshape(-1, 1, 2),
                       "review": True, "origin_selected": False}
        self.render()
        self.status.set("正在回看已保存样本。继续采集请点击恢复预览。")

    def render(self):
        data = self.frozen
        if data:
            image, corners = data["image"].copy(), data["corners"]
        elif self.live:
            image, corners = self.live[0].copy(), self.live[1]
        else:
            return
        if corners is not None:
            cv2.drawChessboardCorners(image, Board().pattern, corners, True)
            points = corners.reshape(-1, 2).astype(int)
            origin = tuple(points[0])
            cv2.circle(image, origin, 9, (0, 0, 255), 2)
            for index, text, color in ((0, "O", (0, 0, 255)), (8, "X", (0, 0, 255)), (45, "Y", (0, 200, 0))):
                point = tuple(points[index])
                cv2.putText(image, text, point, cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                if index:
                    cv2.arrowedLine(image, origin, point, color, 2)
        self.scale = min(max(1, self.canvas.winfo_width()) / image.shape[1],
                         max(1, self.canvas.winfo_height()) / image.shape[0])
        view = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        view = view.resize((max(1, int(view.width * self.scale)), max(1, int(view.height * self.scale))))
        self.image_tk = ImageTk.PhotoImage(view)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.image_tk, anchor="nw")

    def invalidate(self, role):
        self.results.pop("top", None)
        if role == "wrist":
            self.results.pop("wrist", None)
        if self.directory and (self.directory / "extrinsics.json").exists():
            (self.directory / "extrinsics.json").rename(self.directory / f"extrinsics_superseded_{uuid4().hex[:8]}.json")

    def save_sample(self):
        f = self.frozen
        if f and f.get("review"):
            raise ValueError("回看图像不能再次保存，请恢复预览后采集")
        if self.busy or f is None or not f["origin_selected"] or not self.origin_ok.get() or not self.ready.get():
            raise ValueError("请先冻结、点击实体标记对应的原点并勾选确认")
        if f["role"] == "wrist" and f["pose"] is None:
            raise ValueError("这张图没有有效的停稳关节位姿，请重拍")
        self.check_reused_wrist()
        ensure_profile_match([sample for sample in self.samples if sample['role'] == f['role']],
                             f.get('capture_metadata'))
        pose, rms = board_pose(f["image"], f["corners"], self.intrinsics[f["role"]])
        if f["role"] == "wrist":
            for s in self.samples:
                if s["role"] == "wrist" and s["enabled"]:
                    if np.max(np.abs(np.asarray(s["joints_rad"]) - f["joints_rad"])) < np.deg2rad(2):
                        raise ValueError("与已有姿态太接近，请改变机械臂姿态后采集")
        if self.directory is None:
            name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex[:8]
            self.directory = self.output / name
            (self.directory / "images").mkdir(parents=True)
        ident = uuid4().hex[:12]
        image_path = f"images/{f['role']}_{ident}.png"
        if not cv2.imwrite(str(self.directory / image_path), f["image"]):
            raise ValueError("原图保存失败")
        sample = {"id": ident, "role": f["role"], "enabled": True, "image": image_path,
                  "corners": f["corners"].reshape(-1, 2).tolist(), "T_camera_board": pose.tolist(),
                  "pnp_rms_px": rms, "origin_operator_confirmed": True,
                  "source": f["source"], "captured_at": datetime.now(timezone.utc).isoformat(),
                  "image_host_monotonic_s": f["stamp"],
                  "capture_metadata": f.get("capture_metadata")}
        if f["role"] == "wrist":
            sample.update(T_base_link6=f["pose"].tolist(), joints_rad=f["joints_rad"], timing=f["timing"])
        self.invalidate(f["role"])
        self.samples.append(sample)
        self.persist()
        self.resume()
        self.refresh()
        self.status.set(f"已保存 {f['role']}，像素 RMS {rms:.3f}。目录：{self.directory}")

    def persist(self):
        if self.directory:
            atomic_json(self.directory / "session.json", {
                "schema_version": 1, "workflow": self.workflow(),
                "reused_wrist": self.reused_wrist,
                "wrist_mount_unchanged_operator_confirmed": self.wrist_mount_unchanged.get(),
                "board": asdict(Board()), "translation_unit": "m",
                "base_frame": "base_link", "reference_frame": "link6",
                "urdf_path": str(self.urdf), "urdf_sha256": digest(self.urdf),
                "intrinsics": self.intrinsics, "samples": self.samples, "results": self.results,
                "board_unmoved_operator_confirmed": self.ready.get(),
                "independent_accuracy_verified": False, "applied_to_robot": False})

    def toggle(self):
        selected = self.tree.selection()
        if selected:
            sample = next(s for s in self.samples if s["id"] == selected[0])
            sample["enabled"] = not sample["enabled"]
            self.invalidate(sample["role"])
            self.persist()
            self.refresh()

    def solve(self, role):
        if not self.ready.get():
            raise ValueError("请确认棋盘在整个采集过程中保持原位")
        self.check_reused_wrist()
        if role == "top" and "wrist" not in self.results:
            raise ValueError("请先求解 wrist 或定位新棋盘")
        samples = [s for s in self.samples if s["role"] == role and s["enabled"]]
        if role == "wrist":
            result = (locate_board_with_known_wrist(samples, self.reused_wrist)
                      if self.reused_wrist else solve_wrist(samples))
        else:
            result = solve_top(samples, self.results["wrist"])
        self.invalidate(role)
        self.results[role] = result
        self.persist()
        if role == "top":
            atomic_json(self.directory / "extrinsics.json", {
                "schema_version": 1, "workflow": self.workflow(),
                "reused_wrist": self.reused_wrist,
                "wrist_mount_unchanged_operator_confirmed": self.wrist_mount_unchanged.get(),
                "translation_unit": "m", "transform_direction": "p_A = T_A_B @ p_B",
                "base_frame": "base_link", "reference_frame": "link6", "camera_frame": "RGB optical",
                "T_world_base": np.eye(4).tolist(),
                "T_link6_wrist": self.results["wrist"]["T_link6_wrist"],
                "T_base_board": self.results["wrist"]["T_base_board"],
                "T_base_top": result["T_base_top"],
                "diagnostics": self.results, "session": "session.json",
                "session_sha256": digest(self.directory / "session.json"),
                "independent_accuracy_verified": False, "applied_to_robot": False})
        self.refresh()
        self.status.set(("新棋盘已定位，wrist 外参未修改。断开后切换 top；棋盘保持原位。" if self.reused_wrist else
                         "wrist 已求解并保存。断开后切换 top；棋盘继续保持原位。") if role == "wrist"
                        else f"top 已求解；结果已保存到 {self.directory / 'extrinsics.json'}")

    def restore_dialog(self):
        path = filedialog.askopenfilename(title="恢复手眼 session.json", filetypes=[("JSON", "*.json")])
        if path:
            self.restore(path)

    def restore(self, path):
        if self.connected() or self.samples:
            raise ValueError("请在尚未采集且已断开的新窗口中恢复")
        data = json.loads(Path(path).read_text())
        if data.get("workflow") not in ("fixed_board_wrist_assisted_top", "fixed_board_reused_wrist_top") or data.get("urdf_sha256") != digest(self.urdf):
            raise ValueError("采集组格式或运动学模型不同")
        reused = data.get("reused_wrist")
        if data["workflow"] == "fixed_board_reused_wrist_top" and not reused:
            raise ValueError("复用模式会话缺少旧 wrist 外参")
        if reused:
            validate_reused_wrist(reused, data["intrinsics"]["wrist"], digest(self.urdf))
            solved = data["results"].get("wrist")
            if solved and not np.array_equal(solved["T_link6_wrist"], reused["T_link6_wrist"]):
                raise ValueError("复用会话中的 wrist 外参发生了改变")
        self.reused_wrist = reused
        self.wrist_mount_unchanged.set(False)
        self.directory = Path(path).resolve().parent
        self.intrinsics, self.samples, self.results = data["intrinsics"], data["samples"], data["results"]
        self.ready.set(False)
        self.change_role()
        self.refresh()
        self.status.set("已恢复。必须确认棋盘、基座和相机安装从上次采集以来均未改变；否则请新建采集组。")

    def refresh(self):
        self.wrist_solve_button.configure(text="③ 定位新棋盘（保留 wrist 外参）" if self.reused_wrist else "③ 求解 wrist")
        self.info.set(" | ".join(f"{r}: {v['path']}" for r, v in self.intrinsics.items()) or "尚未加载内参")
        legacy = [r for r, v in self.intrinsics.items() if not v['data'].get('capture_profile')]
        if legacy:
            self.info.set(self.info.get() + " | 旧内参尚未核验 SDK 成像配置：" + ", ".join(legacy))
        if self.reused_wrist:
            self.info.set(self.info.get() + " | 复用 wrist：" + self.reused_wrist["path"])
        for item in self.tree.get_children():
            self.tree.delete(item)
        counts = {"wrist": 0, "top": 0}
        for s in self.samples:
            counts[s["role"]] += 1
            self.tree.insert("", "end", iid=s["id"], values=(f"{s['role']} {counts[s['role']]}",
                              "是" if s["enabled"] else "否", f"{s['pnp_rms_px']:.3f}"))
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        for role in ("wrist", "top"):
            count = sum(s["enabled"] for s in self.samples if s["role"] == role)
            text = f"{role}：{count} 组有效样本\n"
            if role in self.results:
                f = self.results[role]["fit"]
                text += f"一致性 RMS {f['rms_mm']:.2f} mm\n最大 {f['max_mm']:.2f} mm / {f['max_deg']:.2f}°\n"
            else:
                text += "待采集 / 待求解\n"
            self.report.insert("end", text + "\n")
        self.report.configure(state="disabled")

    def close(self):
        self.stop.set()
        if self.receiver:
            self.receiver.close()
        if self.camera_thread and self.camera_thread.is_alive():
            self.status.set("正在释放 SDK 相机，释放完成后关闭窗口…")
            self.root.after(100, self.close)
            return
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(Path.home() / ".local/share/enpire/handeye"))
    parser.add_argument("--wrist-intrinsics")
    parser.add_argument("--top-intrinsics")
    parser.add_argument("--urdf")
    parser.add_argument("--session")
    parser.add_argument("--station", default=str(DEFAULT_STATION), help="实验使用的 Piper 工作站配置")
    args = parser.parse_args()
    root = tk.Tk()
    App(root, args.output, args.wrist_intrinsics, args.top_intrinsics, args.urdf, args.session, args.station)
    root.mainloop()


if __name__ == "__main__":
    main()
