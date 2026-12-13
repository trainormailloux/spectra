"""Colour math + the engine that applies it to the screen.

Everything is built as 4x4 affine matrices in column-vector form
(out = A @ [r, g, b, 1]) and only converted to the Windows Magnification
5x5 row-vector layout at the very end.
"""
from __future__ import annotations

import math

from . import winapi as W
from .model import Comfort, Look

LUMA = (0.2126, 0.7152, 0.0722)  # Rec.709 weights

Mat = list  # 4x4 list of lists


def identity() -> Mat:
    return [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def mul(a: Mat, b: Mat) -> Mat:
    """a @ b  (apply b first, then a)."""
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def chain(*mats: Mat) -> Mat:
    """Compose in the order given: chain(A, B, C) applies A, then B, then C."""
    out = identity()
    for m in mats:
        out = mul(m, out)
    return out


def from3(m3, offset=(0.0, 0.0, 0.0)) -> Mat:
    return [
        [m3[0][0], m3[0][1], m3[0][2], offset[0]],
        [m3[1][0], m3[1][1], m3[1][2], offset[1]],
        [m3[2][0], m3[2][1], m3[2][2], offset[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


# ---------------------------------------------------------------- building blocks

def saturation(s: float) -> Mat:
    """s = 1.0 means no change, 0 = greyscale, 3.0 = 300 %."""
    r, g, b = LUMA
    k = 1.0 - s
    return from3([
        [r * k + s, g * k, b * k],
        [r * k, g * k + s, b * k],
        [r * k, g * k, b * k + s],
    ])


def gains(r: float, g: float, b: float) -> Mat:
    return from3([[r, 0, 0], [0, g, 0], [0, 0, b]])


def brightness(offset: float) -> Mat:
    """offset in -1..1 added to every channel."""
    return from3([[1, 0, 0], [0, 1, 0], [0, 0, 1]], (offset, offset, offset))


def contrast(c: float) -> Mat:
    """c = 1.0 no change; pivots around mid grey."""
    o = 0.5 * (1.0 - c)
    return from3([[c, 0, 0], [0, c, 0], [0, 0, c]], (o, o, o))


def hue_rotate(deg: float) -> Mat:
    """Luminance-preserving hue rotation (same maths as CSS hue-rotate)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return from3([
        [0.213 + c * 0.787 - s * 0.213, 0.715 - c * 0.715 - s * 0.715, 0.072 - c * 0.072 + s * 0.928],
        [0.213 - c * 0.213 + s * 0.143, 0.715 + c * 0.285 + s * 0.140, 0.072 - c * 0.072 - s * 0.283],
        [0.213 - c * 0.213 - s * 0.787, 0.715 - c * 0.715 + s * 0.715, 0.072 + c * 0.928 + s * 0.072],
    ])


def _kelvin_rgb(k: float):
    t = k / 100.0
    if t <= 66:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * ((t - 60) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60) ** -0.0755148492)
    if t >= 66:
        b = 255.0
    elif t <= 19:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10) - 305.0447927307
    clamp = lambda v: max(0.0, min(255.0, v)) / 255.0
    return clamp(r), clamp(g), clamp(b)


_REF = _kelvin_rgb(6500)


def temperature(kelvin: float) -> Mat:
    """6500 K = no change. Lower = warmer, higher = cooler."""
    r, g, b = _kelvin_rgb(kelvin)
    rr, rg, rb = r / _REF[0], g / _REF[1], b / _REF[2]
    m = max(rr, rg, rb)  # never push a channel above 1 -> no clipping
    return gains(rr / m, rg / m, rb / m)


# ---------------------------------------------------------------- colour vision aids
# Machado et al. 2009, severity 1.0
_SIM = {
    "protanopia": [[0.152286, 1.052583, -0.204868],
                   [0.114503, 0.786281, 0.099216],
                   [-0.003882, -0.048116, 1.051998]],
    "deuteranopia": [[0.367322, 0.860646, -0.227968],
                     [0.280085, 0.672501, 0.047413],
                     [-0.011820, 0.042940, 0.968881]],
    "tritanopia": [[1.255528, -0.076749, -0.178779],
                   [-0.078411, 0.930809, 0.147602],
                   [0.004733, 0.691367, 0.303900]],
}
# Where the "lost" colour difference gets shifted to (daltonisation)
_SHIFT = {
    "protanopia": [[0, 0, 0], [0.7, 1, 0], [0.7, 0, 1]],
    "deuteranopia": [[0, 0, 0], [0.7, 1, 0], [0.7, 0, 1]],
    "tritanopia": [[1, 0, 0.7], [0, 1, 0.7], [0, 0, 0]],
}

VISION_AIDS = ["Off", "Protanopia (red-weak)", "Deuteranopia (green-weak)", "Tritanopia (blue-weak)"]
_AID_KEY = {1: "protanopia", 2: "deuteranopia", 3: "tritanopia"}


def _m3mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def vision_aid(index: int, strength: float = 1.0) -> Mat:
    key = _AID_KEY.get(index)
    if not key or strength <= 0:
        return identity()
    s = _SIM[key]
    err = [[(1.0 if i == j else 0.0) - s[i][j] for j in range(3)] for i in range(3)]
    corr = _m3mul(_SHIFT[key], err)
    m3 = [[(1.0 if i == j else 0.0) + strength * corr[i][j] for j in range(3)] for i in range(3)]
    return from3(m3)


# ---------------------------------------------------------------- output formats

def to_mag(a: Mat):
    """Convert to the 25-float MAGCOLOREFFECT (row-vector, 5x5)."""
    m = [[0.0] * 5 for _ in range(5)]
    for i in range(3):          # output channel
        for j in range(3):      # input channel
            m[j][i] = float(a[i][j])
        m[4][i] = float(a[i][3])  # offsets live on the last row
    m[3][3] = 1.0
    m[4][4] = 1.0
    return [v for row in m for v in row]


def apply(a: Mat, rgb):
    """Apply a matrix to an (r, g, b) tuple in 0..1 – used for previews & tests."""
    r, g, b = rgb
    return tuple(a[i][0] * r + a[i][1] * g + a[i][2] * b + a[i][3] for i in range(3))


def gamma_ramp(gamma: float = 1.0, dark_boost: float = 0.0):
    """Return 3 x 256 WORD values for SetDeviceGammaRamp.

    gamma > 1 brightens mid-tones. dark_boost 0..1 lifts shadows hard while
    leaving highlights alone (that's what makes enemies in dark corners pop).
    """
    out = []
    for i in range(256):
        x = i / 255.0
        y = x ** (1.0 / max(0.1, gamma))
        if dark_boost > 0:
            y = y ** (1.0 / (1.0 + dark_boost * 1.6))
            lift = dark_boost * 0.05
            y = lift + (1.0 - lift) * y
        out.append(int(round(max(0.0, min(1.0, y)) * 65535)))
    return [out, list(out), list(out)]


# ================================================================ engine
# Turns a Look + eye-care settings into what actually gets sent to Windows.


def build_matrix(look: Look, comfort: Comfort, nvidia: bool, dark_boost: float = 0.0, gamma_ok: bool = True):
    """Return the full 4x4 colour matrix for the Windows colour layer."""
    # Vibrance: 50 = unchanged, 100 = NVIDIA max, up to 350.
    v = look.vibrance
    if nvidia:
        vib_sat = 1.0 + max(0, v - 100) / 250.0          # beyond NVIDIA's own max
    else:
        vib_sat = 1.0 + min(max(v - 50, 0), 50) / 50.0 * 0.4 + max(0, v - 100) / 250.0

    steps = [
        gains(look.red / 100, look.green / 100, look.blue / 100),
        hue_rotate(look.hue),
        saturation(look.saturation / 100 * vib_sat),
        temperature(look.temperature),
        contrast(look.contrast / 100),
        brightness(look.brightness / 100 * 0.5),
    ]
    if dark_boost > 0 and not gamma_ok:
        # Fallback when Windows won't take a strong gamma ramp: lift shadows linearly.
        steps.append(brightness(0.10 * dark_boost))
        steps.append(contrast(1 - 0.08 * dark_boost))
    # Eye care
    if comfort.warmth:
        steps.append(temperature(6500 - comfort.warmth / 100 * 3600))
    if comfort.softness:
        k = comfort.softness / 100
        steps.append(contrast(1 - 0.22 * k))
        steps.append(saturation(1 - 0.18 * k))
    if comfort.dim:
        d = 1 - comfort.dim / 100
        steps.append(gains(d, d, d))
    if comfort.vision_aid:
        steps.append(vision_aid(comfort.vision_aid, comfort.vision_strength / 100))
    return chain(*steps)


class Engine:
    def __init__(self):
        self.mag = W.Magnifier()
        self.gamma = W.GammaControl()
        self.gamma.save_originals()
        self.nv = W.NvVibrance()
        self._last_ramp = None
        self._last_nv = None
        self.dark_boost = 0.0
        self.gamma_ok = True

    @property
    def nvidia(self) -> bool:
        return self.nv.ok

    def apply(self, look: Look, comfort: Comfort) -> None:
        # 1) gamma ramp (gamma + dark boost)
        ramp_key = (round(look.gamma, 3), round(self.dark_boost, 3))
        if ramp_key != self._last_ramp:
            ok = self.gamma.apply(gamma_ramp(look.gamma, self.dark_boost))
            if not ok and self.dark_boost:
                # retry with gamma only so at least that sticks
                self.gamma.apply(gamma_ramp(look.gamma, 0))
            self.gamma_ok = ok
            self._last_ramp = ramp_key
        # 2) NVIDIA digital vibrance
        if self.nv.ok:
            frac = min(max(look.vibrance - 50, 0), 50) / 50.0
            if frac != self._last_nv:
                if frac <= 0:
                    self.nv.restore()   # neutral = whatever the NVIDIA panel had
                else:
                    self.nv.set_fraction(frac)
                self._last_nv = frac
        # 3) colour layer
        m = build_matrix(look, comfort, self.nv.ok, self.dark_boost, self.gamma_ok)
        self.mag.set_color(to_mag(m))

    def zoom(self, level: float) -> None:
        sw, sh = W.screen_size()
        self.mag.set_zoom(level, sw // 2, sh // 2, sw, sh)

    def reset_all(self) -> None:
        self.mag.reset()
        self.gamma.restore()
        self.nv.restore()
        self._last_ramp = self._last_nv = None

    def shutdown(self) -> None:
        try:
            self.reset_all()
        finally:
            self.mag.close()
