"""Flet gesture editor; only device-confirmed assignments are displayed."""

from app.i18n import t, render

import flet as ft

from app.ui.components.common import settings_input_border
from app.ui.components.setting_items import SettingItem
from app.ui.constants import COLOR_DISABLED, COLOR_HOME_CONTROL, COLOR_HOME_SURFACE, COLOR_TEXT_PRIMARY

from .controller import GestureSettingsController
from .protocol import MFB_OPERATIONS, MFB_ACTION_KEYS

GESTURE_NAMES = {4: t("gesture.single"), 1: t("gesture.double"), 2: t("gesture.triple"), 3: t("gesture.long"), 5: t("gesture.swipe")}
GESTURE_NAMES.update({4004: t("gesture.squeeze_double"), 4005: t("gesture.squeeze_triple"),
                      4012: t("gesture.press_double"), 4013: t("gesture.press_triple"),
                      4014: t("gesture.long"), 4018: t("gesture.press_single")})
ACTION_NAMES = dict(enumerate(t("action." + key) for key in (
    "assistant", "play", "previous", "next", "volume_up", "volume_down",
    "noise", "game", "none", "photo", "record", "volume", "translation", "track",
)))


class GestureSettings(ft.Column):
    @classmethod
    def for_device(cls, controller, publish, on_update):
        panel = cls(on_update=on_update)
        actions = GestureSettingsController(controller, panel, publish)
        panel._on_refresh = actions.refresh
        panel._on_assignment = actions.assign
        return panel

    def __init__(self, on_refresh=None, on_assignment=None, on_update=lambda: None):
        self._on_refresh = on_refresh
        self._on_assignment = on_assignment
        self._on_update = on_update
        self._connected = False
        self._opened = False
        self._token = 0
        self._busy = False
        self._needs_refresh = True
        self._assignments = {}
        self._capabilities = {}
        self.selectors = {}
        self.status = ft.Text(t("gesture.connect"), size=12, color=COLOR_DISABLED)
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH, tooltip=t("gesture.refresh"), disabled=True, visible=False,
            on_click=lambda _: self._refresh(),
        )
        self.toggle_button = SettingItem(ft.Icons.TOUCH_APP, "blue_700", t("gesture.title"), on_click=self._toggle)
        self.rows = ft.Column(spacing=12)
        self.body = ft.Column([self.status, self.refresh_button, self.rows], visible=False)
        super().__init__([
            ft.Container(content=ft.Text(t("gesture.management"), weight="w600", color=COLOR_TEXT_PRIMARY), padding=10),
            self.toggle_button, self.body,
        ], spacing=8)

    def _toggle(self, _):
        self._opened = not self._opened
        self.body.visible = self._opened
        self.toggle_button.trailing.icon = ft.Icons.EXPAND_LESS if self._opened else ft.Icons.CHEVRON_RIGHT
        if self._opened:
            self._refresh()
        self._on_update()

    def _refresh(self):
        if self._connected and not self._busy and self._on_refresh:
            self._on_refresh()

    def set_connection(self, connected):
        if connected == self._connected:
            return
        self._connected = connected
        self._token += 1
        self._busy = False
        self._needs_refresh = True
        self._assignments = {}
        self._capabilities = {}
        self.status.visible = True
        self.status.value = t("gesture.open") if connected else t("gesture.connect")
        self.status.color = COLOR_DISABLED
        self._render()
        if connected and self._opened:
            self._refresh()

    def begin(self, message):
        if not self._connected or self._busy:
            return None
        self._token += 1
        token = self._token
        self._busy = True
        self.status.visible = True
        self.status.value = render(message)
        self.status.color = COLOR_DISABLED
        self._render()
        self._on_update()
        return token

    def complete(self, token, result, capabilities):
        if token != self._token or not self._connected or not self._busy:
            return
        self._busy = False
        self._needs_refresh = not result.success
        if result.success or result.assignments:
            self._assignments = dict(result.assignments)
            self._capabilities = dict(capabilities)
        self.status.value = render(result.message)
        self.status.color = "green" if result.success else "red"
        self.status.visible = not (result.success and getattr(result.message, "key", None) == "gesture.loaded")
        if result.success and not (self._assignments.keys() & self._capabilities.keys()):
            self.status.value = t("gesture.empty")
            self.status.visible = True
        self._render()

    def _change(self, gesture, side, event):
        if self._busy or not self._connected or self._needs_refresh:
            return
        value = event.control.value
        if value is None:
            return
        try:
            action = int(value)
        except (ValueError, TypeError):
            return
        if action not in self._capabilities.get(gesture, ()):
            return
        current = self._assignments[gesture][0 if side == "left" else 1]
        if action != current and self._on_assignment:
            self._on_assignment(gesture, side, action)

    def notification(self, assignments):
        if self._connected and not self._busy:
            self._assignments.update(assignments)
            self._render()

    def _render(self):
        self.refresh_button.disabled = not self._connected or self._busy
        self.selectors = {}
        self.rows.controls = []
        for gesture, title in GESTURE_NAMES.items():
            if gesture not in self._assignments or gesture not in self._capabilities:
                continue
            fields = []
            mfb = gesture in MFB_OPERATIONS
            names = {key: t("action." + name) for key, name in MFB_ACTION_KEYS.items()} if mfb else ACTION_NAMES
            for index, side in enumerate(("common",) if mfb else ("left", "right")):
                current = self._assignments[gesture][index]
                allowed = self._capabilities[gesture]
                options = [ft.DropdownOption(str(action), render(names[action])) for action in allowed]
                if current not in allowed:
                    label = names.get(current, t("gesture.unknown", code=f"{current:02X}"))
                    options.append(ft.DropdownOption(str(current), t("gesture.current", label=label), disabled=True))
                selector = ft.Dropdown(
                    label=t("side." + side), value=str(current), options=options,
                    disabled=self._busy or not self._connected or self._needs_refresh, expand=True,
                    color=COLOR_TEXT_PRIMARY, bgcolor=COLOR_HOME_CONTROL, filled=True,
                    fill_color=COLOR_HOME_CONTROL, border=settings_input_border(10),
                    label_style=ft.TextStyle(color=COLOR_DISABLED), text_size=13,
                    on_select=lambda e, g=gesture, s=side: self._change(g, s, e),
                )
                self.selectors[(gesture, side)] = selector
                fields.append(selector)
            self.rows.controls.extend([ft.Text(render(title), size=13, color=COLOR_TEXT_PRIMARY), ft.Row(fields, spacing=8)])
