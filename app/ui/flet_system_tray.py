"""Bind native tray activation and device snapshots to the Flet quick controls."""

import logging

from app.i18n import t
from app.resources import get_resource_path
from infrastructure.desktop.tray_activation import panel_icon_factory
from infrastructure.desktop.tray_window import TrayWindow, cursor_position
from .constants import TRAY_PANEL_WIDTH, TRAY_PANEL_HEIGHT
from .system_tray import SystemTray, pystray
from .tray_quick_controls import TrayQuickControls


class FletSystemTray(SystemTray):
    def __init__(self, *, page, on_show, on_error=None, **kwargs):
        self._page = page
        self._open_main = on_show
        if pystray is not None and "icon_factory" not in kwargs:
            kwargs["icon_factory"] = panel_icon_factory(pystray, self.show_panel)
        super().__init__(on_show=self._show_main, **kwargs)
        self._window = TrayWindow(
            page,
            self._make_panel,
            assets_dir=get_resource_path("assets"),
            render=self._render_panel,
            width=TRAY_PANEL_WIDTH,
            height=TRAY_PANEL_HEIGHT,
            on_unavailable=self._open_main,
            on_error=on_error,
        )
        if pystray is not None:
            self._window.start()

    def _make_panel(self):
        return TrayQuickControls(
            on_action=self._dispatch,
            on_open=lambda _: self._show_main(),
            on_quit=lambda _: self._exit(),
        )

    def _run_on_page(self, coro_fn):
        try:
            self._page.run_task(coro_fn)
        except RuntimeError:
            logging.getLogger(__name__).debug("Main Flet page closed; skipping tray callback")

    def _dispatch(self, request):
        if self.on_device_action and not self._stopped.is_set():
            self.on_device_action(request)

    def show_panel(self):
        point = cursor_position()

        async def show():
            if not self._stopped.is_set():
                self._window.show(point)
        self._run_on_page(show)

    def _build_menu(self):
        item = pystray.MenuItem
        return pystray.Menu(
            item("Mi Buds Client", lambda icon, entry: self.show_panel()),
            item(str(t("tray.open")), lambda icon, entry: self.on_show(), default=True),
            pystray.Menu.SEPARATOR,
            item(str(t("tray.quit")), lambda icon, entry: self._exit()),
        )

    def refresh_menu(self):
        super().refresh_menu()
        self._window.refresh()

    def set_device(self, name, image_path=""):
        super().set_device(name, image_path)
        self._window.refresh()

    def _show_main(self):
        async def open_main():
            if not self._stopped.is_set():
                self._window.hide()
                self._open_main()
        self._run_on_page(open_main)

    def _render_panel(self, panel):
        with self._state_lock:
            state = self._state
        with self._device_lock:
            name, image_path = self._device
        return panel.present(state, name, image_path)

    def stop(self):
        self._window.stop()
        super().stop()
