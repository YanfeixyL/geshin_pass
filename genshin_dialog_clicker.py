"""Genshin Impact background F-key clicker."""

from __future__ import annotations

import queue
import ctypes
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox, ttk

from input_backend import (
    GetAsyncKeyState,
    send_f_to_window,
    send_f1_to_window,
)
from window_target import GameWindow, enumerate_genshin_windows, is_window_available


VK_F8 = 0x77
VK_F12 = 0x7B
SW_SHOWNORMAL = 1


def is_running_as_admin() -> bool:
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    is_user_an_admin = shell32.IsUserAnAdmin
    is_user_an_admin.argtypes = ()
    is_user_an_admin.restype = wintypes.BOOL
    return bool(is_user_an_admin())


def relaunch_as_admin() -> bool:
    """Ask Windows to relaunch this script elevated, then return success."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell_execute = shell32.ShellExecuteW
    shell_execute.argtypes = (
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_int,
    )
    shell_execute.restype = wintypes.HINSTANCE
    parameters = subprocess.list2cmdline([__file__, *sys.argv[1:]])
    result = shell_execute(None, "runas", sys.executable, parameters, None, SW_SHOWNORMAL)
    return result > 32


class ClickerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("原神剧情连点器")
        self.root.geometry("540x520")
        self.root.minsize(500, 480)
        self.root.configure(bg="#f5f7fa")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.running = threading.Event()
        self.shutdown = threading.Event()
        self.ui_events: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self.press_count = 0
        self.f1_count = 0
        self.active_interval = 0.12
        self.f1_enabled_at = 0.0
        self.active_hwnd: int | None = None
        self.last_diagnostic = "尚未执行发送测试"
        self.windows: dict[str, GameWindow] = {}

        self.interval = tk.StringVar(value="120")
        self.f1_delay = tk.StringVar(value="2500")
        self.target = tk.StringVar(value="正在扫描原神窗口...")
        self.status = tk.StringVar(value="已停止")
        self.count = tk.StringVar(value="0")
        self.status_detail = tk.StringVar(value="选择目标窗口后即可开始")
        self.target_detail = tk.StringVar(value="尚未扫描目标窗口")

        self._configure_style()
        self._build_ui()
        self.refresh_windows()

        self.worker = threading.Thread(target=self._press_loop, daemon=True)
        self.hotkey_watcher = threading.Thread(target=self._hotkey_loop, daemon=True)
        self.worker.start()
        self.hotkey_watcher.start()
        self.root.after(50, self._process_ui_events)
        self.root.after(100, self._refresh_ui)

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("App.TFrame", background="#f5f7fa")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("Title.TLabel", background="#f5f7fa", foreground="#172033", font=("Segoe UI", 21, "bold"))
        style.configure("Subtitle.TLabel", background="#f5f7fa", foreground="#697386", font=("Segoe UI", 10))
        style.configure("CardTitle.TLabel", background="#ffffff", foreground="#172033", font=("Segoe UI", 11, "bold"))
        style.configure("CardText.TLabel", background="#ffffff", foreground="#697386", font=("Segoe UI", 9))
        style.configure("Status.TLabel", background="#ffffff", foreground="#697386", font=("Segoe UI", 10, "bold"))
        style.configure("Accent.TButton", background="#d95d39", foreground="#ffffff", borderwidth=0, padding=(16, 10), font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#bd4b2c"), ("disabled", "#c7cbd1")])
        style.configure("Stop.TButton", background="#ffffff", foreground="#b5402c", borderwidth=1, padding=(14, 10), font=("Segoe UI", 10, "bold"))
        style.map("Stop.TButton", background=[("active", "#fff2ef")])
        style.configure("Refresh.TButton", background="#ffffff", foreground="#344054", borderwidth=1, padding=(10, 6))
        style.configure("TEntry", fieldbackground="#ffffff", padding=7)
        style.configure("TCombobox", fieldbackground="#ffffff", padding=6)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, style="App.TFrame")
        outer.pack(fill="both", expand=True)

        scroll_host = ttk.Frame(outer, style="App.TFrame")
        scroll_host.pack(fill="both", expand=True)
        canvas = tk.Canvas(scroll_host, background="#f5f7fa", highlightthickness=0)
        scrollbar = ttk.Scrollbar(scroll_host, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        content = ttk.Frame(canvas, style="App.TFrame", padding=(28, 25, 20, 22))
        window_id = canvas.create_window((0, 0), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window_id, width=event.width))
        self.root.bind_all("<MouseWheel>", lambda event: canvas.yview_scroll(-int(event.delta / 120), "units"))

        ttk.Label(content, text="原神剧情连点器", style="Title.TLabel").pack(anchor="w")
        ttk.Label(content, text="后台定向发送 F 键，不改变当前应用焦点", style="Subtitle.TLabel").pack(anchor="w", pady=(5, 22))

        target_card = ttk.Frame(content, style="Card.TFrame", padding=18)
        target_card.pack(fill="x", pady=(0, 12))
        ttk.Label(target_card, text="目标窗口", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(target_card, text="只向选中的原神窗口投递 F，不影响浏览器与其他应用", style="CardText.TLabel").pack(anchor="w", pady=(5, 12))
        target_row = ttk.Frame(target_card, style="Card.TFrame")
        target_row.pack(fill="x")
        self.target_combo = ttk.Combobox(target_row, textvariable=self.target, state="readonly")
        self.target_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(target_row, text="刷新窗口", style="Refresh.TButton", command=self.refresh_windows).pack(side="left", padx=(10, 0))
        ttk.Label(target_card, textvariable=self.target_detail, style="CardText.TLabel").pack(anchor="w", pady=(9, 0))

        setting_card = ttk.Frame(content, style="Card.TFrame", padding=18)
        setting_card.pack(fill="x", pady=(0, 12))
        ttk.Label(setting_card, text="发送设置", style="CardTitle.TLabel").pack(anchor="w")
        setting_row = ttk.Frame(setting_card, style="Card.TFrame")
        setting_row.pack(fill="x", pady=(13, 0))
        ttk.Label(setting_row, text="按键间隔", style="CardText.TLabel").pack(side="left")
        ttk.Entry(setting_row, textvariable=self.interval, width=10).pack(side="left", padx=(14, 8))
        ttk.Label(setting_row, text="毫秒    建议 80 - 300", style="CardText.TLabel").pack(side="left")

        safeguard_row = ttk.Frame(setting_card, style="Card.TFrame")
        safeguard_row.pack(fill="x", pady=(13, 0))
        ttk.Label(safeguard_row, text="F1 启动延迟", style="CardText.TLabel").pack(side="left")
        ttk.Entry(safeguard_row, textvariable=self.f1_delay, width=10).pack(side="left", padx=(14, 8))
        ttk.Label(safeguard_row, text="毫秒", style="CardText.TLabel").pack(side="left")
        ttk.Label(setting_card, text="延迟结束后：每个周期均先发 F1，半个 F 间隔后发 F；两者同频且不同时发送", style="CardText.TLabel").pack(anchor="w", pady=(10, 0))

        status_card = ttk.Frame(content, style="Card.TFrame", padding=18)
        status_card.pack(fill="x", pady=(0, 16))
        status_row = ttk.Frame(status_card, style="Card.TFrame")
        status_row.pack(fill="x")
        ttk.Label(status_row, text="当前状态", style="CardText.TLabel").pack(side="left")
        self.status_label = ttk.Label(status_row, textvariable=self.status, style="Status.TLabel")
        self.status_label.pack(side="left", padx=(16, 0))
        ttk.Label(status_row, text="F 已发送", style="CardText.TLabel").pack(side="left", padx=(38, 0))
        ttk.Label(status_row, textvariable=self.count, style="Status.TLabel").pack(side="left", padx=(8, 0))
        ttk.Label(status_row, text="F1 探针", style="CardText.TLabel").pack(side="left", padx=(22, 0))
        self.f1_count_label = ttk.Label(status_row, text="0", style="Status.TLabel")
        self.f1_count_label.pack(side="left", padx=(8, 0))
        ttk.Label(status_card, textvariable=self.status_detail, style="CardText.TLabel").pack(anchor="w", pady=(9, 0))

        button_row = ttk.Frame(content, style="App.TFrame")
        button_row.pack(fill="x")
        self.toggle_button = ttk.Button(button_row, text="发送 F", style="Accent.TButton", command=self.toggle_clicker)
        self.toggle_button.pack(side="left", fill="x", expand=True)
        ttk.Button(button_row, text="发送一次 F", style="Refresh.TButton", command=self.send_once).pack(side="left", padx=(10, 0))
        ttk.Button(button_row, text="紧急停止", style="Stop.TButton", command=self.stop).pack(side="left", padx=(10, 0))

        ttk.Label(content, text="F8 启停    F12 紧急停止    Esc 关闭窗口    鼠标滚轮可滚动", style="Subtitle.TLabel").pack(anchor="w", pady=(18, 0))

    def refresh_windows(self) -> None:
        try:
            discovered = enumerate_genshin_windows()
        except OSError as error:
            self.windows.clear()
            self.target_combo["values"] = ()
            self.target.set("扫描失败")
            self.target_detail.set(f"无法扫描窗口：{error}")
            return

        self.windows = {window.display_name: window for window in discovered}
        values = list(self.windows)
        self.target_combo["values"] = values
        if values:
            if self.target.get() not in self.windows:
                self.target.set(values[0])
            self.target_detail.set("已找到目标窗口；后台发送不会切换当前应用焦点")
        else:
            self.target.set("未检测到原神窗口")
            self.target_detail.set("请先启动原神，再点击刷新")

    def _get_interval_seconds(self) -> float | None:
        try:
            milliseconds = float(self.interval.get().strip())
        except ValueError:
            return None
        if not 30 <= milliseconds <= 10000:
            return None
        return milliseconds / 1000

    def _get_milliseconds(self, variable: tk.StringVar, minimum: int, maximum: int) -> float | None:
        try:
            milliseconds = float(variable.get().strip())
        except ValueError:
            return None
        if not minimum <= milliseconds <= maximum:
            return None
        return milliseconds / 1000

    def toggle_clicker(self) -> None:
        if self.running.is_set():
            self.stop()
            return
        interval = self._get_interval_seconds()
        f1_delay = self._get_milliseconds(self.f1_delay, 0, 600000)
        window = self.windows.get(self.target.get())
        if interval is None or f1_delay is None:
            messagebox.showerror("间隔无效", "F 间隔为 30 到 10000；F1 启动延迟为 0 到 600000（单位均为毫秒）。")
            return
        if window is None or not is_window_available(window.hwnd):
            messagebox.showwarning("没有可用目标", "没有找到可用的原神窗口，请启动游戏后刷新。")
            self.refresh_windows()
            return
        self.active_interval = interval
        self.f1_enabled_at = time.monotonic() + f1_delay
        self.active_hwnd = window.hwnd
        self.running.set()
        self.status_detail.set("后台运行中：F1 将在延迟结束后的下一个 F 周期开始同频交错发送")

    def stop(self) -> None:
        self.running.clear()
        self.active_hwnd = None
        self.status_detail.set("已停止，可以重新选择目标窗口")

    def send_once(self) -> None:
        """Run one visible diagnostic send without starting the repeat worker."""
        window = self.windows.get(self.target.get())
        if window is None or not is_window_available(window.hwnd):
            messagebox.showwarning("没有可用目标", "请先刷新并选择一个可用的原神窗口。")
            return
        try:
            send_f_to_window(window.hwnd)
            result = "后台消息已投递；请确认原神是否实际响应"
        except OSError as error:
            self.last_diagnostic = f"发送失败：{error}"
            self.status_detail.set(self.last_diagnostic)
            messagebox.showerror("发送测试失败", self.last_diagnostic)
            return
        self.press_count += 1
        self.last_diagnostic = f"单次发送完成：{result}"
        self.status_detail.set(self.last_diagnostic)

    def _press_loop(self) -> None:
        while not self.shutdown.is_set():
            if not self.running.wait(0.05):
                continue
            hwnd = self.active_hwnd
            if hwnd is None or not is_window_available(hwnd):
                self.running.clear()
                self.ui_events.put(("target_lost", None))
                continue
            try:
                f1_active = time.monotonic() >= self.f1_enabled_at
                if f1_active:
                    send_f1_to_window(hwnd)
                    self.f1_count += 1
                    self.shutdown.wait(self.active_interval / 2)
                    if not self.running.is_set():
                        continue
                send_f_to_window(hwnd)
            except OSError as error:
                self.running.clear()
                self.ui_events.put(("error", str(error)))
                continue
            self.press_count += 1
            self.shutdown.wait(self.active_interval / 2 if f1_active else self.active_interval)

    def _hotkey_loop(self) -> None:
        previous_f8 = False
        previous_f12 = False
        while not self.shutdown.is_set():
            f8_down = bool(GetAsyncKeyState(VK_F8) & 0x8000)
            f12_down = bool(GetAsyncKeyState(VK_F12) & 0x8000)
            if f8_down and not previous_f8:
                self.ui_events.put(("toggle", None))
            if f12_down and not previous_f12:
                self.ui_events.put(("stop", None))
            previous_f8 = f8_down
            previous_f12 = f12_down
            self.shutdown.wait(0.04)

    def _process_ui_events(self) -> None:
        try:
            while True:
                event, value = self.ui_events.get_nowait()
                if event == "toggle":
                    self.toggle_clicker()
                elif event == "stop":
                    self.stop()
                elif event == "target_lost":
                    self.status_detail.set("原神窗口不可用，已自动停止，请刷新窗口列表")
                elif event == "error" and value is not None:
                    message = f"无法发送键盘输入：{value}"
                    if "WinError 5" in value or "拒绝访问" in value:
                        message += "\n\n请以管理员身份运行连点器，并确保原神已启动。"
                    messagebox.showerror("发送失败", message)
        except queue.Empty:
            pass
        if not self.shutdown.is_set():
            self.root.after(50, self._process_ui_events)

    def _refresh_ui(self) -> None:
        is_running = self.running.is_set()
        self.status.set("运行中" if is_running else "已停止")
        self.count.set(str(self.press_count))
        self.f1_count_label.configure(text=str(self.f1_count))
        self.toggle_button.configure(text="停止发送" if is_running else "发送 F")
        self.status_label.configure(foreground="#16803c" if is_running else "#697386")
        if not self.shutdown.is_set():
            self.root.after(100, self._refresh_ui)

    def close(self) -> None:
        self.running.clear()
        self.shutdown.set()
        self.root.destroy()


def main() -> None:
    if not is_running_as_admin():
        if relaunch_as_admin():
            return
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("需要管理员权限", "后台发送到原神需要管理员权限，连点器未能提权启动。")
        root.destroy()
        return
    root = tk.Tk()
    app = ClickerApp(root)
    root.bind("<Escape>", lambda _event: app.close())
    root.mainloop()


if __name__ == "__main__":
    main()
