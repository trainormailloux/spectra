# PyInstaller recipe for Spectra.exe
#   python -m PyInstaller packaging/spectra.spec --noconfirm     (run from the repo root)
import os
import re

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VERSION = re.search(r'__version__ = "([^"]+)"', open(os.path.join(ROOT, "spectra", "__init__.py")).read()).group(1)
NUMS = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])

# Properties > Details on Spectra.exe
os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
VERSION_FILE = os.path.join(ROOT, "build", "version_info.txt")
with open(VERSION_FILE, "w", encoding="utf-8") as fh:
    fh.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={NUMS}, prodvers={NUMS}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'TM'),
      StringStruct('FileDescription', 'Spectra'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'Spectra'),
      StringStruct('LegalCopyright', 'made by TM'),
      StringStruct('OriginalFilename', 'Spectra.exe'),
      StringStruct('ProductName', 'Spectra'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)""")

datas = [(os.path.join(ROOT, "spectra", "assets"), "spectra/assets")]
binaries = []
hiddenimports = ["pystray._win32", "qrcode.image.pil", "PIL._tkinter_finder"]
d, b, h = collect_all("customtkinter")
datas += d
binaries += b
hiddenimports += h

a = Analysis(
    [os.path.join(ROOT, "Spectra.pyw")],
    pathex=[ROOT],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["unittest", "pydoc", "tkinter.test"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Spectra",
    console=False,
    icon=os.path.join(ROOT, "spectra", "assets", "icon.ico"),
    version=VERSION_FILE,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Spectra")
