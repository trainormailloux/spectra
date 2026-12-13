"""Crosshair drawn on top of the screen (a click-through window – never touches the game)."""
from __future__ import annotations

import tkinter as tk

from . import winapi as W
from .model import Crosshair

KEY = "#010203"  # colour that becomes fully transparent
STYLES = ["Cross", "Cross + dot", "Dot", "Circle", "Circle + dot", "T-shape"]


class CrosshairOverlay:
    def __init__(self, root: tk.Misc):
        self.root = root
        self.win = None
        self.canvas = None
        self.cfg: Crosshair | None = None
        self._keep_on_top_job = None

    # ------------------------------------------------------------ lifecycle
    def _ensure(self):
        if self.win is not None:
            return
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.win.update_idletasks()
        try:
            hwnd = int(self.win.wm_frame(), 16)
        except (ValueError, tk.TclError):
            hwnd = self.win.winfo_id()
        W.make_click_through(hwnd)
        self._keep_on_top()

    def _keep_on_top(self):
        if self.win is None:
            return
        try:
            self.win.attributes("-topmost", True)
            self.win.lift()
        except tk.TclError:
            return
        self._keep_on_top_job = self.root.after(1500, self._keep_on_top)

    def hide(self):
        if self._keep_on_top_job:
            self.root.after_cancel(self._keep_on_top_job)
            self._keep_on_top_job = None
        if self.win is not None:
            self.win.destroy()
        self.win = self.canvas = None

    # ------------------------------------------------------------ drawing
    def update(self, cfg: Crosshair):
        self.cfg = cfg
        if not cfg.enabled:
            self.hide()
            return
        self._ensure()
        half = cfg.size + cfg.gap + cfg.thickness + 6
        box = half * 2 + 1
        sw, sh = W.screen_size()
        x = sw // 2 - half + cfg.offset_x
        y = sh // 2 - half + cfg.offset_y
        self.win.geometry(f"{box}x{box}+{x}+{y}")
        self.win.attributes("-alpha", max(0.1, cfg.opacity / 100))
        self.draw(self.canvas, cfg, half)

    @staticmethod
    def draw(cv: tk.Canvas, cfg: Crosshair, c: int):
        """Draw onto any canvas centred at (c, c). Also used for the live preview."""
        cv.delete("all")
        t, s, g = max(1, cfg.thickness), cfg.size, cfg.gap
        col = cfg.color if cfg.color.lower() != KEY else "#020304"
        style = cfg.style

        def rect(x0, y0, x1, y1):
            if cfg.outline:
                cv.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, fill="#000000", outline="")
            cv.create_rectangle(x0, y0, x1, y1, fill=col, outline="")

        def ring(r):
            if cfg.outline:
                cv.create_oval(c - r - 1, c - r - 1, c + r + 1, c + r + 1, outline="#000000", width=t + 2)
            cv.create_oval(c - r, c - r, c + r, c + r, outline=col, width=t)

        lo, hi = -(t // 2), t - t // 2  # thickness split around the centre
        if style in ("Cross", "Cross + dot", "T-shape"):
            if style != "T-shape":
                rect(c + lo, c - g - s, c + hi, c - g)          # top
            rect(c + lo, c + g, c + hi, c + g + s)              # bottom
            rect(c - g - s, c + lo, c - g, c + hi)              # left
            rect(c + g, c + lo, c + g + s, c + hi)              # right
        if style in ("Circle", "Circle + dot"):
            ring(max(2, s))
        if style in ("Dot", "Cross + dot", "Circle + dot"):
            d = max(1, t)
            rect(c - d // 2, c - d // 2, c - d // 2 + d, c - d // 2 + d)
