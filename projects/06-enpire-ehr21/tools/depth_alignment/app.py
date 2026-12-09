"""Tk desktop tool; hardware access is explicit and confirmed by the operator."""

import argparse
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from . import core, orbbec


class App:
    def __init__(self, root, sdk="", output=None):
        self.root = root
        root.title("RGB-D 深度对齐工作台 · top / wrist")
        root.geometry("1380x950")
        root.minsize(1100, 800)
        self.sdk = tk.StringVar(value=sdk)
        self.output = tk.StringVar(
            value=str(output or Path.home() / ".local/share/enpire/depth_alignment")
        )
        self.role = tk.StringVar(value="top")
        self.device = tk.StringVar()
        self.status = tk.StringVar(
            value="离线待机 · 先用模拟演示熟悉界面，扫描和连接均需亲自确认。"
        )
        self.stats = tk.StringVar(value="尚无图像")
        self.sample = tk.StringVar(value="点击任意图像查看对应像素的深度 Z。")
        self.reference_text = tk.StringVar(value="未载入实测 RGB 内参（可选参考）")
        self.model_text = tk.StringVar(value="对齐模型：SDK 工厂模型；实测 RGB 内参仅作参考。")
        self.near, self.far = tk.StringVar(value="0.2"), tk.StringVar(value="2.0")
        self.alpha, self.edge = tk.DoubleVar(value=0.45), tk.StringVar(value="30")
        self.verdict = tk.StringVar(value="未评估")
        self.note = tk.StringVar()
        self.devices = []
        self.reference = self.current = self.latest = self.measurement = None
        self.worker = None
        self.last_error = None
        self.stop_event = threading.Event()
        self.events = queue.Queue()
        self.frames = queue.Queue(maxsize=1)
        self.live = False
        self.frozen = True
        self.last_received = 0.0
        self.closing = False
        self.photos, self.boxes = {}, {}
        self.offline_controls = []
        self._build()
        self.timer = root.after(80, self._poll)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _button(self, parent, text, command, offline=True):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(fill="x", pady=3)
        if offline:
            self.offline_controls.append(button)
        return button

    def _build(self):
        ttk.Label(self.root, text="深度对齐工作台", font=("TkDefaultFont", 18, "bold")).pack(
            anchor="w", padx=18, pady=(12, 3)
        )
        ttk.Label(
            self.root, text="01 选择相机  →  02 检查 RGB / 深度轮廓  →  03 冻结并保存记录"
        ).pack(anchor="w", padx=18, pady=(0, 8))
        main = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        main.pack(fill="both", expand=True)
        sidebar = ttk.Frame(main, width=280)
        sidebar.pack(side="left", fill="y", padx=(0, 12))
        side = ttk.Notebook(sidebar)
        side.pack(fill="both", expand=True)
        setup = ttk.Frame(side, padding=10)
        guide = ttk.Frame(side, padding=10)
        side.add(setup, text="操作")
        side.add(guide, text="步骤说明")
        ttk.Label(setup, text="相机角色").pack(anchor="w")
        roles = ttk.Combobox(
            setup, textvariable=self.role, values=("top", "wrist"), state="readonly", width=28
        )
        roles.pack(fill="x", pady=3)
        roles.bind("<<ComboboxSelected>>", lambda _: self._change_role())
        self.role_combo = roles
        ttk.Label(setup, text="top：眼在手外  /  wrist：眼在手上").pack(anchor="w", pady=(0, 5))
        self._button(setup, "载入该相机 RGB 内参…", self.load_reference)
        ttk.Label(setup, textvariable=self.reference_text, wraplength=260).pack(fill="x", pady=4)
        ttk.Separator(setup).pack(fill="x", pady=8)
        ttk.Label(setup, text="Orbbec SDK v1 目录").pack(anchor="w")
        sdk_entry = ttk.Entry(setup, textvariable=self.sdk, width=30)
        sdk_entry.pack(fill="x", pady=3)
        self.offline_controls.append(sdk_entry)
        self._button(setup, "选择 SDK 目录…", self.choose_sdk)
        self._button(setup, "扫描相机（需确认）…", self.scan)
        self.device_combo = ttk.Combobox(
            setup, textvariable=self.device, state="readonly", width=28
        )
        self.device_combo.pack(fill="x", pady=4)
        self._button(setup, "连接并启用 D2C（需确认）…", self.connect)
        self.stop_button = self._button(setup, "断开相机", self.disconnect, offline=False)
        ttk.Label(
            setup,
            text="彩色 640×480；优先 15 FPS\n深度配置由 SDK 查询支持的 D2C 组合",
            wraplength=260,
        ).pack(anchor="w", pady=5)
        ttk.Separator(setup).pack(fill="x", pady=8)
        self._button(setup, "模拟演示：轮廓重合", lambda: self.demo(0))
        self._button(setup, "模拟演示：故意错位 18 px", lambda: self.demo(18))
        self._button(setup, "打开已保存记录…", self.replay)
        ttk.Separator(setup).pack(fill="x", pady=8)
        ttk.Label(setup, text="保存根目录").pack(anchor="w")
        ttk.Entry(setup, textvariable=self.output).pack(fill="x", pady=3)
        self._button(setup, "选择保存目录…", self.choose_output, offline=False)
        self._button(setup, "保存当前冻结帧与评估", self.save, offline=False)
        guide_text = (
            "本页只完成 RGB-D 对齐检查。\n\n"
            "1. 关闭占用该相机的 RGB 标定窗口。选择 top 或 wrist，载入对应内参。\n\n"
            "2. 选择官方 Orbbec SDK v1。亲自确认扫描，再选设备并确认连接。按实际画面核对角色。\n\n"
            "3. 保持机械臂静止，用手移动物体或硬质棋盘。观察外轮廓、近远台阶是否重合。"
            "平面上的黑白格通常没有深度台阶，应看棋盘外边缘。\n\n"
            "4. 覆盖中心、四角及几个工作距离。冻结后点击图像，填写观察结果并保存。两台相机分开操作。\n\n"
            "黑色是无效深度。Z 是 SDK 深度值，不是到物体的欧氏距离，也不是机械臂基座坐标。\n\n"
            "SDK 帧配对和主机到达时间差不证明硬件同步。使用静止画面检查。\n\n"
            "棋盘：9×6 内角点，19.5 mm 格长。此步使用工厂 RGB-D 模型，"
            "不重新求解棋盘内参。\n\n"
            "后续 TCP、腕部手眼、top 到基座外参分开实现；最终验证不在本次范围内。"
        )
        ttk.Label(guide, text=guide_text, wraplength=265, justify="left").pack(anchor="nw")
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)
        self.mode_label = ttk.Label(
            right, text="离线待机 · 未连接硬件", font=("TkDefaultFont", 12, "bold")
        )
        self.mode_label.pack(anchor="w", pady=(0, 6))
        grid = ttk.Frame(right)
        grid.pack(fill="both", expand=True)
        for n in (0, 1):
            grid.columnconfigure(n, weight=1, uniform="view")
            grid.rowconfigure(n, weight=1, uniform="view")
        self.canvases = []
        for n, title in enumerate(
            ("彩色原图", "D2C 深度 · 黑色为无效", "彩色 + 深度叠加", "深度台阶边缘 · 绿色")
        ):
            box = ttk.LabelFrame(grid, text=title, padding=3)
            box.grid(row=n // 2, column=n % 2, sticky="nsew", padx=3, pady=3)
            canvas = tk.Canvas(
                box, background="#17212b", highlightthickness=0, width=320, height=240
            )
            canvas.pack(fill="both", expand=True)
            canvas.bind("<Button-1>", lambda event, index=n: self.click(event, index))
            canvas.bind("<Configure>", lambda _: self.redraw())
            self.canvases.append(canvas)
        controls = ttk.Frame(right)
        controls.pack(fill="x", pady=6)
        for label, variable, width in (
            ("近端 m", self.near, 5),
            ("远端 m", self.far, 5),
            ("台阶 mm", self.edge, 5),
        ):
            ttk.Label(controls, text=label).pack(side="left", padx=(4, 2))
            ttk.Entry(controls, textvariable=variable, width=width).pack(side="left")
        ttk.Label(controls, text="叠加强度").pack(side="left", padx=(8, 0))
        ttk.Scale(
            controls,
            from_=0,
            to=1,
            variable=self.alpha,
            command=lambda _: self.redraw(),
            length=100,
        ).pack(side="left")
        ttk.Button(controls, text="应用显示", command=self.apply_display).pack(side="left", padx=6)
        self.freeze_button = ttk.Button(controls, text="冻结 / 恢复预览", command=self.freeze)
        self.freeze_button.pack(side="right")
        ttk.Label(right, textvariable=self.stats, wraplength=850).pack(anchor="w")
        ttk.Label(right, textvariable=self.model_text, wraplength=850).pack(anchor="w", pady=2)
        ttk.Label(
            right, textvariable=self.sample, wraplength=850, font=("TkDefaultFont", 11, "bold")
        ).pack(anchor="w", pady=4)
        review = ttk.Frame(right)
        review.pack(fill="x", pady=4)
        ttk.Label(review, text="人工观察").pack(side="left")
        ttk.Combobox(
            review,
            textvariable=self.verdict,
            values=("未评估", "观察到重合", "观察到偏移", "无法判断"),
            state="readonly",
            width=14,
        ).pack(side="left", padx=5)
        ttk.Label(review, text="备注").pack(side="left")
        ttk.Entry(review, textvariable=self.note).pack(side="left", fill="x", expand=True)
        ttk.Label(
            self.root, textvariable=self.status, wraplength=1300, padding=(16, 5, 16, 10)
        ).pack(fill="x")

    def busy(self):
        return self.worker is not None

    def _change_role(self):
        self.reference = self.current = self.latest = None
        self.reference_text.set("未载入实测 RGB 内参（可选参考）")
        self._reset_review()
        self.redraw()

    def _reset_review(self):
        self.measurement = None
        self.verdict.set("未评估")
        self.note.set("")
        self.sample.set("冻结画面后点击像素；中心值与邻域中位数分别显示。")

    def choose_sdk(self):
        if not self.busy():
            path = filedialog.askdirectory(title="选择 Orbbec SDK v1 根目录")
            if path:
                self.sdk.set(path)
                self.devices = []
                self.device.set("")
                self.device_combo["values"] = ()

    def choose_output(self):
        path = filedialog.askdirectory(title="选择记录保存根目录")
        if path:
            self.output.set(path)

    def load_reference(self):
        if self.busy():
            return
        path = filedialog.askopenfilename(
            title="选择对应相机 intrinsics.json", filetypes=[("JSON", "*.json")]
        )
        if path:
            try:
                self.reference = core.load_reference(path, self.role.get())
                self.reference_text.set(
                    f"{self.role.get()} · 640×480 · 已载入\n{Path(path).parent.name}"
                )
            except Exception as error:
                messagebox.showerror("内参读取失败", str(error))

    def _start(self, action):
        self.last_error = None
        self.stop_event.clear()

        def worker():
            try:
                action()
            except Exception as error:
                self.events.put(("error", str(error)))

        self.worker = threading.Thread(target=worker, daemon=True, name="rgbd-camera-worker")
        self.worker.start()

    def scan(self):
        if self.busy():
            return
        try:
            location = str(orbbec.library_path(self.sdk.get()))
        except Exception as error:
            messagebox.showerror("SDK 路径", str(error))
            return
        if not messagebox.askyesno(
            "亲自审批：扫描相机",
            "这将加载 Orbbec SDK 并查询连接的真实相机。\n不启动视频流。\n\n是否批准本次扫描？",
        ):
            return
        self.status.set("正在扫描，请等待 SDK 释放设备列表…")
        self._start(lambda: self.events.put(("devices", orbbec.scan(location))))

    def connect(self):
        if self.busy():
            return
        index = self.device_combo.current()
        if not 0 <= index < len(self.devices):
            messagebox.showinfo("选择设备", "请先扫描并选择一台相机。")
            return
        selected = dict(self.devices[index])
        location, role = self.sdk.get(), self.role.get()
        question = (
            f"角色：{role}\n设备：{selected['name']}\nUID：{selected['uid']}\n"
            f"序列号：{selected['serial']}\n\n"
            "将启动 RGB 和深度流，并启用 SDK 软件 D2C。\n"
            "彩色 640×480，优先 15 FPS；深度选择 SDK 支持的同帧率组合。\n"
            "请确认设备属于该角色；载入的内参应来自同一台相机。\n\n是否批准本次连接？"
        )
        if not messagebox.askyesno("亲自审批：连接真实相机", question):
            return
        self.current = self.latest = None
        self.live, self.frozen = True, False
        self.last_received = time.monotonic()
        self._reset_review()
        self.status.set("正在打开相机和查询 D2C 配置…")
        self.redraw()
        self.mode_label.configure(text=f"{role} · 正在连接 · 尚未收到相机帧")

        def publish(frame):
            frame.metadata["role"] = role
            try:
                self.frames.get_nowait()
            except queue.Empty:
                pass
            self.frames.put_nowait((frame, time.monotonic()))

        self._start(lambda: orbbec.capture(location, selected, self.stop_event, publish))

    def disconnect(self):
        self.stop_event.set()
        self.frozen = True
        self.status.set("正在断开，等待 SDK 释放资源；完成前不能重新连接。")

    def demo(self, offset):
        if self.busy():
            return
        self.current = core.demo_frame(offset)
        self.current.metadata["role"] = self.role.get()
        self.live, self.frozen = False, True
        self._reset_review()
        self.status.set("模拟图像，仅用于学习界面；保存时会明确标记 simulation。")
        self.redraw()

    def replay(self):
        if self.busy():
            return
        path = filedialog.askdirectory(title="选择含 metadata.json 的记录目录")
        if not path:
            return
        try:
            frame, metadata = core.load_snapshot(path)
            self.role.set(metadata["role"])
            self.current, self.live, self.frozen = frame, False, True
            self.reference = metadata.get("measured_rgb_intrinsics_reference")
            self.reference_text.set(
                "已恢复记录中的参考内参" if self.reference else "记录未附带实测内参"
            )
            self._reset_review()
            for key, variable in (
                ("near", self.near),
                ("far", self.far),
                ("alpha", self.alpha),
                ("edge_mm", self.edge),
            ):
                if key in metadata.get("display", {}):
                    variable.set(metadata["display"][key])
            self.status.set(
                f"离线回放：{path}；原人工观察：{metadata.get('review', {}).get('verdict', '未评估')}"
            )
            self.redraw()
        except Exception as error:
            messagebox.showerror("记录读取失败", str(error))

    def display_options(self):
        return {
            "near": float(self.near.get()),
            "far": float(self.far.get()),
            "alpha": self.alpha.get(),
            "edge_mm": float(self.edge.get()),
        }

    def apply_display(self):
        try:
            core.render(self.current or core.demo_frame(), **self.display_options())
            self.redraw()
        except Exception as error:
            messagebox.showerror("显示参数", str(error))

    def freeze(self):
        if self.live:
            self.frozen = not self.frozen
            if not self.frozen and self.latest is not None:
                self.current = self.latest
            self._reset_review()
            self.redraw()

    def click(self, event, index):
        if self.current is None or index not in self.boxes:
            return
        if self.live and not self.frozen:
            self.status.set("请先冻结画面，再点击测量，确保读数与当前图像一致。")
            return
        point = core.image_pixel(event.x, event.y, self.boxes[index], self.current.depth.shape)
        if point is None:
            return
        self.measurement = core.measure(self.current, *point)

        def fmt(value):
            return "无效" if value is None else f"{value * 1000:.1f} mm"

        m = self.measurement
        self.sample.set(
            f"像素 {point}  |  中心 Z：{fmt(m['center_z_m'])}  |  5×5 邻域中位数：{fmt(m['neighbor_median_z_m'])}  |  有效 {m['neighbor_valid_count']}/{m['neighbor_total_count']}"
        )
        self.redraw()

    def save(self):
        if self.current is None:
            messagebox.showinfo("尚无图像", "请先打开记录、模拟演示或经审批连接相机。")
            return
        if self.live and not self.frozen:
            messagebox.showinfo("先冻结画面", "请冻结后填写观察结果，再保存。")
            return
        try:
            path = core.save_snapshot(
                self.output.get(),
                self.role.get(),
                self.current,
                self.reference,
                {
                    "verdict": self.verdict.get(),
                    "note": self.note.get(),
                    "measurement": self.measurement,
                    "saved_from_frozen_display": True,
                },
                self.display_options(),
            )
            self.status.set(f"已保存：{path}")
            messagebox.showinfo("保存成功", str(path))
        except Exception as error:
            messagebox.showerror("保存失败", str(error))

    def redraw(self):
        if self.current is None:
            for canvas in self.canvases:
                canvas.delete("all")
            self.boxes.clear()
            self.photos.clear()
            self.stats.set("尚无图像")
            self.model_text.set("尚未收到相机帧；未执行深度对齐。")
            return
        try:
            views = core.render(self.current, **self.display_options())
        except (ValueError, tk.TclError):
            for canvas in self.canvases:
                canvas.delete("all")
            self.boxes.clear()
            self.status.set("显示参数无效，请修正近端、远端或边缘阈值后应用。")
            return
        for index, (canvas, bgr) in enumerate(zip(self.canvases, views)):
            if self.measurement:
                point = tuple(self.measurement["pixel_xy"])
                cv2.drawMarker(bgr, point, (255, 0, 255), cv2.MARKER_CROSS, 16, 1)
            w, h = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
            scale = min(w / bgr.shape[1], h / bgr.shape[0])
            dw, dh = max(1, int(bgr.shape[1] * scale)), max(1, int(bgr.shape[0] * scale))
            x, y = (w - dw) // 2, (h - dh) // 2
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            photo = ImageTk.PhotoImage(
                Image.fromarray(rgb).resize((dw, dh), Image.Resampling.NEAREST)
            )
            self.photos[index] = photo
            self.boxes[index] = x, y, dw, dh
            canvas.delete("all")
            canvas.create_image(x, y, anchor="nw", image=photo)
        valid = np.count_nonzero(self.current.depth) / self.current.depth.size * 100
        meta = self.current.metadata
        gap = meta.get("host_arrival_gap_ms")
        gap_text = "不可用" if gap is None else f"{gap:.1f} ms"
        warning = " · 时间差较大，请使用静止场景" if gap is not None and gap > 50 else ""
        self.stats.set(
            f"640×480 | 有效深度 {valid:.1f}% | 单位 {self.current.scale_mm:g} mm/计数 | 主机到达差 {gap_text}{warning}；非硬件同步证明"
        )
        if meta.get("frame_sync_enabled") is False:
            self.stats.set(self.stats.get() + " · 此设备未启用帧同步，请使用静止场景")
        params = meta.get("sdk_post_d2c_camera_parameters", {}).get("rgbIntrinsic", {})
        if params:
            ci, di = meta["color_input_profile"], meta["depth_input_profile"]
            self.model_text.set(
                f"SDK {meta['sdk_version']} 工厂 D2C | RGB {ci['fps']} FPS / 深度输入 {di['width']}×{di['height']} | 对齐后 RGB fx={params['fx']:.2f}, fy={params['fy']:.2f}；实测内参未应用"
            )
        else:
            self.model_text.set(
                "模拟数据 · 不含真实相机模型"
                if meta.get("source") == "simulation"
                else "记录中的 SDK D2C 模型；实测内参仅作参考"
            )

    def _poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "devices":
                self.devices = value
                self.device_combo["values"] = tuple(
                    f"{d['name']} | {d['serial'] or d['uid']}" for d in value
                )
                self.device.set("")
                self.status.set(
                    f"扫描到 {len(value)} 台设备。请选择并亲自核对 top/wrist 对应关系。"
                )
            elif kind == "error":
                self.last_error = value
                self.live, self.frozen = False, True
                self.status.set(f"操作失败：{value}；未修改系统权限。")
                self.mode_label.configure(text=f"{self.role.get()} · 操作失败 · 未运行视频流")
                self.redraw()
                if not self.closing:
                    messagebox.showerror(
                        "SDK 操作失败",
                        value
                        + (
                            "\n\nUSB 权限不足，请检查已安装的权限规则并重新插拔相机。"
                            if "USB_STATUS_ACCESS" in value or "LIBUSB_ERROR_ACCESS" in value
                            else ""
                        ),
                    )
        try:
            frame, stamp = self.frames.get_nowait()
            if self.latest is None and self.last_error is None:
                self.status.set("SDK D2C 视频流已开启；请核对角色，停稳场景后冻结并记录观察结果。")
            self.latest, self.last_received = frame, stamp
            if not self.frozen:
                self.current = frame
                self.redraw()
        except queue.Empty:
            pass
        if self.worker is not None and not self.worker.is_alive():
            self.worker = None
            if self.live:
                self.live, self.frozen = False, True
                self.status.set("相机线程已结束，资源释放已尝试；当前画面为历史冻结帧。")
        busy = self.busy()
        for widget in self.offline_controls:
            widget.configure(state="disabled" if busy else "normal")
        self.role_combo.configure(state="disabled" if busy else "readonly")
        self.device_combo.configure(state="disabled" if busy else "readonly")
        self.stop_button.configure(state="normal" if busy else "disabled")
        if self.live and self.latest is None:
            self.mode_label.configure(text=f"{self.role.get()} · 正在连接 · 尚未收到相机帧")
        elif self.live:
            age = time.monotonic() - self.last_received
            label = "已冻结" if self.frozen else "实时预览"
            self.mode_label.configure(
                text=f"{self.role.get()} · {label} · 最近接收距今 {age:.1f}s"
                + (" · 无新帧" if age > 2 else "")
            )
        else:
            mode = (
                "模拟演示"
                if self.current is not None and self.current.metadata.get("source") == "simulation"
                else "离线 / 历史画面"
            )
            self.mode_label.configure(text=f"{self.role.get()} · {mode} · 未运行视频流")
        if self.closing and not busy:
            self.root.destroy()
            return
        self.timer = self.root.after(100, self._poll)

    def close(self):
        self.closing = True
        self.disconnect()
        if not self.busy():
            self.root.after_cancel(self.timer)
            self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="独立 RGB-D 深度对齐界面；默认离线启动")
    parser.add_argument(
        "--sdk",
        default=os.environ.get("ORBBEC_SDK_ROOT", ""),
        help="官方 Orbbec SDK v1 目录或库文件",
    )
    parser.add_argument("--output", type=Path, help="保存根目录")
    args = parser.parse_args()
    root = tk.Tk()
    App(root, args.sdk, args.output)
    root.mainloop()


if __name__ == "__main__":
    main()
