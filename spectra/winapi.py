"""Thin ctypes wrappers around the Windows APIs Spectra needs.

* Magnification API  -> whole-screen colour matrix (saturation past 100 %) + zoom
* GDI gamma ramps    -> gamma + Dark Boost
* NVAPI              -> NVIDIA's own Digital Vibrance
* ChangeDisplaySettingsEx / DisplayConfig -> resolution, refresh rate, scaling, HDR
* Key polling, foreground process, autostart

Nothing here reads or writes game memory.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import POINTER, Structure, byref, c_float, c_int, c_uint, c_uint32, c_uint64, c_void_p, sizeof

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    WORD, DWORD, LONG, BOOL = wt.WORD, wt.DWORD, wt.LONG, wt.BOOL
    WCHAR = ctypes.c_wchar
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetForegroundWindow.restype = c_void_p
    user32.GetWindowThreadProcessId.argtypes = [c_void_p, POINTER(DWORD)]
else:  # lets the pure-python parts be imported and tested elsewhere
    WORD, DWORD, LONG, BOOL = ctypes.c_uint16, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32
    WCHAR = ctypes.c_uint16
    user32 = gdi32 = kernel32 = None


# =========================================================== process setup

def enable_dpi_awareness() -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


_mutex = None


def single_instance(name: str = "Local\\SpectraColourApp") -> bool:
    """True if we are the only copy running."""
    global _mutex
    if not IS_WINDOWS:
        return True
    kernel32.CreateMutexW.restype = c_void_p
    _mutex = kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


# =========================================================== Magnification API

class MAGCOLOREFFECT(Structure):
    _fields_ = [("transform", c_float * 25)]


IDENTITY_25 = [1.0 if i % 6 == 0 else 0.0 for i in range(25)]


class Magnifier:
    def __init__(self):
        self.ok = False
        self.error = ""
        if not IS_WINDOWS:
            self.error = "Windows only"
            return
        try:
            self.dll = ctypes.WinDLL("Magnification.dll", use_last_error=True)
            self.dll.MagInitialize.restype = BOOL
            self.dll.MagUninitialize.restype = BOOL
            self.dll.MagSetFullscreenColorEffect.restype = BOOL
            self.dll.MagSetFullscreenColorEffect.argtypes = [POINTER(MAGCOLOREFFECT)]
            self.dll.MagSetFullscreenTransform.restype = BOOL
            self.dll.MagSetFullscreenTransform.argtypes = [c_float, c_int, c_int]
            self.ok = bool(self.dll.MagInitialize())
            if not self.ok:
                self.error = "MagInitialize failed"
        except OSError as exc:
            self.error = str(exc)

    def set_color(self, m25) -> bool:
        if not self.ok:
            return False
        eff = MAGCOLOREFFECT()
        for i, v in enumerate(m25):
            eff.transform[i] = v
        return bool(self.dll.MagSetFullscreenColorEffect(byref(eff)))

    def set_zoom(self, level: float, cx: int, cy: int, sw: int, sh: int) -> bool:
        """Zoom the whole screen around (cx, cy)."""
        if not self.ok:
            return False
        level = max(1.0, float(level))
        vw, vh = sw / level, sh / level
        x = int(min(max(cx - vw / 2, 0), sw - vw))
        y = int(min(max(cy - vh / 2, 0), sh - vh))
        if level == 1.0:
            x = y = 0
        return bool(self.dll.MagSetFullscreenTransform(c_float(level), x, y))

    def reset(self) -> None:
        if self.ok:
            self.set_color(IDENTITY_25)
            self.dll.MagSetFullscreenTransform(c_float(1.0), 0, 0)

    def close(self) -> None:
        if self.ok:
            self.reset()
            self.dll.MagUninitialize()
            self.ok = False


# =========================================================== displays

class DISPLAY_DEVICEW(Structure):
    _fields_ = [
        ("cb", DWORD),
        ("DeviceName", WCHAR * 32),
        ("DeviceString", WCHAR * 128),
        ("StateFlags", DWORD),
        ("DeviceID", WCHAR * 128),
        ("DeviceKey", WCHAR * 128),
    ]


class DEVMODEW(Structure):
    _fields_ = [
        ("dmDeviceName", WCHAR * 32),
        ("dmSpecVersion", WORD), ("dmDriverVersion", WORD), ("dmSize", WORD), ("dmDriverExtra", WORD),
        ("dmFields", DWORD),
        ("dmPositionX", LONG), ("dmPositionY", LONG),
        ("dmDisplayOrientation", DWORD), ("dmDisplayFixedOutput", DWORD),
        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
        ("dmFormName", WCHAR * 32),
        ("dmLogPixels", WORD), ("dmBitsPerPel", DWORD), ("dmPelsWidth", DWORD), ("dmPelsHeight", DWORD),
        ("dmDisplayFlags", DWORD), ("dmDisplayFrequency", DWORD),
        ("dmICMMethod", DWORD), ("dmICMIntent", DWORD), ("dmMediaType", DWORD), ("dmDitherType", DWORD),
        ("dmReserved1", DWORD), ("dmReserved2", DWORD), ("dmPanningWidth", DWORD), ("dmPanningHeight", DWORD),
    ]


ENUM_CURRENT_SETTINGS = 0xFFFFFFFF
if IS_WINDOWS:
    user32.EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, DWORD, POINTER(DEVMODEW)]
    user32.ChangeDisplaySettingsExW.argtypes = [wt.LPCWSTR, POINTER(DEVMODEW), c_void_p, DWORD, c_void_p]
    user32.ChangeDisplaySettingsExW.restype = LONG
DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY, DM_DISPLAYFIXEDOUTPUT = 0x80000, 0x100000, 0x400000, 0x20000000
CDS_UPDATEREGISTRY, CDS_TEST = 0x1, 0x2
SCALING = {"Default": 0, "Stretch": 1, "Center": 2}
DISP_ERR = {
    0: "OK", 1: "restart required", -1: "the driver refused the mode", -2: "mode not supported",
    -3: "couldn't write the registry", -4: "bad flags", -5: "bad parameter", -6: "bad dual-view mode",
}


def list_displays():
    """[(device_name, label, is_primary)] for monitors attached to the desktop."""
    out = []
    if not IS_WINDOWS:
        return [("\\\\.\\DISPLAY1", "Display 1 (demo)", True)]
    i = 0
    while True:
        dd = DISPLAY_DEVICEW()
        dd.cb = sizeof(dd)
        if not user32.EnumDisplayDevicesW(None, i, byref(dd), 0):
            break
        if dd.StateFlags & 0x1:  # attached to desktop
            mon = DISPLAY_DEVICEW()
            mon.cb = sizeof(mon)
            name = dd.DeviceName
            monitor = ""
            if user32.EnumDisplayDevicesW(name, 0, byref(mon), 0):
                monitor = mon.DeviceString
            num = name.replace("\\\\.\\DISPLAY", "")
            label = f"Display {num}" + (f" – {monitor}" if monitor else "") + (" (main)" if dd.StateFlags & 0x4 else "")
            out.append((name, label, bool(dd.StateFlags & 0x4)))
        i += 1
    out.sort(key=lambda t: not t[2])
    return out


def current_mode(device: str):
    if not IS_WINDOWS:
        return (1920, 1080, 144, 0)
    dm = DEVMODEW()
    dm.dmSize = sizeof(dm)
    if not user32.EnumDisplaySettingsW(device, ENUM_CURRENT_SETTINGS, byref(dm)):
        return None
    return (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency, dm.dmDisplayFixedOutput)


def list_modes(device: str):
    """{(w, h): sorted [hz, ...]} for 32-bit modes."""
    modes = {}
    if not IS_WINDOWS:
        for w, h in [(1920, 1080), (1680, 1050), (1440, 1080), (1280, 1024), (1280, 960), (1024, 768)]:
            modes[(w, h)] = [60, 144]
        return modes
    i = 0
    while True:
        dm = DEVMODEW()
        dm.dmSize = sizeof(dm)
        if not user32.EnumDisplaySettingsW(device, i, byref(dm)):
            break
        if dm.dmBitsPerPel in (0, 32):
            modes.setdefault((dm.dmPelsWidth, dm.dmPelsHeight), set()).add(dm.dmDisplayFrequency)
        i += 1
    return {k: sorted(v) for k, v in modes.items()}


def set_mode(device: str, w: int, h: int, hz: int, scaling: str = "Default", permanent: bool = False) -> str:
    """Returns '' on success, or an error message."""
    if not IS_WINDOWS:
        return ""
    dm = DEVMODEW()
    dm.dmSize = sizeof(dm)
    if not user32.EnumDisplaySettingsW(device, ENUM_CURRENT_SETTINGS, byref(dm)):
        return "couldn't read the current mode"
    dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = w, h, hz
    dm.dmDisplayFixedOutput = SCALING.get(scaling, 0)
    dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY | DM_DISPLAYFIXEDOUTPUT
    fn = user32.ChangeDisplaySettingsExW
    r = fn(device, byref(dm), None, CDS_TEST, None)
    if r != 0:
        # Some drivers reject the scaling field; try once without it.
        dm.dmFields &= ~DM_DISPLAYFIXEDOUTPUT
        r = fn(device, byref(dm), None, CDS_TEST, None)
        if r != 0:
            return DISP_ERR.get(r, f"error {r}")
    r = fn(device, byref(dm), None, CDS_UPDATEREGISTRY if permanent else 0, None)
    return "" if r == 0 else DISP_ERR.get(r, f"error {r}")


def restore_saved_mode(device: str) -> None:
    """Go back to the mode stored in the registry (undo a temporary change)."""
    if IS_WINDOWS:
        user32.ChangeDisplaySettingsExW(device, None, None, 0, None)


# ---------------------------------------------------------------- HDR (DisplayConfig)

class LUID(Structure):
    _fields_ = [("LowPart", DWORD), ("HighPart", LONG)]


class DC_RATIONAL(Structure):
    _fields_ = [("Numerator", c_uint32), ("Denominator", c_uint32)]


class DC_SOURCE_INFO(Structure):
    _fields_ = [("adapterId", LUID), ("id", c_uint32), ("modeInfoIdx", c_uint32), ("statusFlags", c_uint32)]


class DC_TARGET_INFO(Structure):
    _fields_ = [
        ("adapterId", LUID), ("id", c_uint32), ("modeInfoIdx", c_uint32),
        ("outputTechnology", c_uint32), ("rotation", c_uint32), ("scaling", c_uint32),
        ("refreshRate", DC_RATIONAL), ("scanLineOrdering", c_uint32),
        ("targetAvailable", BOOL), ("statusFlags", c_uint32),
    ]


class DC_PATH_INFO(Structure):
    _fields_ = [("sourceInfo", DC_SOURCE_INFO), ("targetInfo", DC_TARGET_INFO), ("flags", c_uint32)]


class DC_MODE_INFO(Structure):
    _fields_ = [("infoType", c_uint32), ("id", c_uint32), ("adapterId", LUID), ("data", c_uint64 * 6)]


class DC_HEADER(Structure):
    _fields_ = [("type", c_uint32), ("size", c_uint32), ("adapterId", LUID), ("id", c_uint32)]


class DC_SOURCE_NAME(Structure):
    _fields_ = [("header", DC_HEADER), ("viewGdiDeviceName", WCHAR * 32)]


class DC_GET_ADV_COLOR(Structure):
    _fields_ = [("header", DC_HEADER), ("value", c_uint32), ("colorEncoding", c_uint32), ("bitsPerColorChannel", c_uint32)]


class DC_SET_ADV_COLOR(Structure):
    _fields_ = [("header", DC_HEADER), ("value", c_uint32)]


QDC_ONLY_ACTIVE_PATHS = 0x2
GET_SOURCE_NAME, GET_ADV_COLOR, SET_ADV_COLOR = 1, 9, 10


def _hdr_targets():
    """{gdi_device_name: (adapterId, targetId)}"""
    res = {}
    if not IS_WINDOWS:
        return res
    n_paths, n_modes = c_uint32(), c_uint32()
    if user32.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, byref(n_paths), byref(n_modes)) != 0:
        return res
    paths = (DC_PATH_INFO * n_paths.value)()
    modes = (DC_MODE_INFO * n_modes.value)()
    if user32.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, byref(n_paths), paths, byref(n_modes), modes, None) != 0:
        return res
    for p in paths[: n_paths.value]:
        src = DC_SOURCE_NAME()
        src.header.type = GET_SOURCE_NAME
        src.header.size = sizeof(src)
        src.header.adapterId = p.sourceInfo.adapterId
        src.header.id = p.sourceInfo.id
        if user32.DisplayConfigGetDeviceInfo(byref(src)) == 0:
            res[src.viewGdiDeviceName] = (p.targetInfo.adapterId, p.targetInfo.id)
    return res


def hdr_state(device: str):
    """(supported, enabled) or (False, False)."""
    t = _hdr_targets().get(device)
    if not t:
        return (False, False)
    info = DC_GET_ADV_COLOR()
    info.header.type = GET_ADV_COLOR
    info.header.size = sizeof(info)
    info.header.adapterId, info.header.id = t
    if user32.DisplayConfigGetDeviceInfo(byref(info)) != 0:
        return (False, False)
    return (bool(info.value & 0x1), bool(info.value & 0x2))


def set_hdr(device: str, on: bool) -> str:
    t = _hdr_targets().get(device)
    if not t:
        return "couldn't find that display"
    s = DC_SET_ADV_COLOR()
    s.header.type = SET_ADV_COLOR
    s.header.size = sizeof(s)
    s.header.adapterId, s.header.id = t
    s.value = 1 if on else 0
    r = user32.DisplayConfigSetDeviceInfo(byref(s))
    return "" if r == 0 else f"Windows refused (error {r})"


# =========================================================== gamma ramps

class GammaControl:
    def __init__(self):
        self.originals = {}
        self.last_ok = True

    def _dc(self, device):
        gdi32.CreateDCW.restype = c_void_p
        return gdi32.CreateDCW(device, None, None, None)

    def _each(self):
        for dev, _label, _p in list_displays():
            hdc = self._dc(dev)
            if hdc:
                yield dev, hdc

    def save_originals(self):
        if not IS_WINDOWS:
            return
        for dev, hdc in self._each():
            ramp = (WORD * 256 * 3)()
            if gdi32.GetDeviceGammaRamp(c_void_p(hdc), byref(ramp)):
                self.originals[dev] = ramp
            gdi32.DeleteDC(c_void_p(hdc))

    def apply(self, ramp_lists) -> bool:
        if not IS_WINDOWS:
            return True
        ramp = (WORD * 256 * 3)()
        for c in range(3):
            for i in range(256):
                ramp[c][i] = ramp_lists[c][i]
        ok = True
        for _dev, hdc in self._each():
            ok = bool(gdi32.SetDeviceGammaRamp(c_void_p(hdc), byref(ramp))) and ok
            gdi32.DeleteDC(c_void_p(hdc))
        self.last_ok = ok
        return ok

    def restore(self):
        if not IS_WINDOWS:
            return
        for dev, hdc in self._each():
            ramp = self.originals.get(dev)
            if ramp is not None:
                gdi32.SetDeviceGammaRamp(c_void_p(hdc), byref(ramp))
            gdi32.DeleteDC(c_void_p(hdc))


def gamma_range_unlocked() -> bool:
    if not IS_WINDOWS:
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM") as k:
            v, _ = winreg.QueryValueEx(k, "GdiIcmGammaRange")
            return int(v) >= 256
    except OSError:
        return False


def unlock_gamma_range() -> None:
    """Asks for admin (UAC) once and lets Windows accept stronger gamma ramps."""
    if not IS_WINDOWS:
        return
    args = r'add "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ICM" /v GdiIcmGammaRange /t REG_DWORD /d 256 /f'
    ctypes.windll.shell32.ShellExecuteW(None, "runas", "reg.exe", args, None, 0)


# =========================================================== NVIDIA digital vibrance

class NV_DVC_INFO(Structure):
    _fields_ = [("version", c_uint32), ("currentLevel", c_int), ("minLevel", c_int), ("maxLevel", c_int)]


class NvVibrance:
    """NVIDIA's own Digital Vibrance through NVAPI (same thing the NVIDIA panel changes)."""

    def __init__(self):
        self.ok = False
        self.displays = {}     # gdi name -> (handle, min, max)
        self.originals = {}    # handle value -> level
        if not IS_WINDOWS:
            return
        try:
            dll = ctypes.CDLL("nvapi64.dll" if sys.maxsize > 2**32 else "nvapi.dll")
        except OSError:
            return
        try:
            qi = dll.nvapi_QueryInterface
            qi.restype = c_void_p
            qi.argtypes = [c_uint]

            def fn(fid, *argtypes):
                ptr = qi(fid)
                if not ptr:
                    raise OSError(hex(fid))
                return ctypes.CFUNCTYPE(c_int, *argtypes)(ptr)

            if fn(0x0150E828)() != 0:  # NvAPI_Initialize
                return
            self._enum = fn(0x9ABDD40D, c_uint, POINTER(c_void_p))            # EnumNvidiaDisplayHandle
            self._get = fn(0x4085DE45, c_void_p, c_uint, POINTER(NV_DVC_INFO))  # GetDVCInfo
            self._set = fn(0x172409B4, c_void_p, c_uint, c_int)               # SetDVCLevel
            self._name = fn(0x22A78B05, c_void_p, ctypes.c_char_p)           # GetAssociatedNvidiaDisplayName
        except OSError:
            return
        for i in range(16):
            h = c_void_p()
            if self._enum(i, byref(h)) != 0:
                break
            buf = ctypes.create_string_buffer(64)
            name = buf.value.decode() if self._name(h, buf) == 0 else f"\\\\.\\DISPLAY{i + 1}"
            info = self._info(h)
            if info:
                self.displays[name] = (h, info.minLevel, info.maxLevel)
                self.originals[h.value] = info.currentLevel
        self.ok = bool(self.displays)

    def _info(self, h):
        info = NV_DVC_INFO()
        info.version = sizeof(NV_DVC_INFO) | (1 << 16)
        return info if self._get(h, 0, byref(info)) == 0 else None

    def set_fraction(self, frac: float) -> None:
        """frac 0..1 from whatever the NVIDIA panel had (0) up to NVIDIA's maximum (1)."""
        frac = max(0.0, min(1.0, frac))
        for h, lo, hi in self.displays.values():
            start = self.originals.get(h.value, lo)
            self._set(h, 0, int(round(start + (hi - start) * frac)))

    def restore(self) -> None:
        for h, _lo, _hi in self.displays.values():
            lvl = self.originals.get(h.value)
            if lvl is not None:
                self._set(h, 0, lvl)


