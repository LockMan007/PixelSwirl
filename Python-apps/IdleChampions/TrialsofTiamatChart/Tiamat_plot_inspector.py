import glob
import json
import os
import warnings
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.ticker import MultipleLocator
import numpy as np
import tkinter as tk
from tkinter import messagebox

# Suppress expected numpy slice warnings
warnings.filterwarnings(
    "ignore", category=RuntimeWarning, message="All-NaN slice encountered"
)

PLOT_DIR = "plot_data"
DEFAULT_TOTAL_HP = 16.00e09  # Tier 10 Exalted Legend default for projection


class PlotDataInspector:
    def __init__(self, root):
        self.root = root
        self.root.title("Tiamat Chart Data Inspector")
        self.root.geometry("850x550")
        self.root.minsize(700, 450)

        self.files = []
        self.runs_data = {}  # filepath -> list of points (or None if invalid)
        self.all_gx = None
        self.all_min_y = None
        self.all_max_y = None

        self.setup_ui()
        self.load_files()

    def setup_ui(self):
        # Main layout: Left panel for file list, Right panel for chart & info
        paned = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, sashrelief=tk.RAISED)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # --- LEFT PANEL ---
        left_frame = tk.Frame(paned, width=250)
        paned.add(left_frame, minsize=200)

        tk.Label(
            left_frame,
            text="Plot Data Files\n(Click or Use Up/Down Arrows)",
            font=("Arial", 9, "bold"),
            justify="center",
        ).pack(pady=(0, 5))

        list_frame = tk.Frame(left_frame)
        list_frame.pack(fill=tk.BOTH, expand=True)

        scrollbar = tk.Scrollbar(list_frame, orient=tk.VERTICAL)
        self.file_listbox = tk.Listbox(
            list_frame,
            yscrollcommand=scrollbar.set,
            font=("Consolas", 10),
            exportselection=False,
            selectmode=tk.SINGLE,
        )
        scrollbar.config(command=self.file_listbox.yview)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Bind selection and arrow keys
        self.file_listbox.bind("<<ListboxSelect>>", self.on_select)
        self.root.bind("<Up>", self.move_up)
        self.root.bind("<Down>", self.move_down)

        # Action buttons under listbox
        btn_frame = tk.Frame(left_frame)
        btn_frame.pack(fill=tk.X, pady=(6, 0))

        tk.Button(
            btn_frame,
            text="Reload List",
            command=self.load_files,
            font=("Arial", 9),
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2))

        tk.Button(
            btn_frame,
            text="Delete File",
            command=self.delete_selected_file,
            fg="red",
            font=("Arial", 9, "bold"),
        ).pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(2, 0))

        # --- RIGHT PANEL ---
        right_frame = tk.Frame(paned)
        paned.add(right_frame, minsize=450)

        # Top banner showing filename and stats
        self.info_label = tk.Label(
            right_frame,
            text="No file selected",
            font=("Arial", 11, "bold"),
            bg="#F0F0F0",
            relief=tk.GROOVE,
            padx=10,
            pady=6,
        )
        self.info_label.pack(fill=tk.X, pady=(0, 5))

        # Checkbox to toggle showing the combined gray background vs isolated file
        opt_frame = tk.Frame(right_frame)
        opt_frame.pack(fill=tk.X)

        self.show_all_gray_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_frame,
            text="Show combined gray area from ALL files behind selected file",
            variable=self.show_all_gray_var,
            command=self.update_chart,
            font=("Arial", 9),
        ).pack(side=tk.LEFT)

        # Matplotlib Figure
        self.fig = plt.Figure(figsize=(5.5, 4), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def get_extended_trajectory(self, run_data):
        """Replicates main app logic to extend a run's points down to 0% HP."""
        if not run_data or not isinstance(run_data, list):
            return [], [], None

        rx = [pt[0] for pt in run_data]
        ry = [pt[1] for pt in run_data]
        finish_x = None

        last_pt = run_data[-1]
        last_x, last_y = last_pt[0], last_pt[1]
        last_dps = float(last_pt[2]) if len(last_pt) > 2 else 0.0

        if last_y <= 1.0:
            finish_x = last_x
        elif last_dps > 0 and last_y > 0:
            rem_hp = (last_y / 100.0) * DEFAULT_TOTAL_HP
            h_to_kill = (rem_hp / last_dps) / 3600.0
            end_x = last_x + h_to_kill
            rx.append(end_x)
            ry.append(0.0)
            if end_x <= 168.0:
                finish_x = end_x

        return rx, ry, finish_x

    def compute_global_gray_area(self):
        """Computes the combined min/max gray envelope across all valid files."""
        gx = np.linspace(0, 168, 500)
        interpolated_y_list = []
        successful_finishes = []

        for filepath, data in self.runs_data.items():
            if not data:
                continue
            rx, ry, finish_x = self.get_extended_trajectory(data)
            if not rx:
                continue

            if finish_x is not None:
                successful_finishes.append(finish_x)

            iy = np.interp(gx, rx, ry, left=np.nan, right=np.nan)
            interpolated_y_list.append(iy)

        if not interpolated_y_list:
            self.all_gx, self.all_min_y, self.all_max_y = None, None, None
            return

        y_matrix = np.array(interpolated_y_list)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=RuntimeWarning)
            min_y = np.nanmin(y_matrix, axis=0)
            max_y = np.nanmax(y_matrix, axis=0)

        if successful_finishes:
            earliest_finish = min(successful_finishes)
            min_y[gx >= earliest_finish] = 0.0

        self.all_gx = gx
        self.all_min_y = min_y
        self.all_max_y = max_y

    def load_files(self):
        self.file_listbox.delete(0, tk.END)
        self.runs_data.clear()

        if not os.path.exists(PLOT_DIR):
            messagebox.showwarning(
                "Folder Not Found", f"Could not find '{PLOT_DIR}' directory."
            )
            return

        self.files = sorted(glob.glob(os.path.join(PLOT_DIR, "*.json")))

        for filepath in self.files:
            filename = os.path.basename(filepath)
            try:
                with open(filepath, "r") as f:
                    data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    self.runs_data[filepath] = data
                    self.file_listbox.insert(tk.END, filename)
                else:
                    self.runs_data[filepath] = None
                    self.file_listbox.insert(tk.END, f"{filename} [EMPTY]")
            except Exception:
                self.runs_data[filepath] = None
                self.file_listbox.insert(tk.END, f"{filename} [CORRUPT]")

        self.compute_global_gray_area()

        if self.files:
            self.file_listbox.selection_set(0)
            self.file_listbox.activate(0)
            self.file_listbox.focus_set()
            self.update_chart()
        else:
            self.info_label.config(text="No .json files found in plot_data/")
            self.ax.clear()
            self.canvas.draw_idle()

    def move_up(self, event):
        sel = self.file_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx > 0:
            self.file_listbox.selection_clear(0, tk.END)
            self.file_listbox.selection_set(idx - 1)
            self.file_listbox.activate(idx - 1)
            self.file_listbox.see(idx - 1)
            self.update_chart()
        return "break"

    def move_down(self, event):
        sel = self.file_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx < len(self.files) - 1:
            self.file_listbox.selection_clear(0, tk.END)
            self.file_listbox.selection_set(idx + 1)
            self.file_listbox.activate(idx + 1)
            self.file_listbox.see(idx + 1)
            self.update_chart()
        return "break"

    def on_select(self, event):
        self.update_chart()

    def delete_selected_file(self):
        sel = self.file_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        filepath = self.files[idx]
        filename = os.path.basename(filepath)

        if messagebox.askyesno(
            "Confirm Delete",
            f"Permanently delete '{filename}'?",
        ):
            try:
                os.remove(filepath)
                self.load_files()
                # Keep selection near deleted index
                if self.files:
                    new_idx = min(idx, len(self.files) - 1)
                    self.file_listbox.selection_clear(0, tk.END)
                    self.file_listbox.selection_set(new_idx)
                    self.file_listbox.activate(new_idx)
                    self.update_chart()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete file:\n{e}")

    def update_chart(self):
        self.ax.clear()
        self.ax.yaxis.tick_right()
        self.ax.yaxis.set_major_locator(MultipleLocator(20))
        self.ax.yaxis.set_major_formatter(
            plt.FuncFormatter(lambda val, loc: f"{int(val)}%")
        )
        self.ax.set_xticks([0, 24, 48, 72, 96, 120, 144, 168])
        self.ax.xaxis.set_minor_locator(MultipleLocator(12))

        for hour in range(24, 168, 24):
            self.ax.axvline(
                x=hour, color="#FDF4A9", linestyle="-", linewidth=1, zorder=1
            )

        # 1. Draw the global combined gray area if toggled on
        if self.show_all_gray_var.get() and self.all_gx is not None:
            self.ax.fill_between(
                self.all_gx,
                self.all_min_y,
                self.all_max_y,
                color="#D3D3D3",
                alpha=0.55,
                zorder=0.5,
                label="All Files Combined Range",
            )

        sel = self.file_listbox.curselection()
        if sel:
            idx = sel[0]
            filepath = self.files[idx]
            filename = os.path.basename(filepath)
            data = self.runs_data.get(filepath)

            if not data:
                self.info_label.config(
                    text=f"File: {filename}  |  Status: EMPTY or INVALID JSON",
                    fg="red",
                )
            else:
                raw_x = [pt[0] for pt in data]
                raw_y = [pt[1] for pt in data]
                ext_x, ext_y, _ = self.get_extended_trajectory(data)

                # Highlight this single file's area under its curve in darker gray
                self.ax.fill_between(
                    ext_x,
                    0,
                    ext_y,
                    color="#808080",
                    alpha=0.35,
                    zorder=2,
                    label=f"{filename} Area",
                )

                # Plot extended projection line
                self.ax.plot(
                    ext_x,
                    ext_y,
                    "--",
                    color="#444444",
                    linewidth=1.5,
                    zorder=3,
                )

                # Plot actual recorded data points
                self.ax.plot(
                    raw_x,
                    raw_y,
                    "-o",
                    color="#0066CC",
                    markersize=5,
                    linewidth=2,
                    zorder=4,
                    label="Recorded Points",
                )

                min_x_val, max_x_val = min(raw_x), max(raw_x)
                min_y_val, max_y_val = min(raw_y), max(raw_y)
                self.info_label.config(
                    text=(
                        f"File: {filename}   |   Points: {len(data)}   |   "
                        f"X: {min_x_val:.1f}h–{max_x_val:.1f}h   |   "
                        f"Y: {min_y_val:.1f}%–{max_y_val:.1f}%"
                    ),
                    fg="black",
                )

        self.ax.set_xlim(0, 168)
        self.ax.set_ylim(0, 100)
        self.ax.legend(loc="upper right", fontsize=8)
        self.canvas.draw_idle()


if __name__ == "__main__":
    root = tk.Tk()
    app = PlotDataInspector(root)
    root.mainloop()