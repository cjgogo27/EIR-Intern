"""Chinese desktop UI. Camera access occurs only after an explicit Connect confirmation."""

from __future__ import annotations

import argparse
import concurrent.futures
import glob
import queue
import threading
import time
import tkinter as tk
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from tools.calibration_capture import (
    DEFAULT_STATION,
    CaptureConfig,
    frame_metadata,
    sdk_camera_worker,
)

from .core import Board, Session, detect


def publish(mailbox, value):
    try:
        mailbox.get_nowait()
    except queue.Empty:
        pass
    mailbox.put_nowait(value)


def camera_worker(source, width, height, fps, board, stop, mailbox, factory=None):
    """Own capture entirely on this worker; never open it on import or UI startup."""
    cap = None
    try:
        cap = (factory or cv2.VideoCapture)(source, cv2.CAP_V4L2)
        if not cap.isOpened():
            raise RuntimeError("无法打开相机。请检查设备路径、占用和权限。")
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        cap.set(cv2.CAP_PROP_FPS, fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        sequence = 0
        while not stop.is_set():
            ok, image = cap.read()
            stamp = time.monotonic()
            if not ok or image is None:
                raise RuntimeError("相机取帧失败。请断开后检查连接。")
            if stop.is_set():
                break
            sequence += 1
            corners = detect(image, board)
            publish(mailbox, ("frame", (image, corners, stamp, sequence)))
            stop.wait(0.025)
    except Exception as exc:
        publish(mailbox, ("error", str(exc)))
    finally:
        if cap is not None:
            cap.release()


class App:
    def __init__(self, root, output, station=None):
        self.capture_config = CaptureConfig.load(station) if station else None
        self.root, self.output = root, Path(output)
        self.sessions = {}
        self.role = tk.StringVar(value="top")
        self.columns = tk.StringVar(value="9")
        self.rows = tk.StringVar(value="6")
        self.square = tk.StringVar(value="19.5")
        self.source = tk.StringVar()
        self.width, self.height = tk.StringVar(value="640"), tk.StringVar(value="480")
        self.fps = tk.StringVar(value="15")
        self.split = tk.StringVar(value="train")
        self.undistort = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="离线模式 · 导入照片，或由你点击连接相机并确认。")
        self.count_text = tk.StringVar()
        self.result_text = tk.StringVar(
            value="尚未求解。建议 25～30 张求解照片 + 5～10 张独立验证照片。"
        )
        self.session_text = tk.StringVar()
        self.mount_text = tk.StringVar()
        self.camera_thread = None
        self.stop = threading.Event()
        self.mailbox = queue.Queue(maxsize=1)
        self.live = None
        self.last_captured = None
        self.review = False
        self.display_image = None
        self.future = None
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        root.title("Piper 相机内参标定 · 普通棋盘格")
        root.geometry("1280x850")
        root.minsize(1000, 740)
        root.configure(bg="#edf2f7")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background="#edf2f7")
        style.configure("TLabel", background="#edf2f7", font=("sans-serif", 10))
        style.configure("TButton", font=("sans-serif", 10), padding=(9, 7))
        style.configure("Title.TLabel", font=("sans-serif", 18, "bold"), foreground="#123550")
        style.configure("Accent.TButton", background="#176b9b", foreground="white")
        style.configure("Treeview", rowheight=25)
        self.build()
        self.activate_role()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)

    @property
    def session(self):
        return self.sessions[self.role.get()]

    def board(self):
        return Board(int(self.columns.get()), int(self.rows.get()), float(self.square.get()))

    def build(self):
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="相机内参标定", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            outer, text="普通棋盘格  ·  彩色图像  ·  top / wrist 分开保存  ·  无机械臂控制功能"
        ).pack(anchor="w", pady=(4, 12))
        config = ttk.Frame(outer)
        config.pack(fill="x")
        self.role_combo = ttk.Combobox(
            config, textvariable=self.role, values=("top", "wrist"), state="readonly", width=8
        )
        ttk.Label(config, text="相机角色").grid(row=0, column=0, padx=(0, 5))
        self.role_combo.grid(row=0, column=1)
        self.role_combo.bind("<<ComboboxSelected>>", lambda _: self.activate_role())
        self.board_entries = []
        for column, (label, var) in enumerate(
            (("内角点列", self.columns), ("内角点行", self.rows), ("格长 mm", self.square)), 1
        ):
            ttk.Label(config, text=label).grid(row=0, column=column * 2, padx=(14, 5))
            entry = ttk.Entry(config, textvariable=var, width=7)
            entry.grid(row=0, column=column * 2 + 1)
            self.board_entries.append(entry)
        self.new_button = ttk.Button(config, text="新建采集组", command=self.new_session)
        self.new_button.grid(row=0, column=8, padx=14)
        self.load_button = ttk.Button(config, text="恢复采集组", command=self.load_session)
        self.load_button.grid(row=0, column=9)
        ttk.Label(config, textvariable=self.mount_text, foreground="#176b9b").grid(
            row=1, column=0, columnspan=10, sticky="w", pady=(8, 0)
        )
        device = ttk.Frame(outer)
        device.pack(fill="x", pady=10)
        ttk.Label(device, text="设备路径").pack(side="left")
        # Listing existing paths does not open a device. Never select a device automatically.
        candidates = sorted(glob.glob("/dev/v4l/by-id/*-video-index0"))
        self.device_combo = ttk.Combobox(
            device, textvariable=self.source, values=candidates, width=38
        )
        self.device_combo.pack(side="left", padx=6, fill="x", expand=True)
        self.stream_entries = []
        for label, var in (("宽", self.width), ("高", self.height), ("FPS", self.fps)):
            ttk.Label(device, text=label).pack(side="left", padx=(8, 3))
            entry = ttk.Entry(device, textvariable=var, width=5)
            entry.pack(side="left")
            self.stream_entries.append(entry)
        self.connect_button = ttk.Button(device, text="连接相机…", command=self.connect)
        self.connect_button.pack(side="left", padx=(10, 3))
        self.disconnect_button = ttk.Button(device, text="断开", command=self.disconnect)
        self.disconnect_button.pack(side="left")
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.preview = tk.Canvas(left, bg="#102738", highlightthickness=0, width=640, height=370)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<Configure>", lambda _: self.render())
        options = ttk.Frame(left)
        options.pack(fill="x", pady=8)
        ttk.Button(options, text="返回实时预览", command=self.show_live).pack(side="left")
        ttk.Checkbutton(
            options, text="去畸变预览（需先求解）", variable=self.undistort, command=self.render
        ).pack(side="left", padx=10)
        ttk.Label(left, textvariable=self.status, wraplength=620).pack(fill="x", pady=5)
        self.result_label = ttk.Label(
            left, textvariable=self.result_text, wraplength=620, justify="left"
        )
        self.result_label.pack(fill="x", pady=8)
        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        ttk.Label(right, text="采样与验证", font=("sans-serif", 13, "bold")).pack(anchor="w")
        types = ttk.Frame(right)
        types.pack(fill="x", pady=6)
        ttk.Radiobutton(types, text="求解照片", variable=self.split, value="train").pack(
            side="left"
        )
        ttk.Radiobutton(types, text="独立验证照片", variable=self.split, value="validation").pack(
            side="left", padx=10
        )
        actions = ttk.Frame(right)
        actions.pack(fill="x")
        self.capture_button = ttk.Button(
            actions, text="采集当前相机帧", command=self.capture, style="Accent.TButton"
        )
        self.capture_button.pack(side="left", fill="x", expand=True)
        self.import_button = ttk.Button(actions, text="导入照片…", command=self.import_images)
        self.import_button.pack(side="left", padx=(6, 0))
        ttk.Label(right, textvariable=self.count_text).pack(anchor="w", pady=8)
        table = ttk.Frame(right)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            table,
            columns=("index", "split", "enabled", "error"),
            show="headings",
            height=9,
            selectmode="browse",
        )
        for key, label, width in (
            ("index", "序号", 45),
            ("split", "用途", 75),
            ("enabled", "使用", 55),
            ("error", "RMS / px", 90),
        ):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.select_sample)
        self.toggle_button = ttk.Button(
            right, text="排除 / 恢复选中照片（保留原图）", command=self.toggle
        )
        self.toggle_button.pack(fill="x", pady=6)
        ttk.Label(right, text="画面角点覆盖 · 蓝：求解 / 橙：验证").pack(anchor="w")
        self.coverage = tk.Canvas(
            right,
            width=310,
            height=125,
            bg="#ffffff",
            highlightthickness=1,
            highlightbackground="#c4d2dd",
        )
        self.coverage.pack(fill="x", pady=5)
        self.coverage.bind("<Configure>", lambda _: self.draw_coverage())
        self.solve_button = ttk.Button(
            right, text="求解并保存内参", command=self.solve, style="Accent.TButton"
        )
        self.solve_button.pack(fill="x", pady=6)
        self.folder_button = ttk.Button(
            right, text="设置新采集组的保存位置…", command=self.choose_output
        )
        self.folder_button.pack(fill="x")
        ttk.Label(
            outer, textvariable=self.session_text, foreground="#4b6374", wraplength=1180
        ).pack(fill="x", pady=(10, 0))
        ttk.Label(
            outer,
            text="采样提示：棋盘固定在硬板上；覆盖四角、远近与倾斜视角；每次移动后停稳再拍。验证照片单独采集。",
            wraplength=1180,
        ).pack(fill="x", pady=(4, 0))

    def make_session(self):
        board = self.board()
        name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        return Session(self.output / self.role.get() / name, self.role.get(), board)

    def activate_role(self):
        role = self.role.get()
        self.mount_text.set(
            "wrist：眼在手上 · 后续外参为相机 → 末端；本步只标内参，机械臂保持静止。"
            if role == "wrist"
            else "top：眼在手外 · 后续外参为相机 → 基座；本步只标内参，移动棋盘即可。"
        )
        if role not in self.sessions:
            self.sessions[role] = self.make_session()
        b = self.session.board
        self.columns.set(str(b.columns))
        self.rows.set(str(b.rows))
        self.square.set(str(b.square_mm))
        self.source.set(self.capture_config.source(role) if self.capture_config
                        else ("" if self.session.source == "offline" else self.session.source))
        self.live = None
        self.display_image = None
        self.review = False
        self.undistort.set(False)
        self.status.set(f"{role} · SDK 原始彩色采集，使用实验工作站相机。" if self.capture_config
                        else f"{role} · 离线模式。设备路径须由你选择并核实角色。")
        self.refresh()
        self.render()

    def sync_board(self):
        board = self.board()
        if self.session.samples and board != self.session.board:
            raise ValueError("已有样本的棋盘参数不能修改，请新建采集组。")
        self.session.board = board

    def new_session(self):
        if not messagebox.askyesno(
            "新建采集组", "新组将用于同一台相机的一次标定。已有照片与结果会保留在原目录。继续？"
        ):
            return
        try:
            self.sessions[self.role.get()] = self.make_session()
            self.activate_role()
        except Exception as exc:
            self.error(exc)

    def load_session(self):
        path = filedialog.askopenfilename(
            title="选择 session.json", filetypes=[("采集组", "*.json")]
        )
        if not path:
            return

        def done(session):
            self.sessions[session.role] = session
            self.role.set(session.role)
            self.activate_role()
            self.status.set("采集组已恢复。请重新求解以生成与当前样本一致的内参。")

        self.run_job(lambda: Session.load(path), done, "正在读取采集组…")

    def choose_output(self):
        folder = filedialog.askdirectory(title="选择保存根目录（用于后续新建采集组）")
        if folder:
            self.output = Path(folder)
            self.status.set(f"后续新建采集组保存到：{folder}。当前组仍使用原目录。")

    def connect(self):
        try:
            self.sync_board()
            source = self.capture_config.source(self.role.get()) if self.capture_config else self.source.get().strip()
            if not self.capture_config and (not source.startswith("/dev/") or not Path(source).exists()):
                raise ValueError("请选择实际存在的 /dev/ 相机设备路径，推荐 by-id 稳定路径。")
            width, height, fps = ((640, 480, 15) if self.capture_config else
                                  (int(self.width.get()), int(self.height.get()), int(self.fps.get())))
            if not (160 <= width <= 4096 and 120 <= height <= 3072 and 1 <= fps <= 60):
                raise ValueError("分辨率或帧率超出允许范围。")
            if self.session.samples and self.session.source != source:
                raise ValueError("当前组来自其他设备或离线导入。请新建采集组，避免混用相机。")
            if self.session.size and tuple(self.session.size) != (width, height):
                raise ValueError("请求尺寸与当前组不同。请新建采集组。")
            if not messagebox.askyesno(
                "由你审批：连接相机",
                f"现在打开 {self.role.get()} 的彩色流？\n\n{source}\n{width}×{height}，请求 {fps} FPS\n\n请确认设备对应正确，且没有其他程序占用。此操作只读取相机。",
            ):
                return
            self.session.source = source
            self.stop = threading.Event()
            self.mailbox = queue.Queue(maxsize=1)
            self.live, self.last_captured, self.review = None, None, False
            target = sdk_camera_worker if self.capture_config else camera_worker
            args = ((self.capture_config, self.role.get(), self.session.board, self.stop, self.mailbox)
                    if self.capture_config else
                    (source, width, height, fps, self.session.board, self.stop, self.mailbox))
            self.camera_thread = threading.Thread(target=target, args=args, daemon=True)
            self.camera_thread.start()
            self.status.set("已确认连接；正在等待彩色帧…")
            self.refresh_controls()
        except Exception as exc:
            self.error(exc)

    def disconnect(self):
        self.stop.set()
        self.live = None
        self.status.set(
            "正在释放相机…"
            if self.camera_thread and self.camera_thread.is_alive()
            else "已断开相机。"
        )
        self.refresh_controls()

    def show_live(self):
        self.review = False
        if self.live:
            self.paint_live()
        else:
            self.display_image = None
            self.render()

    def paint_live(self):
        image, corners, _, _ = self.live[:4]
        shown = image.copy()
        if corners is not None:
            cv2.drawChessboardCorners(shown, self.session.board.pattern, corners, True)
        self.display_image = shown
        self.render()

    def capture(self):
        try:
            if self.review or not self.live or self.stop.is_set():
                raise ValueError("请连接相机并返回实时预览。")
            image, corners, stamp, sequence = self.live[:4]
            if time.monotonic() - stamp > 2.0:
                raise ValueError("当前帧已过期，请等待新帧。")
            if sequence == self.last_captured:
                raise ValueError("这帧已采集，请移动棋盘并等待新帧。")
            self.session.add(image, corners, self.split.get(), "camera", frame_metadata(self.live))
            self.last_captured = sequence
            self.status.set("原始图像已保存。请改变棋盘位置、距离或倾角后再拍。")
            self.refresh()
        except Exception as exc:
            self.error(exc)

    def import_images(self):
        try:
            self.sync_board()
        except Exception as exc:
            return self.error(exc)
        files = filedialog.askopenfilenames(
            title=f"导入同一台 {self.role.get()} 相机的原始照片",
            filetypes=[("照片", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff")],
        )
        if not files:
            return
        if not messagebox.askyesno(
            "确认照片来源",
            "请确认所选照片全部来自当前角色对应的同一台相机、相同分辨率和焦距，并且没有缩放、裁剪或去畸变。继续导入？",
        ):
            return
        session, split = self.session, self.split.get()

        def job():
            accepted, rejected = 0, []
            for path in files:
                try:
                    image = cv2.imread(path)
                    if image is None:
                        raise ValueError("无法读取图像")
                    session.add(image, detect(image, session.board), split)
                    accepted += 1
                except Exception as exc:
                    rejected.append(f"{Path(path).name}：{exc}")
            return accepted, rejected

        def done(result):
            accepted, rejected = result
            self.refresh()
            self.status.set(f"导入完成：成功 {accepted} 张，跳过 {len(rejected)} 张。")
            if rejected:
                messagebox.showinfo(
                    "导入结果",
                    "\n".join(rejected[:12]) + ("\n其余条目已省略。" if len(rejected) > 12 else ""),
                )

        self.run_job(job, done, "正在检测并导入照片，请稍候…")

    def select_sample(self, _=None):
        selected = self.tree.selection()
        if not selected or self.future:
            return
        sample = self.session.samples[int(selected[0])]
        image = cv2.imread(str(self.session.directory / sample["file"]))
        if image is not None:
            corners = np.array(sample["corners"], np.float32).reshape(-1, 1, 2)
            cv2.drawChessboardCorners(image, self.session.board.pattern, corners, True)
            self.review = True
            self.display_image = image
            self.status.set(
                f"回看：{sample['file']} · 清晰度指标 {sample['sharpness']:.1f}（仅供比较）。采集前请返回实时预览。"
            )
            self.render()
            self.refresh_controls()

    def toggle(self):
        selected = self.tree.selection()
        if selected:
            self.session.toggle(int(selected[0]))
            self.refresh()
            self.status.set("样本使用状态已改变，旧结果已归档，请重新求解。")

    def solve(self):
        session = self.session
        self.run_job(session.calibrate, lambda _: self.refresh(), "正在求解内参和独立验证误差…")

    def run_job(self, work, done, text):
        self.status.set(text)
        self.on_done = done
        self.future = self.executor.submit(work)
        self.refresh_controls()

    def refresh_controls(self):
        active = bool(self.camera_thread and self.camera_thread.is_alive())
        busy = self.future is not None

        def enabled(widget, condition):
            widget.configure(state="normal" if condition else "disabled")

        for widget in self.board_entries:
            enabled(widget, not active and not busy and not self.session.samples)
        for widget in self.stream_entries:
            enabled(widget, not active and not busy and not self.capture_config)
        self.role_combo.configure(state="readonly" if not active and not busy else "disabled")
        enabled(self.device_combo, not active and not busy and not self.capture_config)
        for widget in (
            self.new_button,
            self.load_button,
            self.connect_button,
            self.import_button,
            self.folder_button,
            self.solve_button,
        ):
            enabled(widget, not active and not busy)
        enabled(self.disconnect_button, active)
        enabled(self.toggle_button, not busy and not active)
        can_capture = (
            active
            and not busy
            and not self.stop.is_set()
            and not self.review
            and self.live is not None
            and self.live[1] is not None
            and time.monotonic() - self.live[2] <= 2.0
        )
        enabled(self.capture_button, can_capture)

    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        result = self.session.result
        errors = {s["file"]: s["rms_px"] for s in result["per_image_errors"]} if result else {}
        for i, sample in enumerate(self.session.samples):
            error = errors.get(sample["file"])
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    i + 1,
                    "求解" if sample["split"] == "train" else "验证",
                    "是" if sample["enabled"] else "排除",
                    f"{error:.3f}" if error is not None else "—",
                ),
            )
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected)
        train = sum(s["enabled"] and s["split"] == "train" for s in self.session.samples)
        val = sum(s["enabled"] and s["split"] == "validation" for s in self.session.samples)
        self.count_text.set(f"有效求解：{train} / 建议 30 张    独立验证：{val} / 建议 5～10 张")
        self.session_text.set(f"当前采集组：{self.session.directory}")
        if result:
            K = result["K"]
            validation = result["validation_rms_px"]
            report = (
                f"已保存 intrinsics.json · 求解 RMS {result['rms_px']:.3f} px\n"
                + (
                    f"独立验证 RMS {validation:.3f} px\n"
                    if validation is not None
                    else "尚无独立验证结果\n"
                )
                + f"fx={K[0][0]:.2f}   fy={K[1][1]:.2f}   cx={K[0][2]:.2f}   cy={K[1][2]:.2f}\n"
                + "\n".join(result["warnings"])
                + "\n像素误差不能证明抓取精度；本结果仅为彩色相机内参。"
            )
            self.result_text.set(report)
        else:
            self.result_text.set(
                "尚未求解或样本已变更。建议 25～30 张求解照片 + 5～10 张独立验证照片。"
            )
        self.draw_coverage()
        self.refresh_controls()
        self.render()

    def draw_coverage(self):
        canvas = self.coverage
        canvas.delete("all")
        w, h = max(canvas.winfo_width(), 10), max(canvas.winfo_height(), 10)
        for i in (1, 2):
            canvas.create_line(w * i / 3, 0, w * i / 3, h, fill="#dce5ed")
            canvas.create_line(0, h * i / 3, w, h * i / 3, fill="#dce5ed")
        if self.session.size:
            for sample in self.session.samples:
                if not sample["enabled"]:
                    continue
                points = np.array(sample["corners"], np.float32)
                hull = cv2.convexHull(points).reshape(-1, 2) / self.session.size * [w, h]
                color = "#3888ae" if sample["split"] == "train" else "#d48928"
                canvas.create_polygon(*hull.ravel().tolist(), outline=color, fill="", width=1)

    def render(self):
        self.preview.delete("all")
        w, h = max(self.preview.winfo_width(), 10), max(self.preview.winfo_height(), 10)
        if self.display_image is None:
            self.preview.create_text(
                w / 2,
                h / 2,
                text="离线标定工作台\n\n导入照片，或点击连接相机\n连接前会由你确认",
                fill="#d6e7f1",
                font=("sans-serif", 15),
                justify="center",
            )
            return
        image = self.display_image
        result = self.session.result
        if self.undistort.get() and result:
            matrix = np.array(result["K"])
            image = cv2.undistort(image, matrix, np.array(result["D"]), None, matrix)
        pil = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        pil.thumbnail((w, h), Image.Resampling.LANCZOS)
        self.tk_image = ImageTk.PhotoImage(pil)
        self.preview.create_image(w / 2, h / 2, image=self.tk_image)
        label = "回看照片" if self.review else "实时预览"
        if self.undistort.get():
            label += " · 去畸变（保留原 K）" if result else " · 尚未求解，当前显示原图"
        self.preview.create_rectangle(0, 0, w, 26, fill="#102738", outline="")
        self.preview.create_text(10, 13, anchor="w", text=label, fill="white")

    def poll(self):
        try:
            kind, value = self.mailbox.get_nowait()
            if not self.stop.is_set():
                if kind == "error":
                    self.live = None
                    self.stop.set()
                    self.status.set(value)
                else:
                    self.live = value
                    image, corners, _, _ = value[:4]
                    if not self.review:
                        n = len(corners) if corners is not None else 0
                        self.status.set(
                            f"{self.role.get()} · 实际 {image.shape[1]}×{image.shape[0]} · 内角点 {n}/{self.session.board.columns * self.session.board.rows}"
                            + (" · 可采集" if corners is not None else " · 请调整棋盘位置")
                        )
                        self.paint_live()
        except queue.Empty:
            pass
        if self.future and self.future.done():
            future, self.future = self.future, None
            try:
                self.on_done(future.result())
                if self.session.result:
                    self.status.set(
                        "求解完成。可点击照片查看角点和去畸变效果；检查逐张及独立验证误差。"
                    )
            except Exception as exc:
                self.error(exc)
                self.refresh()
        if self.live and time.monotonic() - self.live[2] > 2.0 and not self.review:
            self.status.set("画面已过期，暂停采集。请等待新帧或断开检查相机。")
        self.refresh_controls()
        self.root.after(100, self.poll)

    def error(self, exc):
        messagebox.showerror("标定提示", str(exc))

    def close(self):
        if self.future and not self.future.done():
            messagebox.showinfo("正在处理", "正在保存或计算离线数据，请等待处理结束后关闭。")
            return
        self.stop.set()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.camera_thread and self.camera_thread.is_alive():
            self.status.set("正在释放 SDK 相机，释放完成后关闭窗口…")
            self.root.after(100, self.close)
            return
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(
        description="独立彩色相机内参标定界面；默认离线，连接相机需点击确认。"
    )
    parser.add_argument(
        "--output", type=Path, default=Path.home() / ".local/share/enpire/intrinsics"
    )
    parser.add_argument("--station", default=str(DEFAULT_STATION), help="实验使用的 Piper 工作站配置")
    parser.add_argument("--v4l2", action="store_true", help="显式使用旧 V4L2 入口，不用于 SDK 实验采集组")
    args = parser.parse_args()
    root = tk.Tk()
    App(root, args.output, None if args.v4l2 else args.station)
    root.mainloop()


if __name__ == "__main__":
    main()
