# Flet tray panel

MiBudsClient's Flet tray panel uses `app/ui/flet_system_tray.py`,
`app/ui/tray_quick_controls.py`, `app/ui/components/tray_panel.py`, and the
desktop helpers in `infrastructure/desktop/` (`tray_window.py`,
`tray_activation.py`, `outside_click.py`). It uses Flet 1.1.3 and the existing
pystray/Pillow dependencies without introducing another UI framework.

## MiBudsClient integration

`USE_FLET_TRAY` in `app/application.py` selects the Flet tray panel on non-Linux
platforms. Linux uses the original `app/ui/system_tray.py` native menu because
AppIndicator hosts handle context clicks through their own menu.
`FletSystemTray` subclasses `SystemTray` and reuses its native
icon, Linux host monitoring, notifications, battery decoding, and device
snapshots.

During tray initialization (eager startup), `TrayWindow` in `tray_window.py`
starts a dedicated hidden Flet desktop client with its own socket connection
and `Page` so the first right-click opens immediately. It shares the existing
Python process and device controllers. Main-page controls, focus handlers,
layout, size, and position are never repurposed for the panel.

Its initial registration marks it hidden and excluded from the taskbar. On
Windows the visible panel also uses `WS_EX_TOOLWINDOW` without
`WS_EX_APPWINDOW`, excluding a separate Alt+Tab entry. The main application
remains a normal desktop window.

Left-click/default activation opens the main application. Right-click toggles
the compact panel directly on Windows, GTK, and X11. AppIndicator hosts retain
their **Mi Buds Client** menu fallback. **Open** in the panel hides it and
opens the main application. Escape, blur, or outside-click dismisses only the
panel.

## Positioning and platform behavior

On Windows the click location is captured before scheduling Flet work. Native
placement uses physical pixel coordinates (`PER_MONITOR_AWARE_V2`) and the
clicked monitor's work area, including negative origins, so it excludes the
taskbar without mixing DPI units. The panel stays transparent until placed.

Outside-click detection (`WindowsOutsideClick`) runs in the same
`PER_MONITOR_AWARE_V2` DPI context and matches the dedicated desktop client's
exact PID and top-level Flutter window, distinguishing it from the main window.
Right-click dismissal coordinates with `TrayWindow` so right-clicking the tray
icon while the panel is open closes it instead of immediately reopening it.
The listener is removed on dismissal/shutdown and recreated on each opening.

Linux uses the compositor's bottom-right alignment; Wayland may restrict
absolute window positioning. On X11 the client uses the reported desktop work
area when available.

## Quick controls and lifecycle

`app/ui/tray_quick_controls.py` presents the device snapshot. The header and
window actions stay visible while the body scrolls. Battery indicators reuse
the Home component. Each supported setting shows its current value and opens a
menu of named choices. Changing a battery reading preserves open setting menus.
The preferred width is 368 logical pixels, and height follows the visible
controls up to 520 pixels.

The desktop transport setup is isolated to `TrayWindow` and targets Flet 1.1.3.
It avoids `run_async()` installing another set of process-wide signal handlers.
A fresh panel instance is created on each client session via `panel_factory`,
and UI errors forward to the application's error reporting pipeline. Shutdown
terminates the owned client on the event loop thread and closes its socket
server. Supported controls use existing catalog capabilities and session-bound
callbacks; custom EQ remains hidden. Application startup and single-instance
checks are unchanged.
