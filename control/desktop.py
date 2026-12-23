#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Helix Control — пульт управления ботом для ПК.

Только стандартная библиотека: tkinter, urllib, json. Собирается в exe через
control/build_exe.bat (PyInstaller).
"""
from __future__ import annotations

import json
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from urllib.error import URLError
from urllib.request import Request, urlopen

CONFIG = Path.home() / ".helix_control.json"
BG = "#0b0d12"
PANEL = "#141822"
PANEL2 = "#1b2130"
LINE = "#252c3c"
TEXT = "#e8ecf4"
MUTED = "#8b95ab"
OK = "#3ddc97"
BAD = "#ff5c6c"
ACCENT = "#7c5cff"
ACCENT2 = "#2ee6d6"


def load_config() -> dict:
    if CONFIG.exists():
        try:
            return json.loads(CONFIG.read_text("utf-8"))
        except Exception:
            return {}
    return {}


def save_config(data: dict) -> None:
    CONFIG.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


class Api:
    def __init__(self, base: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.token = token

    def call(self, path: str, method: str = "GET", timeout: float = 8.0):
        request = Request(
            self.base + path,
            method=method,
            headers={"X-Control-Token": self.token},
        )
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Helix Control")
        self.geometry("760x720")
        self.minsize(680, 640)
        self.configure(bg=BG)

        config = load_config()
        self.base = tk.StringVar(value=config.get("base", ""))
        self.token = tk.StringVar(value=config.get("token", ""))
        self.history: dict[str, list[float]] = {"cpu": [], "ram": []}
        self.was_down = False
        self.last_status: dict = {}

        self._build_connect()
        self._build_services()
        self._build_actions()
        self._build_stats()
        self._build_log()
        self.after(400, self.refresh)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _card(self, title: str) -> tk.Frame:
        frame = tk.Frame(self, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        frame.pack(fill="x", padx=14, pady=6)
        tk.Label(
            frame, text=title.upper(), bg=PANEL, fg=MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=12, pady=(9, 2))
        return frame

    def _build_connect(self) -> None:
        card = self._card("подключение")
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", padx=12, pady=(0, 10))
        tk.Entry(
            row, textvariable=self.base, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
            relief="flat", font=("Segoe UI", 10),
        ).pack(side="left", fill="x", expand=True, ipady=6)
        tk.Entry(
            row, textvariable=self.token, show="•", bg=PANEL2, fg=TEXT,
            insertbackground=TEXT, relief="flat", font=("Segoe UI", 10), width=26,
        ).pack(side="left", padx=8, ipady=6)
        tk.Button(
            row, text="Подключить", command=self.connect, bg=ACCENT, fg="white",
            relief="flat", font=("Segoe UI", 9, "bold"), padx=14, pady=6,
        ).pack(side="left")

    def _build_services(self) -> None:
        card = self._card("сервисы")
        self.pills = tk.Frame(card, bg=PANEL)
        self.pills.pack(fill="x", padx=12, pady=(0, 10))
        self.pill_labels: dict[str, tk.Label] = {}
        for name in ("bot", "api", "supervise", "watchdog", "keepalive"):
            label = tk.Label(
                self.pills, text=f"● {name}", bg=PANEL2, fg=MUTED,
                font=("Segoe UI", 9), padx=10, pady=5,
            )
            label.pack(side="left", padx=(0, 6))
            self.pill_labels[name] = label

    def _build_actions(self) -> None:
        card = self._card("управление")
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", padx=12, pady=(0, 12))
        for text, action, color in (
            ("ЗАПУСТИТЬ", "start", "#25c47c"),
            ("ВЫКЛЮЧИТЬ", "stop", "#e8404f"),
            ("РЕСТАРТ", "restart", ACCENT),
        ):
            tk.Button(
                row, text=text, bg=color, fg="white", relief="flat",
                font=("Segoe UI", 10, "bold"), pady=9,
                command=lambda a=action: self.action(a),
            ).pack(side="left", fill="x", expand=True, padx=4)

        self.auto_btn = tk.Button(
            card, text="Автовключение: —", bg=PANEL2, fg=TEXT, relief="flat",
            font=("Segoe UI", 9), pady=7, command=self.toggle_auto,
        )
        self.auto_btn.pack(fill="x", padx=12, pady=(0, 12))

    def _build_stats(self) -> None:
        card = self._card("нагрузка")
        self.canvas = tk.Canvas(card, height=120, bg="#0d1119", highlightthickness=0)
        self.canvas.pack(fill="x", padx=12, pady=(0, 8))
        self.canvas.bind("<Configure>", lambda _e: self.draw_chart())

        grid = tk.Frame(card, bg=PANEL)
        grid.pack(fill="x", padx=12, pady=(0, 10))
        self.stats: dict[str, tk.Label] = {}
        for index, key in enumerate(
            ("cpu", "ram", "disk", "temp", "bot", "uptime", "last_update", "errors")
        ):
            tk.Label(
                grid, text=key.replace("_", " "), bg=PANEL, fg=MUTED,
                font=("Segoe UI", 8), anchor="w",
            ).grid(row=index, column=0, sticky="w", pady=1)
            value = tk.Label(
                grid, text="—", bg=PANEL, fg=TEXT, font=("Segoe UI", 9), anchor="e",
            )
            value.grid(row=index, column=1, sticky="e", pady=1)
            self.stats[key] = value
        grid.columnconfigure(1, weight=1)

    def _build_log(self) -> None:
        card = self._card("лог")
        self.log = tk.Text(
            card, height=9, bg="#0d1119", fg="#9fb0c9", relief="flat",
            font=("Consolas", 8), wrap="none",
        )
        self.log.pack(fill="both", padx=12, pady=(0, 10))
        self.log.configure(state="disabled")

        self.status_line = tk.Label(
            self, text="не подключено", bg=BG, fg=MUTED, font=("Segoe UI", 8),
        )
        self.status_line.pack(anchor="w", padx=16, pady=(2, 8))

    def connect(self) -> None:
        save_config({"base": self.base.get().strip(), "token": self.token.get().strip()})
        self.refresh()

    def api(self) -> Api | None:
        base, token = self.base.get().strip(), self.token.get().strip()
        if not base or not token:
            return None
        return Api(base, token)

    def action(self, name: str) -> None:
        client = self.api()
        if not client:
            messagebox.showwarning("Helix Control", "Сначала введите адрес и ключ")
            return
        try:
            client.call(f"/api/control/action?action={name}", "POST")
            self.status_line.config(text=f"{name}: отправлено", fg=TEXT)
        except Exception as error:
            messagebox.showerror("Helix Control", f"Не получилось: {error}")
        self.after(2500, self.refresh)

    def toggle_auto(self) -> None:
        paused = not self.last_status.get("paused", False)
        self.action("autostart_off" if paused else "autostart_on")

    def refresh(self) -> None:
        client = self.api()
        if client:
            threading.Thread(target=self._poll, args=(client,), daemon=True).start()
        self.after(5000, self.refresh)

    def _poll(self, client: Api) -> None:
        try:
            status = client.call("/api/control/status")
            stats = client.call("/api/control/stats")
            logs = client.call("/api/control/logs?lines=20")
        except (URLError, OSError, ValueError) as error:
            reason = str(error)
            self.after(0, lambda: self._offline(reason))
            return
        self.after(0, lambda: self._apply(status, stats, logs))

    def _toast(self, text: str, color: str = TEXT) -> None:
        """Некликабельная плашка снизу: не блокирует опрос, в отличие от messagebox."""
        previous = getattr(self, "_toast_window", None)
        if previous is not None and previous.winfo_exists():
            previous.destroy()
        window = tk.Toplevel(self)
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        tk.Label(
            window, text=text, bg=PANEL2, fg=color, font=("Segoe UI", 9), padx=14, pady=9,
        ).pack(padx=1, pady=1)
        window.update_idletasks()
        x = self.winfo_rootx() + self.winfo_width() - window.winfo_width() - 26
        y = self.winfo_rooty() + self.winfo_height() - window.winfo_height() - 26
        window.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self._toast_window = window
        self.after(6000, lambda: window.winfo_exists() and window.destroy())

    def _offline(self, reason: str) -> None:
        self.status_line.config(text=f"нет связи: {reason}", fg=BAD)
        for label in self.pill_labels.values():
            label.config(fg=MUTED)

    def _apply(self, status: dict, stats: dict, logs: dict) -> None:
        self.last_status = status
        healthy = status.get("healthy")
        self.status_line.config(
            text=("бот работает" if healthy else "есть упавшие сервисы")
            + " · " + time.strftime("%H:%M:%S"),
            fg=OK if healthy else BAD,
        )
        for name, alive in status.get("alive", {}).items():
            label = self.pill_labels.get(name)
            if label:
                label.config(fg=OK if alive else BAD)

        self.auto_btn.config(
            text="Автовключение: включено" if not status.get("paused") else "Автовключение: выключено",
            fg=OK if not status.get("paused") else MUTED,
        )

        self.history["cpu"].append(stats.get("cpu", 0))
        self.history["ram"].append(stats.get("ram_percent", 0))
        for values in self.history.values():
            del values[:-60]
        self.draw_chart()

        age = status.get("last_update_age")
        age_text = "нет данных" if age is None else (
            f"{age} с назад" if age < 60 else f"{age // 60} мин назад"
        )
        bot = stats.get("bot")
        self.stats["cpu"].config(text=f"{stats.get('cpu')}% · {stats.get('cpu_count')} ядра")
        self.stats["ram"].config(
            text=f"{stats.get('ram_used_mb')} / {stats.get('ram_total_mb')} МБ "
                 f"({stats.get('ram_percent')}%)"
        )
        self.stats["disk"].config(
            text=f"{stats.get('disk_used_gb')} / {stats.get('disk_total_gb')} ГБ"
        )
        self.stats["temp"].config(
            text="нет датчика" if stats.get("temperature") is None
            else f"{stats.get('temperature')} °C"
        )
        self.stats["bot"].config(
            text=f"pid {bot['pid']} · {bot['rss_mb']} МБ" if bot else "не найден"
        )
        uptime = status.get("host_uptime", 0)
        self.stats["uptime"].config(
            text=f"{uptime // 3600} ч {uptime % 3600 // 60} м"
        )
        self.stats["last_update"].config(text=age_text)
        self.stats["errors"].config(text=str(status.get("errors_in_tail", 0)))

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("1.0", "\n".join(logs.get("lines", [])[-20:]))
        self.log.configure(state="disabled")

        if not healthy and not self.was_down:
            self.was_down = True
            self._toast("Бот упал: часть сервисов не работает", BAD)
        elif healthy and self.was_down:
            self.was_down = False
            self._toast("Бот снова работает", OK)

    def draw_chart(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width() or 700
        height = canvas.winfo_height() or 120
        for step in range(5):
            y = 6 + (height - 12) * step / 4
            canvas.create_line(0, y, width, y, fill="#1c2333")

        def draw(values: list[float], color: str) -> None:
            if len(values) < 2:
                return
            points = []
            for index, value in enumerate(values):
                x = index / 59 * width
                y = height - 6 - min(value, 100) / 100 * (height - 12)
                points.extend((x, y))
            canvas.create_line(*points, fill=color, width=2, smooth=True)

        draw(self.history["ram"], ACCENT)
        draw(self.history["cpu"], ACCENT2)


if __name__ == "__main__":
    App().mainloop()
