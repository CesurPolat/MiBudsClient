"""Route native context clicks to a Flet panel without a native popup menu."""


def panel_icon_factory(native, on_context_click):
    """Return an icon class with context-click handling where the backend permits.

    AppIndicator owns its menu interaction in the desktop host and does not
    expose right-click events. Keep its working menu as an explicit fallback.
    No global monkey-patching of pystray or its installed sources is performed.
    """
    base = native.Icon
    backend = base.__module__
    if backend == "pystray._win32":
        from pystray._util import win32

        class PanelIcon(base):
            def _on_notify(self, wparam, lparam):
                if lparam == win32.WM_RBUTTONUP:
                    # Grant the application the foreground before Flet brings
                    # its window forward, just as the native popup path does.
                    win32.SetForegroundWindow(self._hwnd)
                    on_context_click()
                    return
                return super()._on_notify(wparam, lparam)

    elif backend == "pystray._gtk":
        class PanelIcon(base):
            def _on_status_icon_popup_menu(self, status_icon, button, activate_time):
                on_context_click()

    elif backend == "pystray._xorg":
        class PanelIcon(base):
            def _on_button_press(self, event):
                if event.detail == 3:
                    on_context_click()
                    return
                return super()._on_button_press(event)

    else:
        return base

    # Existing host monitoring identifies the actual backend by module name.
    PanelIcon.__module__ = backend
    return PanelIcon
