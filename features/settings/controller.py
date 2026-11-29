"""Connect general settings to the startup preference."""

from typing import Callable

from app.i18n import message as m
from infrastructure.desktop.startup_manager import reconcile_startup, set_startup

from .view import GeneralSection


class SettingsController:
    """Build the general settings view and handle startup changes."""

    def __init__(self, *, update_status: Callable[[str, str], None],
                 on_update: Callable[[], None],
                 on_language_change: Callable | None = None):
        self._update_status = update_status
        self._on_update = on_update
        self.view = GeneralSection(
            startup_enabled=reconcile_startup(),
            on_startup_toggle=self.on_startup_change,
            on_language_change=on_language_change,
        )

    def on_startup_change(self, e):
        enabled = e.control.value
        if set_startup(enabled):
            self._update_status(
                m("startup.enabled" if enabled else "startup.disabled"),
                "green" if enabled else "white"
            )
        else:
            self._update_status(m("startup.failed"), "red")
            e.control.value = not enabled
            self._on_update()
