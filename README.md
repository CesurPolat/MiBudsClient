<div align="center">

[**English**](README.md) · [Türkçe](docs/readme/README.tr.md) · [Deutsch](docs/readme/README.de.md) · [Español](docs/readme/README.es.md) · [Français](docs/readme/README.fr.md) · [Русский](docs/readme/README.ru.md) · [简体中文](docs/readme/README.zh-CN.md)

<img src="assets/icon.png" alt="MiBudsClient icon" width="88">

# MiBudsClient

**Your Xiaomi and Redmi earbuds, on your desktop.**

Monitor battery levels and manage noise control, EQ presets, touch gestures, and low-latency mode.<br>
Built with Python and Flet for Windows and Linux.

[**Website**](https://mibuds.cesurpolat.dev/) · [**Download**](https://github.com/CesurPolat/MiBudsClient/releases) · [Development](#development) · [Report an issue](https://github.com/CesurPolat/MiBudsClient/issues)

<a href="https://github.com/CesurPolat/MiBudsClient/releases"><img src="docs/MiBudsClientPreview.png" alt="MiBudsClient desktop interface preview" width="720"></a>

</div>

## What you can do

| Feature | What it offers |
| --- | --- |
| Noise control | ANC, transparency, and adaptive ANC or level adjustments where supported. |
| Battery monitoring | Separate readings for both earbuds and the charging case, charging indicators, manual refresh, and a battery history chart. |
| Idle disconnect | Optionally disconnect the earbuds after a configurable period without continuous audio. |
| Low latency | Switch Game Mode off, on, or automatically when an app goes fullscreen. Use **Include** to trigger it without fullscreen, **Exclude** to skip an app, and **Wait until app closes** to keep it active until the app exits. |
| Sound profiles | Switch EQ presets, adjust bands, and save custom profiles. Use earbud EQ where supported or software EQ with a compatible desktop audio setup. |
| Spatial audio | Control spatial audio, head tracking, and virtual surround where supported. |
| Touch controls | Read and edit left and right assignments for single tap, double tap, triple tap, long press, and swipe. |
| Desktop notifications | Connection, disconnection, and case-placement updates with battery information and a device image when available. |
| System tray | Keep the app in the background, restore its window, view battery levels, and access available noise, low-latency, and EQ controls. |
| Everyday conveniences | Automatic connection attempts, run at startup, saved preferences, and a built-in update checker. |
| Localization | 27 locale options across 24 languages, instant switching, and Arabic right-to-left layout. |

## Compatibility

- **Platforms.** Windows and Linux. On Linux, tray behavior, notifications, and fullscreen detection depend on the desktop environment. [Linux desktop integration](docs/linux-desktop.md) · [Wayland setup](docs/wayland.md)
- **Earbuds.** The device catalog determines which controls are available for each Xiaomi or Redmi model. Connection and control behavior can vary by firmware and regional variant. [Device catalog](assets/device_catalog.json)
- **Hardware checks.** Redmi Buds 6 Play is the reference model for battery readings, low latency, EQ presets, and gesture read/write checks. [EQ hardware checks](docs/equalizer.md#hardware-check--2026-10-27)

This README describes the current source. Older releases may differ.

## Development

### Run from source

You need Python with `venv` and `pip`, a Bluetooth adapter, and earbuds already connected through the operating system.

```sh
git clone https://github.com/CesurPolat/MiBudsClient.git
cd MiBudsClient
```

**Windows — PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

**Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

On Linux, install `bluetoothctl` and `sdptool` for Bluetooth discovery. X11 fullscreen detection also needs `xprop`, `xwininfo`, and `xrandr`. See the [Linux desktop guide](docs/linux-desktop.md) for tray and notification requirements.

### Contributing

See the [architecture diagram](docs/architecture.html), [contributor instructions](AGENTS.md), and [localization guide](docs/localization.md). Run the test suite from the repository root with `python -m unittest discover -s tests`.

When [reporting an issue](https://github.com/CesurPolat/MiBudsClient/issues), include the app version, OS and desktop session, earbud model, steps to reproduce, and any errors. Press **F12** in MiBudsClient for runtime logs.

### Build a standalone executable

**Windows — PowerShell**

```powershell
flet pack main.py --icon assets\icon.ico --add-data "assets:assets" --name "MiBudsClient"
```

**Linux**

```sh
python tools/build_linux.py
```

See the [AppImage packaging instructions](docs/linux-desktop.md#appimage-packaging) for Linux packaging options.

## License

MiBudsClient is licensed under the [GNU General Public License v3.0](LICENSE).

MiBudsClient is an independent community project and is not affiliated with Xiaomi.
