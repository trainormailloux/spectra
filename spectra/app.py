"""Spectra – main window."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from dataclasses import asdict, fields
from tkinter import colorchooser, filedialog

import customtkinter as ctk
from PIL import Image

from . import color as C
from . import winapi as W
from .branding import Splash, apply_icon, asset, set_app_id
from .color import Engine
from .model import KNOWN_GAMES, SCENE_PRESETS, AppSettings, Look, decode_look, encode_look, settings_dir
from .overlay import STYLES, CrosshairOverlay
from .phone import PhoneServer

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

ACCENT = "#7C5CFF"
MUTED = ("#5d6475", "#8a93a6")
CARD = ("#f1f2f6", "#171a22")
DESKTOP = "Desktop"

PAGES = ["Colour", "Fine tune", "Eye care", "Resolution", "Games", "Looks", "Crosshair", "Boost & Zoom", "Phone", "Settings"]
LOOK_INT = {f.name for f in fields(Look) if f.type in ("int", int)}


# =============================================================== small widgets

class Card(ctk.CTkFrame):
    def __init__(self, master, title: str = "", note: str = ""):
        super().__init__(master, fg_color=CARD, corner_radius=14)
        if title:
            ctk.CTkLabel(self, text=title, font=ctk.CTkFont(size=15, weight="bold"), anchor="w").pack(
                fill="x", padx=16, pady=(14, 0))
        if note:
            ctk.CTkLabel(self, text=note, text_color=MUTED, anchor="w", justify="left", wraplength=620).pack(
                fill="x", padx=16, pady=(2, 4))


class SliderRow(ctk.CTkFrame):
    """label · slider · value.  Double-click the value to reset it."""

    def __init__(self, master, app, label, obj_fn, attr, lo, hi, step=1, fmt="{:.0f}", suffix="", default=None, on_change=None):
        super().__init__(master, fg_color="transparent")
        self.app, self.obj_fn, self.attr, self.fmt, self.suffix = app, obj_fn, attr, fmt, suffix
        self.is_int = isinstance(getattr(obj_fn(), attr), int) and not isinstance(getattr(obj_fn(), attr), bool)
        self.default = default if default is not None else getattr(type(obj_fn())(), attr)
        self.on_change = on_change or app.apply_now
        self.columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text=label, width=120, anchor="w").grid(row=0, column=0, padx=(16, 8), pady=6)
        steps = max(1, int(round((hi - lo) / step)))
        self.slider = ctk.CTkSlider(self, from_=lo, to=hi, number_of_steps=steps, command=self._moved,
                                    button_color=ACCENT, progress_color=ACCENT)
        self.slider.grid(row=0, column=1, sticky="ew", pady=6)
        self.value = ctk.CTkLabel(self, text="", width=70, anchor="e", cursor="hand2")
        self.value.grid(row=0, column=2, padx=(8, 16))
        self.value.bind("<Double-Button-1>", lambda _e: self.set(self.default))
        app.rows.append(self)
        self.refresh()

    def _moved(self, v):
        self.set(int(round(v)) if self.is_int else round(float(v), 2), move_slider=False)

    def set(self, v, move_slider=True):
        setattr(self.obj_fn(), self.attr, v)
        if move_slider:
            self.slider.set(v)
        self.value.configure(text=self.fmt.format(v) + self.suffix)
        self.on_change()

    def refresh(self):
        v = getattr(self.obj_fn(), self.attr)
        self.slider.set(v)
        self.value.configure(text=self.fmt.format(v) + self.suffix)


class KeyBindButton(ctk.CTkButton):
    """Click, then press any key or mouse side button. Esc clears."""

    def __init__(self, master, app, obj_fn, attr):
        self.app, self.obj_fn, self.attr = app, obj_fn, attr
        super().__init__(master, width=140, command=self._start, fg_color="#2a2f3d", hover_color="#343a4b")
        self._ticks = 0
        self.refresh()

    def refresh(self):
        self.configure(text=W.vk_name(getattr(self.obj_fn(), self.attr)))

    def _start(self):
        self.configure(text="Press a key…")
        self.app.binding = True
        self._ticks = 0
        self.after(250, self._poll)  # let the click that opened us finish

    def _poll(self):
        vk = W.first_pressed_key()
        self._ticks += 1
        if vk or self._ticks > 300:
            if vk == 0x1B:
                vk = 0
            if vk is not None:
                setattr(self.obj_fn(), self.attr, vk)
                self.app.save_soon()
            self.app.binding = False
            self.refresh()
            return
        self.after(20, self._poll)


# =============================================================== the app

class SpectraApp(ctk.CTk):
    def __init__(self, start_minimized: bool = False):
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.title("Spectra")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"980x680+{max(0, (sw - 980) // 2)}+{max(0, (sh - 680) // 2 - 20)}")
        self.minsize(860, 600)
        apply_icon(self)

        self.s = AppSettings.load()
        self.engine = Engine()
        self.overlay = CrosshairOverlay(self)
        self.target = DESKTOP          # which look is live + being edited
        self.manual_target = False     # user picked a game look by hand
        self.rows: list[SliderRow] = []
        self.binding = False
        self._apply_job = self._save_job = None
        self._keys_prev = {}
        self.dark_on = self.zoom_on = False
        self.phone: PhoneServer | None = None
        self.phone_win = None
        self.tray = None
        self.tray_q: "queue.Queue[str]" = queue.Queue()
        self._snapshot = {}
        self._auto_last = DESKTOP

        self.splash = None
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if start_minimized or self.s.start_minimized:
            self._finish_startup(hidden=True)          # autostart: no splash
        else:
            self.withdraw()
            self.splash = Splash(self, self._finish_startup)

    def _finish_startup(self, hidden: bool = False):
        self._build()
        self.apply_now()
        self.overlay.update(self.s.crosshair)
        self.after(15, self._tick_keys)
        self.after(1000, self._tick_profiles)
        self.after(100, self._drain_queues)
        self._setup_tray()
        if hidden:
            self.after(200, self.withdraw if self.tray else self.iconify)
            return
        self.deiconify()
        self.lift()
        self.focus_force()
        if self.splash:
            self.splash.close()

    # ----------------------------------------------------------- current look
    @property
    def look(self) -> Look:
        if self.target != DESKTOP and self.target in self.s.profiles:
            return self.s.profiles[self.target]
        return self.s.desktop

    def set_target(self, target: str, manual: bool = False):
        if target != DESKTOP and target not in self.s.profiles:
            target = DESKTOP
        self.target = target
        self.manual_target = manual and target != DESKTOP
        self.target_menu.set(self._target_label(target))
        for r in self.rows:
            r.refresh()
        self.apply_now()

    def _target_label(self, t):
        return DESKTOP if t == DESKTOP else self._game_name(t)

    def _game_name(self, exe):
        for name, (e, _l) in KNOWN_GAMES.items():
            if e.lower() == exe:
                return name
        return exe

    # ----------------------------------------------------------- applying
    def apply_now(self):
        """Debounced: slider drags call this many times a second."""
        if self._apply_job is None:
            self._apply_job = self.after(16, self._apply)
        self.save_soon()

    def _apply(self):
        self._apply_job = None
        self.engine.dark_boost = self.s.boost.dark_strength / 100 if self.dark_on else 0.0
        self.engine.apply(self.look, self.s.comfort)
        self._snapshot = {
            "target": self._target_label(self.target),
            "look": asdict(self.look),
            "scenes": list(SCENE_PRESETS),
            "crosshair": self.s.crosshair.enabled,
        }
        self._update_gamma_warning()

    def save_soon(self):
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(800, self._save)

    def _save(self):
        self._save_job = None
        try:
            self.s.save()
        except OSError as exc:
            self.status(f"Couldn't save settings: {exc}")

    def status(self, text: str):
        self.status_lbl.configure(text=text)

    # ----------------------------------------------------------- layout
    def _build(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=190, corner_radius=0, fg_color=("#e6e8ef", "#11131a"))
        side.grid(row=0, column=0, rowspan=2, sticky="ns")
        side.grid_propagate(False)
        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(fill="x", padx=14, pady=(20, 2))
        self._img_logo = ctk.CTkImage(Image.open(asset("logo_sidebar.png")), size=(38, 38))
        word = Image.open(asset("side_word.png"))
        self._img_word = ctk.CTkImage(word, size=(word.width // 2, word.height // 2))
        ctk.CTkLabel(brand, text="", image=self._img_logo).pack(side="left")
        ctk.CTkLabel(brand, text="", image=self._img_word).pack(side="left", padx=(10, 0))
        ctk.CTkLabel(side, text="Screen colour for games", text_color=MUTED, font=ctk.CTkFont(size=12)).pack(
            padx=18, anchor="w", pady=(4, 14))
        foot = Image.open(asset("side_foot.png"))
        self._img_foot = ctk.CTkImage(foot, size=(foot.width // 2, foot.height // 2))
        ctk.CTkLabel(side, text="", image=self._img_foot).pack(side="bottom", pady=(0, 18))
        self.nav = {}
        for name in PAGES:
            b = ctk.CTkButton(side, text=name, anchor="w", height=36, corner_radius=8, fg_color="transparent",
                              text_color=("#1b1e27", "#d7dbe5"), hover_color=("#d5d8e2", "#1f2330"),
                              command=lambda n=name: self.show(n))
            b.pack(fill="x", padx=10, pady=2)
            self.nav[name] = b

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        head = ctk.CTkFrame(main, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 6))
        self.page_title = ctk.CTkLabel(head, text="", font=ctk.CTkFont(size=24, weight="bold"))
        self.page_title.pack(side="left")
        self.target_menu = ctk.CTkOptionMenu(head, values=[DESKTOP], command=self._pick_target, width=220,
                                             fg_color="#2a2f3d", button_color="#343a4b")
        self.target_menu.pack(side="right")
        ctk.CTkLabel(head, text="Look:", text_color=MUTED).pack(side="right", padx=8)

        self.pages = {}
        for name in PAGES:
            f = ctk.CTkScrollableFrame(main, fg_color="transparent")
            self.pages[name] = f
            getattr(self, "_page_" + name.lower().replace(" & ", "_").replace(" ", "_"))(f)

        self.status_lbl = ctk.CTkLabel(self, text="", anchor="w", text_color=MUTED)
        self.status_lbl.grid(row=1, column=1, sticky="ew", padx=22, pady=(0, 8))
        self._refresh_target_menu()
        self.show("Colour")
        gpu = W.gpu_name()
        self.status(f"{gpu} · " + ("NVIDIA Digital Vibrance active" if self.engine.nvidia else "Vibrance through the Windows colour layer")
                    + ("" if self.engine.mag.ok else f" · colour layer unavailable: {self.engine.mag.error}"))

    def show(self, name):
        for n, f in self.pages.items():
            f.grid_forget()
            self.nav[n].configure(fg_color="transparent")
        self.pages[name].grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 6))
        self.nav[name].configure(fg_color=ACCENT)
        self.page_title.configure(text=name)
        if name == "Resolution":
            self._load_display()

    def _pick_target(self, label):
        if label == DESKTOP:
            self.set_target(DESKTOP)
            return
        for exe in self.s.profiles:
            if self._game_name(exe) == label:
                self.set_target(exe, manual=True)
                return

    def _refresh_target_menu(self):
        self.target_menu.configure(values=[DESKTOP] + [self._game_name(e) for e in self.s.profiles])
        self.target_menu.set(self._target_label(self.target))

    # ----------------------------------------------------------- pages
    def _page_colour(self, p):
        c = Card(p, "Saturation", "Pushes colour across the whole screen, past what games allow. 100 = unchanged.")
        c.pack(fill="x", pady=6, padx=6)
        SliderRow(c, self, "Saturation", lambda: self.look, "saturation", 0, 300, suffix="%").pack(fill="x", pady=(0, 10))
        c = Card(p, "Digital vibrance",
                 "50 = unchanged, 100 = NVIDIA's maximum, up to 350. On NVIDIA it moves NVIDIA's own vibrance "
                 "and stacks the colour layer on top; on AMD/Intel the same slider runs through the colour layer.")
        c.pack(fill="x", pady=6, padx=6)
        SliderRow(c, self, "Vibrance", lambda: self.look, "vibrance", 50, 350, suffix="%").pack(fill="x", pady=(0, 10))
        c = Card(p, "Quick scenes", "Drops a scene look into the look selected at the top right.")
        c.pack(fill="x", pady=6, padx=6)
        grid = ctk.CTkFrame(c, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(4, 12))
        for i, name in enumerate(SCENE_PRESETS):
            ctk.CTkButton(grid, text=name, fg_color="#2a2f3d", hover_color="#343a4b",
                          command=lambda n=name: self.use_look(SCENE_PRESETS[n], n)).grid(
                row=i // 4, column=i % 4, padx=4, pady=4, sticky="ew")
            grid.columnconfigure(i % 4, weight=1)
        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(fill="x", padx=6, pady=6)
        ctk.CTkButton(row, text="Reset this look", fg_color="#3a2a35", hover_color="#4a3343",
                      command=lambda: self.use_look(Look(), "default")).pack(side="left")
        ctk.CTkLabel(p, text="Tip: play in borderless / windowed fullscreen. Windows' colour layer can't draw over "
                             "exclusive fullscreen. Panic reset: Ctrl + Shift + End.",
                     text_color=MUTED, wraplength=640, justify="left").pack(anchor="w", padx=12, pady=8)

    def _page_fine_tune(self, p):
        c = Card(p, "Fine tune")
        c.pack(fill="x", pady=6, padx=6)
        L = lambda: self.look
        SliderRow(c, self, "Brightness", L, "brightness", -50, 50).pack(fill="x")
        SliderRow(c, self, "Contrast", L, "contrast", 50, 150, suffix="%").pack(fill="x")
        SliderRow(c, self, "Gamma", L, "gamma", 0.5, 2.0, step=0.05, fmt="{:.2f}").pack(fill="x")
        SliderRow(c, self, "Temperature", L, "temperature", 3000, 10000, step=100, suffix=" K").pack(fill="x", pady=(0, 10))
        self.gamma_warn = ctk.CTkFrame(c, fg_color="transparent")
        ctk.CTkLabel(self.gamma_warn, text="Windows limited how far gamma / Dark Boost can go.",
                     text_color="#f0b35a").pack(side="left", padx=16)
        ctk.CTkButton(self.gamma_warn, text="Unlock full range (admin)", width=180,
                      command=self._unlock_gamma).pack(side="left", padx=8, pady=(0, 10))
        c = Card(p, "Colour balance")
        c.pack(fill="x", pady=6, padx=6)
        SliderRow(c, self, "Hue", L, "hue", -180, 180, suffix="°").pack(fill="x")
        SliderRow(c, self, "Red", L, "red", 0, 200, suffix="%").pack(fill="x")
        SliderRow(c, self, "Green", L, "green", 0, 200, suffix="%").pack(fill="x")
        SliderRow(c, self, "Blue", L, "blue", 0, 200, suffix="%").pack(fill="x", pady=(0, 10))

    def _update_gamma_warning(self):
        bad = not self.engine.gamma_ok and not W.gamma_range_unlocked()
        packed = bool(self.gamma_warn.winfo_manager())
        if bad and not packed:
            self.gamma_warn.pack(fill="x")
        elif not bad and packed:
            self.gamma_warn.pack_forget()

    def _unlock_gamma(self):
        W.unlock_gamma_range()
        self.status("Approve the admin prompt, then sign out and back in (or restart) for it to take effect.")

    def _page_eye_care(self, p):
        cf = lambda: self.s.comfort
        c = Card(p, "Eye care", "Applies on top of every look, desktop and games.")
        c.pack(fill="x", pady=6, padx=6)
        SliderRow(c, self, "Warmth", cf, "warmth", 0, 100, suffix="%").pack(fill="x")
        SliderRow(c, self, "Dim", cf, "dim", 0, 80, suffix="%").pack(fill="x")
        SliderRow(c, self, "Softness", cf, "softness", 0, 100, suffix="%").pack(fill="x", pady=(0, 10))
        c = Card(p, "Colour vision aids", "Shifts colours you have trouble telling apart into ones you can see.")
        c.pack(fill="x", pady=6, padx=6)
        self.aid = ctk.CTkSegmentedButton(c, values=C.VISION_AIDS, command=self._set_aid,
                                          selected_color=ACCENT, selected_hover_color=ACCENT)
        self.aid.pack(fill="x", padx=16, pady=8)
        self.aid.set(C.VISION_AIDS[self.s.comfort.vision_aid])
        SliderRow(c, self, "Strength", cf, "vision_strength", 0, 100, suffix="%").pack(fill="x", pady=(0, 10))

    def _set_aid(self, label):
        self.s.comfort.vision_aid = C.VISION_AIDS.index(label)
        self.apply_now()

    # ---------------- resolution
    def _page_resolution(self, p):
        c = Card(p, "Display")
        c.pack(fill="x", pady=6, padx=6)
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(fill="x", padx=16, pady=10)
        self.displays = W.list_displays()
        self.disp_menu = ctk.CTkOptionMenu(g, values=[d[1] for d in self.displays] or ["No display"],
                                           command=lambda _v: self._load_display(), width=320)
        self.disp_menu.grid(row=0, column=0, columnspan=3, sticky="w", pady=4)
        ctk.CTkLabel(g, text="Resolution").grid(row=1, column=0, sticky="w", pady=4)
        ctk.CTkLabel(g, text="Refresh rate").grid(row=1, column=1, sticky="w", padx=10)
        ctk.CTkLabel(g, text="Scaling").grid(row=1, column=2, sticky="w")
        self.res_menu = ctk.CTkOptionMenu(g, values=["…"], command=self._res_picked, width=170)
        self.res_menu.grid(row=2, column=0, sticky="w")
        self.hz_menu = ctk.CTkOptionMenu(g, values=["…"], width=120)
        self.hz_menu.grid(row=2, column=1, sticky="w", padx=10)
        self.scale_menu = ctk.CTkOptionMenu(g, values=list(W.SCALING), width=120)
        self.scale_menu.grid(row=2, column=2, sticky="w")
        self.cur_lbl = ctk.CTkLabel(c, text="", text_color=MUTED, anchor="w")
        self.cur_lbl.pack(fill="x", padx=16)
        ctk.CTkButton(c, text="Apply", fg_color=ACCENT, command=self._apply_res).pack(anchor="w", padx=16, pady=(6, 14))

        c = Card(p, "Stretched 4:3 presets",
                 "Sets the resolution with Stretch scaling. If you get black bars, also set GPU scaling to "
                 "full-screen in the NVIDIA / AMD panel.")
        c.pack(fill="x", pady=6, padx=6)
        self.stretch_box = ctk.CTkFrame(c, fg_color="transparent")
        self.stretch_box.pack(fill="x", padx=12, pady=(4, 12))

        c = Card(p, "HDR")
        c.pack(fill="x", pady=6, padx=6)
        self.hdr_switch = ctk.CTkSwitch(c, text="HDR on this display", command=self._toggle_hdr, progress_color=ACCENT)
        self.hdr_switch.pack(anchor="w", padx=16, pady=12)
        ctk.CTkLabel(p, text="Changes are temporary until you press Keep. Custom resolutions you create in the NVIDIA "
                             "panel show up in the list.", text_color=MUTED, wraplength=640, justify="left").pack(
            anchor="w", padx=12, pady=8)

    def _display(self):
        label = self.disp_menu.get()
        for d in self.displays:
            if d[1] == label:
                return d[0]
        return self.displays[0][0] if self.displays else None

    def _load_display(self):
        dev = self._display()
        if not dev:
            return
        self.modes = W.list_modes(dev)
        cur = W.current_mode(dev)
        keys = sorted(self.modes, key=lambda k: (-k[0] * k[1], -k[0]))
        self.res_menu.configure(values=[f"{w} × {h}" for w, h in keys] or ["…"])
        if cur:
            self.res_menu.set(f"{cur[0]} × {cur[1]}")
            self._res_picked(self.res_menu.get())
            self.hz_menu.set(f"{cur[2]} Hz")
            self.scale_menu.set({v: k for k, v in W.SCALING.items()}.get(cur[3], "Default"))
            self.cur_lbl.configure(text=f"Now: {cur[0]} × {cur[1]} @ {cur[2]} Hz")
        for w in self.stretch_box.winfo_children():
            w.destroy()
        presets = [(1440, 1080), (1280, 1024), (1280, 960), (1154, 864), (1080, 1080), (1024, 768), (800, 600)]
        native = keys[0] if keys else None
        col = 0
        for w, h in presets:
            if (w, h) in self.modes:
                ctk.CTkButton(self.stretch_box, text=f"{w}×{h}", width=100, fg_color="#2a2f3d", hover_color="#343a4b",
                              command=lambda w=w, h=h: self._set_res(w, h, max(self.modes[(w, h)]), "Stretch")).grid(
                    row=0, column=col, padx=4, pady=4)
                col += 1
        if native:
            ctk.CTkButton(self.stretch_box, text=f"Back to native ({native[0]}×{native[1]})", fg_color="#3a2a35",
                          hover_color="#4a3343",
                          command=lambda: self._set_res(native[0], native[1], max(self.modes[native]), "Default")).grid(
                row=1, column=0, columnspan=4, padx=4, pady=6, sticky="w")
        if col == 0:
            ctk.CTkLabel(self.stretch_box, text="Your display doesn't list any 4:3 modes. Add one as a custom "
                                                "resolution in the NVIDIA / AMD panel.", text_color=MUTED).grid(row=0, column=0)
        sup, on = W.hdr_state(dev)
        self.hdr_switch.configure(state="normal" if sup else "disabled",
                                  text="HDR on this display" if sup else "HDR (not supported on this display)")
        self.hdr_switch.select() if on else self.hdr_switch.deselect()

    def _res_picked(self, label):
        try:
            w, h = (int(x) for x in label.split(" × "))
        except ValueError:
            return
        hz = [f"{z} Hz" for z in self.modes.get((w, h), [])][::-1]
        self.hz_menu.configure(values=hz or ["…"])
        if hz:
            self.hz_menu.set(hz[0])

    def _apply_res(self):
        try:
            w, h = (int(x) for x in self.res_menu.get().split(" × "))
            hz = int(self.hz_menu.get().split()[0])
        except ValueError:
            return
        self._set_res(w, h, hz, self.scale_menu.get())

    def _set_res(self, w, h, hz, scaling):
        dev = self._display()
        if not dev:
            return
        err = W.set_mode(dev, w, h, hz, scaling, permanent=False)
        if err:
            self.status(f"Couldn't switch to {w}×{h}: {err}")
            return
        self._confirm_res(dev, w, h, hz, scaling)

    def _confirm_res(self, dev, w, h, hz, scaling):
        win = ctk.CTkToplevel(self)
        win.title("Keep this resolution?")
        apply_icon(win)
        win.geometry("380x150")
        win.attributes("-topmost", True)
        lbl = ctk.CTkLabel(win, text="", font=ctk.CTkFont(size=14))
        lbl.pack(pady=(22, 12))
        state = {"left": 15, "done": False}

        def finish(keep):
            if state["done"]:
                return
            state["done"] = True
            if keep:
                W.set_mode(dev, w, h, hz, scaling, permanent=True)
                self.status(f"Resolution set to {w}×{h} @ {hz} Hz ({scaling}).")
            else:
                W.restore_saved_mode(dev)
                self.status("Resolution reverted.")
            win.destroy()
            self.after(500, self._load_display)

        def tick():
            if state["done"]:
                return
            lbl.configure(text=f"Reverting in {state['left']} s")
            state["left"] -= 1
            if state["left"] < 0:
                finish(False)
            else:
                win.after(1000, tick)

        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack()
        ctk.CTkButton(row, text="Keep", fg_color=ACCENT, width=120, command=lambda: finish(True)).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Revert", width=120, fg_color="#3a2a35", command=lambda: finish(False)).pack(side="left", padx=6)
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        tick()

    def _toggle_hdr(self):
        err = W.set_hdr(self._display(), bool(self.hdr_switch.get()))
        self.status(err or ("HDR on" if self.hdr_switch.get() else "HDR off"))
        self.after(1500, self._load_display)

    # ---------------- games / per-game profiles
    def _page_games(self, p):
        c = Card(p, "Per-game looks",
                 "Each game gets its own saved colours. Spectra switches to them when the game starts and back to "
                 "Desktop when it closes.")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=8)
        self.auto_sw = ctk.CTkSwitch(r, text="Switch automatically", command=self._auto_changed, progress_color=ACCENT)
        self.auto_sw.pack(side="left")
        self.auto_sw.select() if self.s.auto_switch else self.auto_sw.deselect()
        self.mode_menu = ctk.CTkOptionMenu(r, values=["When the game is running", "When the game is focused"],
                                           command=self._mode_changed, width=230)
        self.mode_menu.set(self.s.switch_mode)
        self.mode_menu.pack(side="right")

        c = Card(p, "Add a game")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(8, 4))
        self.known_menu = ctk.CTkOptionMenu(r, values=list(KNOWN_GAMES), width=220)
        self.known_menu.pack(side="left")
        ctk.CTkButton(r, text="Add", width=80, fg_color=ACCENT, command=self._add_known).pack(side="left", padx=8)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=4)
        self.running_menu = ctk.CTkOptionMenu(r, values=["(click Refresh)"], width=220)
        self.running_menu.pack(side="left")
        ctk.CTkButton(r, text="Refresh", width=80, fg_color="#2a2f3d", command=self._refresh_running).pack(side="left", padx=8)
        ctk.CTkButton(r, text="Add running app", width=130, fg_color=ACCENT, command=self._add_running).pack(side="left")
        ctk.CTkButton(c, text="Browse for a game .exe…", fg_color="#2a2f3d", command=self._add_browse).pack(
            anchor="w", padx=16, pady=(4, 14))

        self.prof_card = Card(p, "Your games")
        self.prof_card.pack(fill="x", pady=6, padx=6)
        self.prof_list = ctk.CTkFrame(self.prof_card, fg_color="transparent")
        self.prof_list.pack(fill="x", padx=8, pady=(4, 12))
        self._render_profiles()

    def _auto_changed(self):
        self.s.auto_switch = bool(self.auto_sw.get())
        self.save_soon()

    def _mode_changed(self, v):
        self.s.switch_mode = v
        self.save_soon()

    def _add_profile(self, exe, look=None):
        exe = os.path.basename(exe).lower()
        if not exe.endswith(".exe"):
            self.status("Pick a .exe file")
            return
        self.s.profiles.setdefault(exe, (look or self.look).copy())
        self._render_profiles()
        self._refresh_target_menu()
        self.set_target(exe, manual=True)
        self.status(f"Added {self._game_name(exe)}. You're editing its look now.")

    def _add_known(self):
        exe, look = KNOWN_GAMES[self.known_menu.get()]
        self._add_profile(exe, look)

    def _refresh_running(self):
        names = set()
        if psutil:
            skip = {"svchost.exe", "explorer.exe", "system", "registry", "conhost.exe", "python.exe", "pythonw.exe"}
            for pr in psutil.process_iter(["name"]):
                n = (pr.info.get("name") or "").lower()
                if n.endswith(".exe") and n not in skip:
                    names.add(n)
        vals = sorted(names) or ["(nothing found)"]
        self.running_menu.configure(values=vals)
        self.running_menu.set(vals[0])

    def _add_running(self):
        v = self.running_menu.get()
        if v.endswith(".exe"):
            self._add_profile(v)

    def _add_browse(self):
        path = filedialog.askopenfilename(title="Pick the game's .exe", filetypes=[("Programs", "*.exe")])
        if path:
            self._add_profile(path)

    def _render_profiles(self):
        for w in self.prof_list.winfo_children():
            w.destroy()
        if not self.s.profiles:
            ctk.CTkLabel(self.prof_list, text="No games yet.", text_color=MUTED).pack(anchor="w", padx=8)
            return
        for exe, look in self.s.profiles.items():
            r = ctk.CTkFrame(self.prof_list, fg_color=("#e3e5ec", "#1e2230"), corner_radius=10)
            r.pack(fill="x", pady=3)
            ctk.CTkLabel(r, text=self._game_name(exe), font=ctk.CTkFont(weight="bold")).pack(side="left", padx=12, pady=8)
            ctk.CTkLabel(r, text=f"{exe}  ·  sat {look.saturation}%  ·  vib {look.vibrance}%", text_color=MUTED).pack(side="left")
            ctk.CTkButton(r, text="Delete", width=70, fg_color="#3a2a35", hover_color="#4a3343",
                          command=lambda e=exe: self._del_profile(e)).pack(side="right", padx=6)
            ctk.CTkButton(r, text="Edit", width=70, fg_color=ACCENT,
                          command=lambda e=exe: (self.set_target(e, manual=True), self.show("Colour"))).pack(side="right")

    def _del_profile(self, exe):
        self.s.profiles.pop(exe, None)
        if self.target == exe:
            self.set_target(DESKTOP)
        self._render_profiles()
        self._refresh_target_menu()
        self.save_soon()

    def _tick_profiles(self):
        try:
            if self.s.auto_switch and self.s.profiles and psutil:
                want = DESKTOP
                if self.s.switch_mode.endswith("focused"):
                    pid = W.foreground_pid()
                    if pid == os.getpid():
                        want = self._auto_last  # adjusting things in Spectra: keep what's live
                    else:
                        try:
                            n = psutil.Process(pid).name().lower()
                            want = n if n in self.s.profiles else DESKTOP
                        except (psutil.Error, ValueError):
                            pass
                else:
                    running = {(pr.info.get("name") or "").lower() for pr in psutil.process_iter(["name"])}
                    for exe in self.s.profiles:
                        if exe in running:
                            want = exe
                            break
                if want != self._auto_last:      # a game started / stopped / got focus
                    self._auto_last = want
                    self.manual_target = False   # so a hand-picked look stops pinning
                if not self.manual_target and want != self.target:
                    self.set_target(want)
                    self.status(f"Switched to {self._target_label(want)}")
        finally:
            self.after(1000, self._tick_profiles)

    # ---------------- looks library
    def _page_looks(self, p):
        c = Card(p, "Scene presets", "Click to load into the selected look.")
        c.pack(fill="x", pady=6, padx=6)
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(fill="x", padx=12, pady=(4, 12))
        for i, (name, look) in enumerate(SCENE_PRESETS.items()):
            ctk.CTkButton(g, text=name, fg_color="#2a2f3d", hover_color="#343a4b",
                          command=lambda n=name, l=look: self.use_look(l, n)).grid(row=i // 4, column=i % 4, padx=4, pady=4, sticky="ew")
            g.columnconfigure(i % 4, weight=1)

        c = Card(p, "My looks", "Save the current look, reuse it anywhere, or share it as a code.")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=8)
        self.look_name = ctk.CTkEntry(r, placeholder_text="Name this look", width=240)
        self.look_name.pack(side="left")
        ctk.CTkButton(r, text="Save current look", fg_color=ACCENT, command=self._save_look).pack(side="left", padx=8)
        self.mylooks = ctk.CTkFrame(c, fg_color="transparent")
        self.mylooks.pack(fill="x", padx=8, pady=(0, 10))

        c = Card(p, "Import a preset code")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(8, 14))
        self.code_in = ctk.CTkEntry(r, placeholder_text="SPX1.…")
        self.code_in.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(r, text="Import", width=90, fg_color=ACCENT, command=self._import_code).pack(side="left", padx=8)
        ctk.CTkButton(c, text="Copy code for the current look", fg_color="#2a2f3d",
                      command=lambda: self._copy(encode_look(self.look, self._target_label(self.target)))).pack(
            anchor="w", padx=16, pady=(0, 14))
        self._render_looks()

    def use_look(self, look: Look, name: str):
        for f in fields(Look):
            setattr(self.look, f.name, getattr(look, f.name))
        for r in self.rows:
            r.refresh()
        self.apply_now()
        self.status(f"Loaded “{name}” into {self._target_label(self.target)}")

    def _save_look(self):
        name = self.look_name.get().strip() or f"Look {len(self.s.my_looks) + 1}"
        self.s.my_looks[name] = self.look.copy()
        self.look_name.delete(0, "end")
        self._render_looks()
        self.save_soon()
        self.status(f"Saved “{name}”")

    def _render_looks(self):
        for w in self.mylooks.winfo_children():
            w.destroy()
        if not self.s.my_looks:
            ctk.CTkLabel(self.mylooks, text="Nothing saved yet.", text_color=MUTED).pack(anchor="w", padx=8)
        for name, look in self.s.my_looks.items():
            r = ctk.CTkFrame(self.mylooks, fg_color=("#e3e5ec", "#1e2230"), corner_radius=10)
            r.pack(fill="x", pady=3)
            ctk.CTkLabel(r, text=name, font=ctk.CTkFont(weight="bold")).pack(side="left", padx=12, pady=8)
            ctk.CTkButton(r, text="Delete", width=70, fg_color="#3a2a35", hover_color="#4a3343",
                          command=lambda n=name: self._del_look(n)).pack(side="right", padx=6)
            ctk.CTkButton(r, text="Copy code", width=90, fg_color="#2a2f3d",
                          command=lambda n=name, l=look: self._copy(encode_look(l, n))).pack(side="right")
            ctk.CTkButton(r, text="Use", width=70, fg_color=ACCENT,
                          command=lambda n=name, l=look: self.use_look(l, n)).pack(side="right", padx=6)

    def _del_look(self, name):
        self.s.my_looks.pop(name, None)
        self._render_looks()
        self.save_soon()

    def _import_code(self):
        try:
            name, look = decode_look(self.code_in.get())
        except ValueError as exc:
            self.status(str(exc))
            return
        base, n = name, 2
        while name in self.s.my_looks:
            name = f"{base} ({n})"
            n += 1
        self.s.my_looks[name] = look
        self.code_in.delete(0, "end")
        self._render_looks()
        self.save_soon()
        self.status(f"Imported “{name}”. Press Use to apply it.")

    def _copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status("Code copied to clipboard")

    # ---------------- crosshair
    def _page_crosshair(self, p):
        x = lambda: self.s.crosshair
        c = Card(p, "Crosshair overlay", "Drawn on your screen in a click-through window. Off until you turn it on.")
        c.pack(fill="x", pady=6, padx=6)
        top = ctk.CTkFrame(c, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=8)
        self.xh_sw = ctk.CTkSwitch(top, text="Show crosshair", command=self._xh_toggle, progress_color=ACCENT)
        self.xh_sw.pack(side="left")
        self.xh_sw.select() if self.s.crosshair.enabled else self.xh_sw.deselect()
        self.xh_style = ctk.CTkOptionMenu(top, values=STYLES, command=self._xh_style, width=150)
        self.xh_style.set(self.s.crosshair.style)
        self.xh_style.pack(side="right")

        body = ctk.CTkFrame(c, fg_color="transparent")
        body.pack(fill="x", pady=(0, 10))
        body.columnconfigure(0, weight=1)
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="ew")
        upd = self._xh_update
        for label, attr, lo, hi in [("Length", "size", 0, 40), ("Thickness", "thickness", 1, 10), ("Gap", "gap", 0, 30),
                                    ("Opacity", "opacity", 10, 100), ("Offset X", "offset_x", -100, 100),
                                    ("Offset Y", "offset_y", -100, 100)]:
            SliderRow(left, self, label, x, attr, lo, hi, on_change=upd).pack(fill="x")
        self.xh_prev = tk.Canvas(body, width=140, height=140, bg="#2b3040", highlightthickness=0)
        self.xh_prev.grid(row=0, column=1, padx=16)

        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(0, 14))
        self.xh_color = ctk.CTkButton(r, text="Colour", width=100, command=self._xh_pick_color)
        self.xh_color.pack(side="left")
        self.xh_outline = ctk.CTkCheckBox(r, text="Black outline", command=self._xh_outline, fg_color=ACCENT)
        self.xh_outline.pack(side="left", padx=12)
        self.xh_outline.select() if self.s.crosshair.outline else self.xh_outline.deselect()
        ctk.CTkLabel(r, text="Toggle key").pack(side="left", padx=(20, 6))
        KeyBindButton(r, self, x, "toggle_key").pack(side="left")
        self._xh_update()

    def _xh_update(self):
        cfg = self.s.crosshair
        self.xh_color.configure(fg_color=cfg.color, text_color="#000000" if _light(cfg.color) else "#ffffff")
        CrosshairOverlay.draw(self.xh_prev, cfg, 70)
        self.overlay.update(cfg)
        self._snapshot["crosshair"] = cfg.enabled
        self.save_soon()

    def _xh_toggle(self):
        self.s.crosshair.enabled = bool(self.xh_sw.get())
        self._xh_update()

    def _xh_style(self, v):
        self.s.crosshair.style = v
        self._xh_update()

    def _xh_outline(self):
        self.s.crosshair.outline = bool(self.xh_outline.get())
        self._xh_update()

    def _xh_pick_color(self):
        col = colorchooser.askcolor(color=self.s.crosshair.color, title="Crosshair colour")[1]
        if col:
            self.s.crosshair.color = col
            self._xh_update()

    # ---------------- boost & zoom
    def _page_boost_zoom(self, p):
        b = lambda: self.s.boost
        c = Card(p, "Dark Boost", "Hold (or toggle) a key to brighten dark scenes – shadows lift, highlights stay put.")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(r, text="Key").pack(side="left")
        KeyBindButton(r, self, b, "dark_key").pack(side="left", padx=8)
        seg = ctk.CTkSegmentedButton(r, values=["Hold", "Toggle"], selected_color=ACCENT,
                                     command=lambda v: self._set_boost("dark_mode", v))
        seg.set(self.s.boost.dark_mode)
        seg.pack(side="left", padx=12)
        SliderRow(c, self, "Strength", b, "dark_strength", 0, 100, suffix="%", on_change=self._boost_changed).pack(fill="x", pady=(0, 10))

        c = Card(p, "Zoom", "Hold (or toggle) a key to magnify the middle of the screen, 1.5× to 4×.")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(r, text="Key").pack(side="left")
        KeyBindButton(r, self, b, "zoom_key").pack(side="left", padx=8)
        seg = ctk.CTkSegmentedButton(r, values=["Hold", "Toggle"], selected_color=ACCENT,
                                     command=lambda v: self._set_boost("zoom_mode", v))
        seg.set(self.s.boost.zoom_mode)
        seg.pack(side="left", padx=12)
        SliderRow(c, self, "Zoom", b, "zoom_level", 1.5, 4.0, step=0.25, fmt="{:.2f}", suffix="×",
                  on_change=self._boost_changed).pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(p, text="Heads up: some games (Rust, for example) ban brightness / zoom tools. Spectra never touches "
                             "game files or memory, but check a game's rules before using Dark Boost or Zoom in it. "
                             "Esc while binding clears a key.",
                     text_color="#f0b35a", wraplength=640, justify="left").pack(anchor="w", padx=12, pady=8)

    def _set_boost(self, attr, v):
        setattr(self.s.boost, attr, v)
        self.dark_on = self.zoom_on = False
        self.engine.zoom(1.0)
        self.apply_now()

    def _boost_changed(self):
        if self.zoom_on:
            self.engine.zoom(self.s.boost.zoom_level)
        self.apply_now()

    # ---------------- phone
    def _page_phone(self, p):
        c = Card(p, "Phone control",
                 "Change your look from your phone while you play. Works over your home Wi-Fi, and only while the "
                 "Phone window is open. The link carries a private code, so only devices you show it to can connect.")
        c.pack(fill="x", pady=6, padx=6)
        ctk.CTkButton(c, text="Open Phone window", fg_color=ACCENT, command=self.open_phone).pack(anchor="w", padx=16, pady=14)

    def open_phone(self):
        if self.phone_win is not None:
            self.phone_win.lift()
            return
        try:
            self.phone = PhoneServer(self.s.phone_port, lambda: dict(self._snapshot, look=dict(self._snapshot.get("look", {}))))
            self.phone.start()
        except OSError as exc:
            self.status(f"Couldn't start phone control on port {self.s.phone_port}: {exc}")
            self.phone = None
            return
        win = ctk.CTkToplevel(self)
        win.title("Spectra – Phone")
        apply_icon(win)
        win.geometry("380x470")
        win.attributes("-topmost", True)
        self.phone_win = win
        ctk.CTkLabel(win, text="Scan with your phone", font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(18, 6))
        url = self.phone.url
        try:
            import qrcode
            q = qrcode.make(url, border=2)
            img = (q.get_image() if hasattr(q, "get_image") else q._img).convert("RGB").resize((260, 260))
            ctk.CTkLabel(win, text="", image=ctk.CTkImage(img, size=(260, 260))).pack(pady=6)
        except Exception:  # noqa: BLE001
            ctk.CTkLabel(win, text="(install 'qrcode' for a scannable code)", text_color=MUTED).pack(pady=6)
        e = ctk.CTkEntry(win, width=330)
        e.insert(0, url)
        e.pack(pady=6)
        ctk.CTkLabel(win, text="Phone and PC must be on the same Wi-Fi.\nIf Windows asks about the firewall, allow "
                               "Private networks.\nClose this window to stop phone control.",
                     text_color=MUTED, justify="center").pack(pady=8)
        win.protocol("WM_DELETE_WINDOW", self.close_phone)

    def close_phone(self):
        if self.phone:
            threading.Thread(target=self.phone.stop, daemon=True).start()
            self.phone = None
        if self.phone_win is not None:
            self.phone_win.destroy()
            self.phone_win = None

    def _handle_phone(self, data: dict):
        for k, v in data.items():
            if k in LOOK_INT or k in ("gamma",):
                try:
                    setattr(self.look, k, float(v) if k == "gamma" else int(round(float(v))))
                except (TypeError, ValueError):
                    pass
            elif k == "scene" and v in SCENE_PRESETS:
                self.use_look(SCENE_PRESETS[v], v)
            elif k == "reset":
                self.use_look(Look(), "default")
            elif k == "crosshair":
                self.s.crosshair.enabled = not self.s.crosshair.enabled
                self.xh_sw.select() if self.s.crosshair.enabled else self.xh_sw.deselect()
                self._xh_update()
        for r in self.rows:
            r.refresh()
        self.apply_now()

    # ---------------- settings
    def _page_settings(self, p):
        about = ctk.CTkFrame(p, fg_color=CARD, corner_radius=14)
        about.pack(fill="x", pady=6, padx=6)
        self._img_about = ctk.CTkImage(Image.open(asset("logo_256.png")), size=(64, 64))
        ctk.CTkLabel(about, text="", image=self._img_about).pack(side="left", padx=16, pady=16)
        txt = ctk.CTkFrame(about, fg_color="transparent")
        txt.pack(side="left", fill="x")
        from . import __version__
        ctk.CTkLabel(txt, text=f"Spectra {__version__}", font=ctk.CTkFont(size=18, weight="bold"), anchor="w").pack(anchor="w")
        ctk.CTkLabel(txt, text="made by TM", text_color="#B39DFF", font=ctk.CTkFont(size=13, weight="bold"), anchor="w").pack(anchor="w")
        ctk.CTkLabel(txt, text="Free screen colour tool for games.", text_color=MUTED, anchor="w").pack(anchor="w")
        c = Card(p, "Startup")
        c.pack(fill="x", pady=6, padx=6)
        self.auto_start = ctk.CTkSwitch(c, text="Start Spectra with Windows", command=self._autostart, progress_color=ACCENT)
        self.auto_start.pack(anchor="w", padx=16, pady=(10, 4))
        self.auto_start.select() if self.s.start_with_windows else self.auto_start.deselect()
        self.start_min = ctk.CTkSwitch(c, text="Start hidden (in the tray)", progress_color=ACCENT,
                                       command=lambda: (setattr(self.s, "start_minimized", bool(self.start_min.get())), self.save_soon()))
        self.start_min.pack(anchor="w", padx=16, pady=(4, 12))
        self.start_min.select() if self.s.start_minimized else self.start_min.deselect()

        c = Card(p, "Safety",
                 "Closing Spectra (Quit from the tray) always puts your screen back to normal. "
                 "Ctrl + Shift + End resets everything instantly, even mid-game.")
        c.pack(fill="x", pady=6, padx=6)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(6, 14))
        ctk.CTkButton(r, text="Reset screen now", fg_color="#3a2a35", hover_color="#4a3343", command=self.panic).pack(side="left")
        ctk.CTkButton(r, text="Open settings folder", fg_color="#2a2f3d",
                      command=lambda: os.startfile(settings_dir()) if hasattr(os, "startfile") else None).pack(side="left", padx=8)

        c = Card(p, "Known limits",
                 "• Colour can't draw over exclusive fullscreen – use borderless.\n"
                 "• One saturation for all screens (Windows' colour layer is global).\n"
                 "• No in-game filters or sharpening – Spectra only changes what your monitor shows.\n"
                 "• Creating brand-new custom resolutions is done in the NVIDIA / AMD panel.")
        c.pack(fill="x", pady=6, padx=6)
        ctk.CTkLabel(c, text="").pack()

    def _autostart(self):
        self.s.start_with_windows = bool(self.auto_start.get())
        try:
            W.set_autostart(self.s.start_with_windows, W.launch_command())
        except OSError as exc:
            self.status(f"Couldn't change startup: {exc}")
        self.save_soon()

    # ----------------------------------------------------------- hotkeys
    def _edge(self, name, vk):
        down = W.key_down(vk)
        prev = self._keys_prev.get(name, False)
        self._keys_prev[name] = down
        return down, down and not prev

    def _tick_keys(self):
        try:
            if not self.binding:
                b = self.s.boost
                # Dark Boost
                if b.dark_key:
                    down, pressed = self._edge("dark", b.dark_key)
                    new = down if b.dark_mode == "Hold" else (not self.dark_on if pressed else self.dark_on)
                    if new != self.dark_on:
                        self.dark_on = new
                        self._apply()
                # Zoom
                if b.zoom_key:
                    down, pressed = self._edge("zoom", b.zoom_key)
                    new = down if b.zoom_mode == "Hold" else (not self.zoom_on if pressed else self.zoom_on)
                    if new != self.zoom_on:
                        self.zoom_on = new
                        self.engine.zoom(b.zoom_level if new else 1.0)
                # Crosshair toggle
                if self.s.crosshair.toggle_key:
                    _d, pressed = self._edge("xh", self.s.crosshair.toggle_key)
                    if pressed:
                        self.s.crosshair.enabled = not self.s.crosshair.enabled
                        self.xh_sw.select() if self.s.crosshair.enabled else self.xh_sw.deselect()
                        self._xh_update()
                # Panic: Ctrl + Shift + End
                _d, pressed = self._edge("panic", 0x23)
                if pressed and W.key_down(0x11) and W.key_down(0x10):
                    self.panic()
        finally:
            self.after(15, self._tick_keys)

    def panic(self):
        self.dark_on = self.zoom_on = False
        self.engine.zoom(1.0)
        self.s.crosshair.enabled = False
        self.xh_sw.deselect()
        self._xh_update()
        self.use_look(Look(), "default")
        self.status("Everything reset to normal.")

    # ----------------------------------------------------------- tray + queues
    def _setup_tray(self):
        try:
            import pystray
        except ImportError:
            return
        img = Image.open(asset("logo_256.png"))
        q = self.tray_q
        menu = pystray.Menu(
            pystray.MenuItem("Open Spectra", lambda: q.put("show"), default=True),
            pystray.MenuItem("Reset screen", lambda: q.put("panic")),
            pystray.MenuItem("Quit", lambda: q.put("quit")),
        )
        try:
            tray = pystray.Icon("Spectra", img, "Spectra · made by TM", menu)
            tray.run_detached()
            self.tray = tray
        except Exception:  # noqa: BLE001  (no tray available -> closing the window quits)
            self.tray = None

    def _drain_queues(self):
        try:
            while True:
                cmd = self.tray_q.get_nowait()
                if cmd == "show":
                    self.deiconify()
                    self.lift()
                    self.focus_force()
                elif cmd == "panic":
                    self.panic()
                elif cmd == "quit":
                    self.quit_app()
                    return
        except queue.Empty:
            pass
        if self.phone:
            try:
                while True:
                    self._handle_phone(self.phone.inbox.get_nowait())
            except queue.Empty:
                pass
        self.after(50, self._drain_queues)

    def on_close(self):
        if self.tray:
            self.withdraw()
            self.status("Still running in the tray.")
        else:
            self.quit_app()

    def quit_app(self):
        self.close_phone()
        self.overlay.hide()
        try:
            self.s.save()
        except OSError:
            pass
        self.engine.shutdown()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        self.destroy()


def _light(hexcol: str) -> bool:
    try:
        r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return False
    return 0.299 * r + 0.587 * g + 0.114 * b > 150


def main():
    W.enable_dpi_awareness()
    set_app_id()
    if not W.single_instance():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Spectra is already running – check the tray.", "Spectra", 0x40)
        except Exception:  # noqa: BLE001
            print("Spectra is already running.")
        return
    app = SpectraApp(start_minimized="--minimized" in sys.argv)
    import atexit
    atexit.register(lambda: app.engine.shutdown())
    app.mainloop()
