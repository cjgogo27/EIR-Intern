"""Desktop TCP workbench. No camera, CAN or robot SDK imports."""

import argparse
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

from . import core


class App:
    def __init__(self, root, output=None):
        self.root = root
        root.title("TCP 位置标定 · 夹持区域中心 B")
        root.geometry("1200x850")
        root.minsize(1050, 760)
        self.result = self.result_definition = self.result_inputs = None
        self.samples = []
        self.sample_definition = None
        self.source = "real"
        self.reference = tk.StringVar(value="")
        self.setback = tk.StringVar(value="77")
        self.opening = tk.StringVar(value="")
        self.note = tk.StringVar()
        self.output = tk.StringVar(value=str(output or Path.home() / ".local/share/enpire/tcp"))
        self.status = tk.StringVar(value="先确认参考坐标系与夹爪开口，再选择测量法或固定点法。")
        self.result_text = tk.StringVar(value="尚未求解 TCP。77 mm 是从指尖退入的距离。")
        self.sample_text = tk.StringVar(value="0 组位姿")
        self.tip = [tk.StringVar() for _ in range(3)]
        self.direction = [tk.StringVar() for _ in range(3)]
        self.pose = [tk.StringVar() for _ in range(6)]
        self.contact_confirmed = tk.BooleanVar(value=False)
        self._build()
        for variable in [
            self.reference,
            self.setback,
            self.opening,
            self.note,
            *self.tip,
            *self.direction,
            self.contact_confirmed,
        ]:
            variable.trace_add("write", self.invalidate)

    def _build(self):
        ttk.Label(self.root, text="TCP 位置标定", font=("TkDefaultFont", 18, "bold")).pack(
            anchor="w", padx=18, pady=(12, 3)
        )
        ttk.Label(
            self.root,
            text="定义 B：两指之间，从指尖向根部退入 77 mm。世界坐标系采用机械臂运动学基座系。",
            wraplength=1120,
        ).pack(anchor="w", padx=18)
        common = ttk.LabelFrame(self.root, text="共同设置 · 按实际夹爪与末端参考系填写", padding=10)
        common.pack(fill="x", padx=14, pady=10)
        for col, (title, var, width) in enumerate(
            (
                ("参考坐标系名称", self.reference, 20),
                ("从指尖退入 mm", self.setback, 9),
                ("夹爪开口 mm", self.opening, 9),
                ("工装／测量备注", self.note, 32),
            )
        ):
            ttk.Label(common, text=title).grid(row=0, column=col, sticky="w", padx=5)
            ttk.Entry(common, textvariable=var, width=width).grid(
                row=1, column=col, sticky="ew", padx=5
            )
            common.columnconfigure(col, weight=1)
        ttk.Label(
            common,
            text="参考系必须明确原点和轴向，例如经核对的 link6；不能仅凭控制器显示“末端”就认定等同。",
            wraplength=1100,
        ).grid(row=2, column=0, columnspan=4, sticky="w", padx=5, pady=(6, 0))
        main = ttk.Frame(self.root, padding=(14, 0))
        main.pack(fill="both", expand=True)
        self.tabs = ttk.Notebook(main)
        self.tabs.pack(side="left", fill="both", expand=True)
        direct = ttk.Frame(self.tabs, padding=12)
        pivot = ttk.Frame(self.tabs, padding=12)
        guide = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(direct, text="① 实测几何")
        self.tabs.add(pivot, text="② 固定点法")
        self.tabs.add(guide, text="操作说明")
        self._direct(direct)
        self._pivot(pivot)
        ttk.Label(
            guide,
            text=(
                "先选择一种方法即可。此工具求 TCP 位置，TCP 坐标轴暂定义为与末端参考坐标轴平行。\n\n"
                "实测几何：已知参考系原点、指尖中心的位置，以及指尖向根部的方向时使用。"
                "填写的 XYZ 都在同一个末端参考系里，不是基座系里的当前位置。\n\n"
                "固定点法：需要定位工装让 B 点与固定空间点重合。工装若只标出另一个探针点，"
                "求出的就是探针点，不能称为 B 点。\n\n"
                "由你操作机械臂，改变至少两个方向的姿态，每次重新使 B 点与同一固定点重合。"
                "停稳后记录基座到末端参考系的位姿。至少 6 组，建议 12～20 组。"
                "只平移或只绕一个轴转动无法可靠求解。\n\n"
                "夹爪开口、指套和工装安装保持一致。更改共同设置后，旧样本不能直接复用。\n\n"
                "此工具支持手动录入或导入位姿文件，没有机械臂运动按钮。"
                "导出的 tcp.json 不会自动写入控制器。"
                "拟合残差只用于检查输入，不是最后的机器人精度验证。"
            ),
            wraplength=640,
            justify="left",
        ).pack(anchor="nw")
        side = ttk.Frame(main, width=330, padding=(12, 0, 0, 0))
        side.pack(side="right", fill="y")
        self.diagram = tk.Canvas(
            side, width=315, height=315, background="#f4f6f8", highlightthickness=0
        )
        self.diagram.pack(fill="x")
        self.draw_diagram()
        ttk.Label(side, text="示意图，不代表真实长度或参考系轴向。", wraplength=300).pack(
            anchor="w", pady=4
        )
        ttk.Label(
            side,
            textvariable=self.result_text,
            wraplength=310,
            justify="left",
            font=("TkDefaultFont", 11),
        ).pack(fill="x", pady=10)
        footer = ttk.LabelFrame(self.root, text="导出结果", padding=8)
        footer.pack(fill="x", padx=14, pady=8)
        ttk.Entry(footer, textvariable=self.output).pack(
            side="left", fill="x", expand=True, padx=(0, 8)
        )
        ttk.Button(footer, text="选择目录…", command=self.choose_output).pack(side="left", padx=4)
        ttk.Button(footer, text="保存 TCP 结果", command=self.save).pack(side="left", padx=4)
        ttk.Label(
            self.root, textvariable=self.status, wraplength=1140, padding=(16, 0, 16, 12)
        ).pack(fill="x")

    def _direct(self, parent):
        ttk.Label(
            parent,
            text="需要测量指尖中心相对末端参考系的位置。退入距离默认 77 mm。",
            wraplength=660,
        ).pack(anchor="w", pady=(0, 12))
        form = ttk.Frame(parent)
        form.pack(fill="x")
        for row, (label, values) in enumerate(
            (("指尖中心坐标 mm", self.tip), ("指尖 → 根部方向", self.direction))
        ):
            ttk.Label(form, text=label).grid(
                row=row * 2, column=0, columnspan=3, sticky="w", pady=(8, 3)
            )
            for col, (axis, variable) in enumerate(zip("XYZ", values)):
                box = ttk.Frame(form)
                box.grid(row=row * 2 + 1, column=col, sticky="w", padx=(0, 15))
                ttk.Label(box, text=axis).pack(side="left")
                ttk.Entry(box, textvariable=variable, width=12).pack(side="left", padx=4)
        ttk.Label(
            parent,
            text=(
                "方向填同一参考系中的向量，程序会单位化。只有确认根部方向是参考系 −Z 时，"
                "才能填 (0, 0, −1)；程序不替你假定轴向。\n\n"
                "计算：TCP = 指尖中心 + 退入距离 × 指尖向根部的单位方向。\n"
                "若只有 77 mm、还没有指尖中心相对参考系的位置，先补测尺寸，或使用固定点法。"
            ),
            wraplength=650,
            justify="left",
        ).pack(anchor="w", pady=16)
        ttk.Button(parent, text="计算几何 TCP", command=self.solve_geometry).pack(anchor="w")

    def _pivot(self, parent):
        ttk.Label(
            parent,
            text="工装需让 B 点与同一空间点重合；改变姿态后重新对准，再记录位姿。",
            wraplength=660,
        ).pack(anchor="w", pady=(0, 8))
        grid = ttk.Frame(parent)
        grid.pack(fill="x")
        for index, (title, variable) in enumerate(
            zip(("X mm", "Y mm", "Z mm", "Roll °", "Pitch °", "Yaw °"), self.pose)
        ):
            ttk.Label(grid, text=title).grid(row=0, column=index, sticky="w", padx=2)
            ttk.Entry(grid, textvariable=variable, width=9).grid(row=1, column=index, padx=2)
        ttk.Label(
            parent,
            text="位姿：T_base_reference；列向量；R = Rz(yaw)·Ry(pitch)·Rx(roll)。\n不要直接使用尚未确认旋转约定的控制器角度。",
            wraplength=670,
        ).pack(anchor="w", pady=8)
        buttons = ttk.Frame(parent)
        buttons.pack(fill="x", pady=3)
        for text, action in (
            ("添加当前输入", self.add_pose),
            ("导入位姿 JSON…", self.import_poses),
            ("删除选中", self.remove),
            ("清空", self.clear),
            ("模拟演示", self.demo),
        ):
            ttk.Button(buttons, text=text, command=action).pack(side="left", padx=2)
        ttk.Button(parent, text="保存位姿采集文件…", command=self.save_poses).pack(
            anchor="w", pady=4
        )
        table_box = ttk.Frame(parent)
        table_box.pack(fill="both", expand=True, pady=6)
        self.table = ttk.Treeview(
            table_box, columns=("n", "x", "y", "z"), show="headings", height=9
        )
        for key, title in (("n", "编号"), ("x", "X mm"), ("y", "Y mm"), ("z", "Z mm")):
            self.table.heading(key, text=title)
            self.table.column(key, width=90, stretch=True)
        self.table.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table_box, orient="vertical", command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        ttk.Label(parent, textvariable=self.sample_text).pack(anchor="w")
        ttk.Checkbutton(
            parent,
            variable=self.contact_confirmed,
            text="确认：接触点为 B，空间点固定，开口一致，参考系与姿态约定正确",
        ).pack(anchor="w", pady=8)
        ttk.Button(parent, text="求解固定点 TCP", command=self.solve_pivot).pack(anchor="w")

    def draw_diagram(self):
        c = self.diagram
        c.delete("all")
        c.create_text(158, 24, text="夹持区域中心 B", font=("TkDefaultFont", 12, "bold"))
        c.create_rectangle(64, 60, 250, 99, fill="#596878", outline="")
        c.create_rectangle(64, 99, 98, 262, fill="#94a4b5", outline="")
        c.create_rectangle(216, 99, 250, 262, fill="#94a4b5", outline="")
        c.create_text(157, 80, text="夹爪根部", fill="white")
        c.create_line(98, 262, 216, 262, dash=(4, 3), fill="#82909b")
        c.create_text(158, 287, text="两指指尖之间的中点")
        c.create_line(157, 258, 157, 164, arrow="last", width=2, fill="#117c9a")
        c.create_oval(152, 149, 162, 159, fill="#d95d28", outline="")
        c.create_text(180, 153, text="B", fill="#c0481c", font=("TkDefaultFont", 14, "bold"))
        c.create_text(194, 213, text=f"{self.setback.get()} mm", fill="#117c9a")

    def definition(self):
        return core.settings(
            self.reference.get(), self.setback.get(), self.opening.get(), self.note.get()
        )

    def invalidate(self, *_):
        self.result = self.result_definition = self.result_inputs = None
        self.result_text.set("输入已改变，请重新求解后保存。")
        self.draw_diagram()

    def error(self, error):
        self.status.set(str(error))
        messagebox.showerror("请检查输入", str(error))

    def show_result(self, result, inputs):
        self.result, self.result_definition, self.result_inputs = result, self.definition(), inputs
        xyz = np.asarray(result["tcp_in_reference_m"]) * 1000
        text = f"TCP 相对 {self.result_definition['reference_frame']}\n\nX = {xyz[0]:.3f} mm\nY = {xyz[1]:.3f} mm\nZ = {xyz[2]:.3f} mm\n\nTCP 轴与参考系平行（人为定义）。"
        if result.get("fit_residuals"):
            residual = result["fit_residuals"]
            text += f"\n\n拟合 RMS：{residual['rms_mm']:.3f} mm\n最大拟合残差：{residual['max_mm']:.3f} mm"
        if result.get("source") == "simulation":
            text = "【模拟结果，不能用于真机】\n\n" + text
        self.result_text.set(text)
        self.status.set("已求解，可保存独立结果文件。结果不会自动应用到机械臂。")

    def solve_geometry(self):
        try:
            definition = self.definition()
            result = core.geometry(
                [float(v.get()) for v in self.tip],
                [float(v.get()) for v in self.direction],
                definition["setback_from_tip_mm"],
            )
            self.show_result(result, {"operator_declared_geometry_in_reference_frame": True})
        except Exception as error:
            self.error(error)

    def check_sample_settings(self):
        definition = self.definition()
        if self.samples and self.sample_definition != definition:
            raise ValueError("共同设置与现有样本不一致。请恢复原设置，或清空后重新采集。")
        return definition

    def add_pose(self):
        try:
            definition = self.check_sample_settings()
            if self.samples and self.source != "real":
                raise ValueError("模拟样本不能混入真实输入，请先清空")
            values = [float(v.get()) for v in self.pose]
            matrix = core.pose_from_rpy(values[:3], values[3:])
            if any(np.allclose(matrix, s["T_base_reference"], atol=1e-8) for s in self.samples):
                raise ValueError("该位姿已存在，请改变姿态后记录")
            self.sample_definition, self.source = definition, "real"
            self.samples.append(
                {"T_base_reference": matrix.tolist(), "origin": "manual_rpy_RzRyRx"}
            )
            self.refresh()
        except Exception as error:
            self.error(error)

    def refresh(self):
        self.invalidate()
        self.table.delete(*self.table.get_children())
        for index, sample in enumerate(self.samples):
            xyz = np.asarray(sample["T_base_reference"])[:3, 3] * 1000
            self.table.insert(
                "", "end", iid=str(index), values=(index + 1, *(f"{v:.2f}" for v in xyz))
            )
        label = "模拟数据" if self.source == "simulation" else "手动／导入数据"
        self.sample_text.set(f"{len(self.samples)} 组位姿 · {label}")

    def import_poses(self):
        if self.samples:
            self.error(ValueError("请先保存已有结果或清空样本，再导入另一组，避免混合采集条件"))
            return
        path = filedialog.askopenfilename(
            title="导入 T_base_reference 位姿", filetypes=[("JSON", "*.json")]
        )
        if not path:
            return
        try:
            data = core.load_poses(path)
            if self.reference.get().strip() != data["reference_frame"]:
                raise ValueError("文件 reference_frame 与界面参考系不一致，请核对后填写")
            definition = self.definition()
            if "definition" in data and data["definition"] != definition:
                raise ValueError(
                    "采集文件中的退入距离、开口或备注与当前设置不一致，请先按原设置填写"
                )
            self.sample_definition = definition
            self.samples, self.source = data["samples"], data["source"]
            self.contact_confirmed.set(False)
            self.refresh()
        except Exception as error:
            self.error(error)

    def remove(self):
        for index in sorted(map(int, self.table.selection()), reverse=True):
            del self.samples[index]
        self.refresh()

    def clear(self):
        self.samples = []
        self.sample_definition = None
        self.source = "real"
        self.contact_confirmed.set(False)
        self.refresh()

    def demo(self):
        if self.samples:
            self.error(ValueError("请先保存已有结果或清空样本，再打开模拟演示"))
            return
        data = core.demo()
        self.reference.set(data["reference_frame"])
        self.opening.set("40")
        self.note.set("模拟固定点姿态；不是当前机械臂数据")
        self.sample_definition = self.definition()
        self.samples, self.source = data["samples"], data["source"]
        self.refresh()
        self.contact_confirmed.set(True)
        self.solve_pivot()

    def solve_pivot(self):
        try:
            self.check_sample_settings()
            if not self.contact_confirmed.get():
                raise ValueError("请确认 B 点工装、固定空间点、夹爪开口和位姿约定后勾选")
            result = core.pivot([s["T_base_reference"] for s in self.samples])
            result["source"] = self.source
            self.show_result(
                result,
                {
                    "samples": self.samples.copy(),
                    "transform_direction": "T_base_reference",
                    "translation_unit": "m",
                    "operator_confirmed_contact_at_B": True,
                },
            )
        except Exception as error:
            self.error(error)

    def save_poses(self):
        try:
            definition = self.check_sample_settings()
            if not self.samples:
                raise ValueError("没有可保存的位姿")
            path = filedialog.asksaveasfilename(
                title="保存位姿采集文件",
                defaultextension=".json",
                initialfile="tcp_poses.json",
                filetypes=[("JSON", "*.json")],
            )
            if path:
                core.save_poses(path, definition, self.samples, self.source)
                self.status.set(f"位姿已保存：{path}；可用于后续继续导入")
        except Exception as error:
            self.error(error)

    def choose_output(self):
        path = filedialog.askdirectory(title="选择 TCP 结果保存目录")
        if path:
            self.output.set(path)

    def save(self):
        try:
            if self.result is None or self.result_definition != self.definition():
                raise ValueError("请先用当前输入求解 TCP")
            path = core.export(
                self.output.get(), self.result_definition, self.result, self.result_inputs
            )
            self.status.set(f"已保存：{path}")
            messagebox.showinfo("已保存 TCP", str(path))
        except Exception as error:
            self.error(error)


def main():
    parser = argparse.ArgumentParser(description="独立 TCP 位置标定界面；无硬件连接或运动")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = tk.Tk()
    App(root, args.output)
    root.mainloop()


if __name__ == "__main__":
    main()