def gpu_name() -> str:
    if not IS_WINDOWS:
        return "Demo GPU"
    dd = DISPLAY_DEVICEW()
    dd.cb = sizeof(dd)
    return dd.DeviceString if user32.EnumDisplayDevicesW(None, 0, byref(dd), 0) else "Unknown GPU"


# =========================================================== input + processes

VK_NAMES = {
    0x01: "Left mouse", 0x02: "Right mouse", 0x04: "Middle mouse", 0x05: "Mouse 4", 0x06: "Mouse 5",
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x14: "Caps Lock",
    0x1B: "Esc", 0x20: "Space", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home",
    0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2D: "Insert", 0x2E: "Delete",
    0xA0: "Left Shift", 0xA1: "Right Shift", 0xA2: "Left Ctrl", 0xA3: "Right Ctrl", 0xA4: "Left Alt", 0xA5: "Right Alt",
    0xC0: "`", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
for _i in range(0x30, 0x3A):
    VK_NAMES[_i] = chr(_i)
for _i in range(0x41, 0x5B):
    VK_NAMES[_i] = chr(_i)
for _i in range(1, 25):
    VK_NAMES[0x6F + _i] = f"F{_i}"
for _i in range(10):
    VK_NAMES[0x60 + _i] = f"Num {_i}"

# keys we never accept as a binding (would fire on every click / modifier press)
_BIND_SKIP = {0x01, 0x02, 0x10, 0x11, 0x12}


def vk_name(vk: int) -> str:
    return "Not set" if not vk else VK_NAMES.get(vk, f"Key {vk}")


def key_down(vk: int) -> bool:
    return bool(IS_WINDOWS and vk and user32.GetAsyncKeyState(vk) & 0x8000)


def first_pressed_key():
    """Used while binding: returns the first held VK (mouse side buttons included)."""
    if not IS_WINDOWS:
        return None
    for vk in range(1, 255):
        if vk in _BIND_SKIP:
            continue
        if user32.GetAsyncKeyState(vk) & 0x8000:
            return vk
    return None


def foreground_pid() -> int:
    if not IS_WINDOWS:
        return 0
    hwnd = user32.GetForegroundWindow()
    pid = DWORD()
    user32.GetWindowThreadProcessId(hwnd, byref(pid))
    return pid.value


def screen_size():
    if not IS_WINDOWS:
        return (1920, 1080)
    return (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def make_click_through(hwnd: int) -> None:
    """Overlay windows: never take clicks or focus, stay out of Alt-Tab."""
    if not IS_WINDOWS:
        return
    GWL_EXSTYLE = -20
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= 0x80000 | 0x20 | 0x80 | 0x8000000 | 0x8  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE|TOPMOST
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def set_autostart(enabled: bool, command: str) -> None:
    if not IS_WINDOWS:
        return
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, "Spectra", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(k, "Spectra")
            except OSError:
                pass


def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    main = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Spectra.pyw"))
    return f'"{pyw}" "{main}" --minimized'
