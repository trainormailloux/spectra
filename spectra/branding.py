"""Logo, window/taskbar icon and the TEMPO-style splash screen (made by TM)."""
from __future__ import annotations

import ctypes
import os
import sys
import time
import tkinter as tk

from PIL import Image, ImageTk

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
ICO = os.path.join(ASSETS, "icon.ico")
IS_WINDOWS = sys.platform == "win32"


def asset(name: str) -> str:
    return os.path.join(ASSETS, name)


def set_app_id() -> None:
    """Running from Python? Give Spectra its own taskbar identity so Windows
    shows the Spectra logo instead of the Python one. (The .exe has its own.)"""
    if IS_WINDOWS and not getattr(sys, "frozen", False):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TM.Spectra")
        except Exception:  # noqa: BLE001
            pass


def apply_icon(win) -> None:
    """Spectra logo on a window's title bar + taskbar button.
    customtkinter swaps in its own icon ~200 ms after a window opens, so set it twice."""
    def _set():
        try:
            if IS_WINDOWS:
                win.iconbitmap(ICO)
            else:
                img = ImageTk.PhotoImage(Image.open(asset("logo_256.png")))
                win._spectra_icon = img  # keep a reference
                win.iconphoto(False, img)
        except (tk.TclError, OSError):
            pass
    _set()
    try:
        win.after(260, _set)
    except tk.TclError:
        pass


def _round_corners(win) -> None:
    if not IS_WINDOWS:
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        pref = ctypes.c_int(2)  # DWMWCP_ROUND (Windows 11)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:  # noqa: BLE001
        pass


def _ease_out(p: float) -> float:
    return 1 - (1 - p) ** 3


def _clamp(p: float) -> float:
    return max(0.0, min(1.0, p))


def _with_alpha(img: Image.Image, a: float) -> Image.Image:
    if a >= 1:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
    return out


class Splash:
    """Same beats as TEMPO's splash: logo pops in, glyph draws, wordmark fades up,
    then 'made by TM' fades in at the bottom."""

    W, H = 460, 540      # logical size (assets are drawn at 2x)
    INTRO = 1.7          # seconds until on_ready fires

    def __init__(self, root: tk.Misc, on_ready):
        self.root, self.on_ready = root, on_ready
        try:
            dpi = float(root.winfo_fpixels("1i")) / 96.0
        except tk.TclError:
            dpi = 1.0
        self.k = max(1.0, dpi)
        k2 = self.k / 2.0  # 2x assets -> screen pixels
        sz = lambda im: im.resize((max(1, round(im.width * k2)), max(1, round(im.height * k2))), Image.LANCZOS)
        self.bg = sz(Image.open(asset("splash_bg.png")).convert("RGBA"))
        self.tile = sz(Image.open(asset("splash_tile.png")).convert("RGBA"))
        self.prism = sz(Image.open(asset("splash_prism.png")).convert("RGBA"))
        self.rays = sz(Image.open(asset("splash_rays.png")).convert("RGBA"))
        self.word = sz(Image.open(asset("splash_word.png")).convert("RGBA"))
        self.foot = sz(Image.open(asset("splash_foot.png")).convert("RGBA"))
        self.w, self.h = self.bg.size

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.configure(bg="#0B0729")
        self.win.attributes("-topmost", True)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.win.geometry(f"{self.w}x{self.h}+{(sw - self.w) // 2}+{(sh - self.h) // 2}")
        self.label = tk.Label(self.win, bd=0, highlightthickness=0, bg="#0B0729")
        self.label.pack()
        self.win.update_idletasks()
        _round_corners(self.win)
        self._photo = None
        self._ready_fired = False
        self.t0 = time.perf_counter()
        self._frame()

    def _frame(self):
        if self.win is None:
            return
        t = time.perf_counter() - self.t0
        k = self.k
        img = self.bg.copy()
        cx, cy = self.w // 2, round(self.h * 0.42)
        tile_px = 112 * k

        # logo pop: scale .82 -> 1.04 -> 1, fade in over the first 60 %
        p = _clamp(t / 0.7)
        if p < 0.6:
            s, a = 0.82 + 0.22 * (p / 0.6), p / 0.6
        else:
            s, a = 1.04 - 0.04 * ((p - 0.6) / 0.4), 1.0
        if a > 0:
            for layer in (self.tile, self.prism):
                im = layer.resize((max(1, round(layer.width * s)), max(1, round(layer.height * s))), Image.BILINEAR)
                img.alpha_composite(_with_alpha(im, a), (cx - im.width // 2, cy - im.height // 2))

        # spectrum draws out of the prism, left to right
        r = _ease_out(_clamp((t - 0.55) / 0.7))
        if r > 0:
            cut = max(1, round(self.rays.width * r))
            img.alpha_composite(self.rays.crop((0, 0, cut, self.rays.height)),
                                (cx - self.rays.width // 2, cy - self.rays.height // 2))

        # wordmark fades up 6px, 22px under the logo
        f = _ease_out(_clamp((t - 0.8) / 0.5))
        if f > 0:
            y = round(cy + tile_px / 2 + 22 * k + 6 * k * (1 - f))
            img.alpha_composite(_with_alpha(self.word, f), (cx - self.word.width // 2, y))

        # made by TM, 48px off the bottom
        g = _ease_out(_clamp((t - 1.1) / 0.5))
        if g > 0:
            y = round(self.h - 48 * k - self.foot.height + 6 * k * (1 - g))
            img.alpha_composite(_with_alpha(self.foot, g), (cx - self.foot.width // 2, y))

        self._photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self._photo)
        if t >= self.INTRO and not self._ready_fired:
            self._ready_fired = True
            self.root.after(10, self.on_ready)
            return
        self.win.after(16, self._frame)

    def close(self, fade: float = 0.35):
        if self.win is None:
            return
        start = time.perf_counter()

        def step():
            if self.win is None:
                return
            p = (time.perf_counter() - start) / fade
            if p >= 1:
                self.win.destroy()
                self.win = None
                return
            try:
                self.win.attributes("-alpha", 1 - p)
            except tk.TclError:
                pass
            self.win.after(16, step)
        step()
