<div align="center">

<img src="docs/logo.png" alt="Spectra logo" width="120">

# Spectra

**Make your games pop. Saturation, digital vibrance, per-game looks, a crosshair overlay and more, for any Windows PC.**

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Price](https://img.shields.io/badge/price-free-34d399)
![License](https://img.shields.io/badge/license-MIT-8b5cf6)

### [⬇️ Download Spectra for Windows](https://github.com/trainormailloux/spectra/releases/latest/download/SpectraSetup.exe)

<img src="docs/screenshot.png" alt="Spectra" width="900">

<sub>made by TM</sub>

</div>

---

## 🚀 Install (1 minute)

1. **[Download SpectraSetup.exe](https://github.com/trainormailloux/spectra/releases/latest/download/SpectraSetup.exe)** and open it.
2. If Windows shows **"Windows protected your PC"**, click **More info → Run anyway**. That screen shows up for any app that isn't from a big publisher.
3. Click **Next → Install → Finish**. Spectra opens, and it's on your Desktop and in the Start menu.

No admin password and no account needed. To remove it, go to **Settings → Apps → Installed apps → Spectra → Uninstall**.

> **Tip:** play your games in **borderless / windowed fullscreen**. Windows can't draw colour over exclusive fullscreen.

---

## ✨ What it does

| | |
|---|---|
| 🎨 **Saturation** | Push colour across your whole screen, from 0 to 300 %. |
| 🌈 **Digital vibrance** | Up to 350. On NVIDIA it moves NVIDIA's own vibrance, and on AMD or Intel you get the same slider. |
| 🎚️ **Fine tune** | Brightness, contrast, gamma and temperature, plus hue and red/green/blue balance. |
| 🎮 **Per-game looks** | Each game gets its own colours, and Spectra switches to them when the game starts. Fortnite, Valorant, CS2, Apex and more are one click to add. |
| 🌄 **Scene presets** | Dark rooms, Treelines, Night maps, Snow glare, Smoke and dust, Long range, Bright sky. |
| 🔗 **Share looks** | Copy any look as a code (`SPX1.…`) and send it to a friend to import. |
| ➕ **Crosshair overlay** | 6 styles, any colour, outline, size, gap and offset, with a toggle key. Off until you turn it on. |
| 🔦 **Dark Boost** | Hold (or toggle) a key to light up dark corners without washing out the rest. |
| 🔍 **Zoom** | Hold a key to zoom the middle of your screen 1.5× to 4×. |
| 🖥️ **Resolution** | Resolution, refresh rate, HDR on/off and stretched 4:3 presets, with a 15-second "keep it?" safety. |
| 👀 **Eye care** | Warmth, dim and softness, plus 3 colour vision aids. |
| 📱 **Phone remote** | Scan a QR code and change your look from your phone over home Wi-Fi. |

<img src="docs/crosshair.png" alt="Crosshair settings" width="440"> <img src="docs/settings.png" alt="Settings" width="440">

---

## ❓ Good to know

- **Ctrl + Shift + End** resets your screen to normal instantly, even mid-game.
- Closing the window keeps Spectra running in the tray so your colours stay on. **Quit** from the tray puts everything back to normal.
- Spectra only changes what your monitor shows. It never touches game files or game memory.
- Some games ban brightness or zoom tools (Rust, for example). Check a game's rules before using Dark Boost or Zoom in it.
- If gamma or Dark Boost seems capped, press **Unlock full range** on the Fine tune page (one admin prompt), then sign out and back in.

---

## 🛠️ Build it yourself

```bash
git clone https://github.com/trainormailloux/spectra
cd spectra
pip install -r requirements.txt
pythonw Spectra.pyw
```

`packaging\build.bat` builds `Spectra.exe`, and `SpectraSetup.exe` too if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed. Every push to `main` builds the installer on GitHub and publishes it as the release for the version in `spectra/__init__.py`.

```
Spectra.pyw          start here
spectra/             the app (UI, colour engine, Windows APIs, crosshair, phone remote)
spectra/assets/      logo, icon and splash screen
packaging/           exe + installer recipes, logo generator
```

---

<div align="center">
<img src="docs/splash.png" alt="Spectra splash screen" width="240">

MIT License · made by TM
</div>
