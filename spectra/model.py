"""Settings, looks, scene presets, preset codes and saving to disk."""
from __future__ import annotations

import base64
import json
import os
import zlib
from dataclasses import asdict, dataclass, field, fields

APP_NAME = "Spectra"
CODE_PREFIX = "SPX1."


def settings_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _load_into(cls, data: dict):
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in (data or {}).items() if k in names})


@dataclass
class Look:
    """Everything that can differ per game."""
    saturation: int = 100      # 0..300   (100 = unchanged)
    vibrance: int = 50         # 50..350  (50 = unchanged, 100 = NVIDIA max)
    brightness: int = 0        # -50..50
    contrast: int = 100        # 50..150
    gamma: float = 1.0         # 0.5..2.0 (gamma ramp)
    temperature: int = 6500    # 3000..10000 K
    hue: int = 0               # -180..180
    red: int = 100             # 0..200
    green: int = 100
    blue: int = 100

    def copy(self) -> "Look":
        return Look(**asdict(self))

    @staticmethod
    def load(d) -> "Look":
        return _load_into(Look, d)


@dataclass
class Comfort:
    """Eye care + colour vision aids (global, not per game)."""
    warmth: int = 0            # 0..100
    dim: int = 0               # 0..80
    softness: int = 0          # 0..100
    vision_aid: int = 0        # index into color.VISION_AIDS
    vision_strength: int = 100


@dataclass
class Crosshair:
    enabled: bool = False
    style: str = "Cross + dot"  # Cross, Cross + dot, Dot, Circle, Circle + dot, T-shape
    size: int = 8
    thickness: int = 2
    gap: int = 4
    color: str = "#00FF6A"
    outline: bool = True
    opacity: int = 100
    offset_x: int = 0
    offset_y: int = 0
    toggle_key: int = 0        # virtual-key code, 0 = not set


@dataclass
class Boost:
    dark_key: int = 0
    dark_mode: str = "Hold"    # Hold / Toggle
    dark_strength: int = 60    # 0..100
    zoom_key: int = 0
    zoom_mode: str = "Hold"
    zoom_level: float = 2.0    # 1.5..4.0


@dataclass
class AppSettings:
    desktop: Look = field(default_factory=Look)
    comfort: Comfort = field(default_factory=Comfort)
    crosshair: Crosshair = field(default_factory=Crosshair)
    boost: Boost = field(default_factory=Boost)
    profiles: dict = field(default_factory=dict)   # exe (lower) -> Look
    auto_switch: bool = True
    switch_mode: str = "When the game is running"  # or "When the game is focused"
    my_looks: dict = field(default_factory=dict)   # name -> Look
    start_with_windows: bool = False
    start_minimized: bool = False
    phone_port: int = 8765

    # ------------------------------------------------------------ persistence
    @property
    def path(self) -> str:
        return os.path.join(settings_dir(), "settings.json")

    def save(self) -> None:
        d = asdict(self)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2)
        os.replace(tmp, self.path)

    @classmethod
    def load(cls) -> "AppSettings":
        s = cls()
        try:
            with open(s.path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return s
        s.desktop = Look.load(d.get("desktop"))
        s.comfort = _load_into(Comfort, d.get("comfort"))
        s.crosshair = _load_into(Crosshair, d.get("crosshair"))
        s.boost = _load_into(Boost, d.get("boost"))
        s.profiles = {k.lower(): Look.load(v) for k, v in (d.get("profiles") or {}).items()}
        s.my_looks = {k: Look.load(v) for k, v in (d.get("my_looks") or {}).items()}
        for key in ("auto_switch", "switch_mode", "start_with_windows", "start_minimized", "phone_port"):
            if key in d:
                setattr(s, key, d[key])
        return s


# ---------------------------------------------------------------- preset codes

def encode_look(look: Look, name: str = "") -> str:
    payload = {"n": name, **asdict(look)}
    raw = zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 9)
    return CODE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_look(code: str):
    """Returns (name, Look). Raises ValueError on a bad code."""
    code = code.strip()
    if not code.startswith(CODE_PREFIX):
        raise ValueError("That isn't a Spectra preset code (should start with SPX1.)")
    body = code[len(CODE_PREFIX):]
    body += "=" * (-len(body) % 4)
    try:
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(body)))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("The code is damaged or incomplete") from exc
    return data.pop("n", "") or "Imported look", Look.load(data)


# ---------------------------------------------------------------- built-in scene presets
SCENE_PRESETS = {
    "Dark rooms": Look(saturation=140, vibrance=80, brightness=6, contrast=96, gamma=1.35),
    "Treelines": Look(saturation=165, vibrance=90, contrast=112, hue=-6, red=108, green=94, blue=100),
    "Night maps": Look(saturation=130, vibrance=75, brightness=8, contrast=92, gamma=1.5, temperature=7200),
    "Snow glare": Look(saturation=150, vibrance=80, brightness=-8, contrast=118, gamma=0.85, temperature=6000),
    "Smoke and dust": Look(saturation=175, vibrance=95, contrast=124, gamma=1.1, temperature=6800),
    "Long range": Look(saturation=190, vibrance=100, contrast=115, gamma=1.05),
    "Bright sky": Look(saturation=145, vibrance=80, brightness=-5, contrast=110, gamma=0.9, temperature=6200),
}

# Quick-add games for per-game profiles, with a sensible starting look.
KNOWN_GAMES = {
    "Fortnite": ("FortniteClient-Win64-Shipping.exe", Look(saturation=200, vibrance=100, contrast=105)),
    "Valorant": ("VALORANT-Win64-Shipping.exe", Look(saturation=180, vibrance=100, contrast=108)),
    "Counter-Strike 2": ("cs2.exe", Look(saturation=160, vibrance=90, contrast=106, gamma=1.1)),
    "Apex Legends": ("r5apex.exe", Look(saturation=170, vibrance=95, contrast=110, gamma=1.1)),
    "Rust": ("RustClient.exe", Look(saturation=150, vibrance=85, gamma=1.3, brightness=4)),
    "Call of Duty": ("cod.exe", Look(saturation=165, vibrance=90, contrast=108, gamma=1.15)),
    "Overwatch 2": ("Overwatch.exe", Look(saturation=150, vibrance=85, contrast=104)),
    "Rainbow Six Siege": ("RainbowSix.exe", Look(saturation=170, vibrance=95, gamma=1.2, contrast=108)),
    "PUBG": ("TslGame.exe", Look(saturation=160, vibrance=90, gamma=1.1, contrast=110)),
    "Marvel Rivals": ("Marvel-Win64-Shipping.exe", Look(saturation=150, vibrance=85, contrast=104)),
}
