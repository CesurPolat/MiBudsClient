"""Render device snapshots on the tray's dedicated Flet page."""

import flet as ft

from app.i18n import get_language, render, t
from features.battery.stream import BATTERY_UNKNOWN, battery_state
from features.battery.view import BatteryIndicator
from features.equalizer.protocol import PROFILE_KEYS
from .components.common import DeviceImage
from .components.tray_panel import TrayPanel
from .constants import (
    COLOR_HOME_BORDER, COLOR_HOME_CONTROL, COLOR_HOME_HALO, COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED_BORDER, COLOR_HOME_SURFACE, COLOR_HOME_SURFACE_TOP,
    COLOR_TEXT_PRIMARY, ICON_BORDER_RADIUS, TRAY_PANEL_HEIGHT,
)


class TrayQuickControls(TrayPanel):
    def __init__(self, *, on_action, on_open, on_quit):
        self._image = DeviceImage(size=40)
        self._image_path = ""
        self._image.bgcolor = COLOR_HOME_HALO
        super().__init__("Mi Buds Client", leading=self._image)
        self._on_action = on_action
        self._previous = {}
        self._sections = {}
        self.title_text.max_lines = 2
        self.title_text.overflow = ft.TextOverflow.ELLIPSIS
        self.gradient = ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[COLOR_HOME_SURFACE_TOP, COLOR_HOME_SURFACE],
        )
        self.body.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.body.spacing = 8
        self.content.spacing = 12
        self._open = self.make_button(str(t("tray.open")), on_open, icon=ft.Icons.OPEN_IN_NEW)
        self._open.expand = True
        self._quit = ft.IconButton(ft.Icons.POWER_SETTINGS_NEW, on_click=on_quit,
                                   icon_size=20, icon_color=COLOR_HOME_MUTED)
        self.footer.content = ft.Row([self._open, self._quit], spacing=8)
        self.footer.visible = True

    def _request(self, session, feature, operation, **values):
        def dispatch(_):
            self._on_action(dict(session=session, feature=feature, operation=operation, **values))
        return dispatch

    @staticmethod
    def _picker(title, icon, options, current, on_select, *, enabled, unknown="—", refresh=None):
        labels = dict(options)
        value = labels.get(current, unknown)
        glyph = ft.Container(
            ft.Icon(icon, size=20, color=COLOR_HOME_SELECTED_BORDER),
            width=36, height=36, alignment=ft.Alignment.CENTER,
            bgcolor=COLOR_HOME_HALO, border_radius=ICON_BORDER_RADIUS,
        )
        summary = ft.Column([
            ft.Text(title, color=COLOR_HOME_MUTED, size=12),
            ft.Text(value, color=COLOR_TEXT_PRIMARY, size=14, weight=ft.FontWeight.W_600),
        ], expand=True, tight=True, spacing=2)
        available = bool(enabled and options)
        picker = ft.PopupMenuButton(
            expand=True, padding=0, border_radius=12, disabled=not available,
            opacity=1 if available else 0.65,
            tooltip=f"{title} · {value}", bgcolor=COLOR_HOME_CONTROL,
            content=ft.Container(
                ft.Row([glyph, summary, ft.Icon(ft.Icons.EXPAND_MORE, size=20,
                                                color=COLOR_HOME_MUTED)], spacing=12),
                padding=12,
            ),
            items=[ft.PopupMenuItem(content=label, checked=key == current, on_click=on_select(key))
                   for key, label in options],
        )
        return ft.Container(ft.Row([picker] + ([refresh] if refresh else []), spacing=0),
                            bgcolor=COLOR_HOME_CONTROL, border_radius=12)

    def _refresh(self, session, feature, data):
        return ft.IconButton(
            ft.Icons.REFRESH, icon_size=18, icon_color=COLOR_HOME_MUTED,
            tooltip=t("eq.refresh" if feature == "eq" else "noise.refresh"),
            disabled=not data.get("can_read"), on_click=self._request(session, feature, "read"),
        )

    @staticmethod
    def _feedback(controls, data, working_key):
        if data.get("busy") or data.get("error"):
            controls.append(ft.Text(t(working_key) if data.get("busy") else render(data["error"]),
                                    size=13, color=COLOR_HOME_MUTED))

    def _noise(self, session, data):
        mode = data.get("mode")
        enabled = data.get("enabled", False)
        controls = [self._picker(
            t("noise.title"), ft.Icons.NOISE_CONTROL_OFF,
            [(m, t(f"noise.mode_{m}")) for m in data["modes"]], mode,
            lambda m: self._request(session, "noise", "write", mode=m), enabled=enabled,
            unknown=t("noise.unknown", code=mode) if mode is not None else "—",
            refresh=self._refresh(session, "noise", data),
        )]
        levels = data.get("levels")
        if levels:
            level = data.get("level")
            controls.append(self._picker(
                t("noise.level"), ft.Icons.TUNE, levels, level,
                lambda n: self._request(session, "noise", "write", mode=mode, level=n),
                enabled=enabled, unknown=t("noise.unknown", code=level) if level is not None else "—",
            ))
        self._feedback(controls, data, "noise.working")
        return controls

    def _eq(self, session, data):
        current = data.get("current")
        profiles = [(p, t("eq." + PROFILE_KEYS[p])) for p in data.get("profiles", ())
                    if p in PROFILE_KEYS and p != 10]
        controls = [self._picker(
            t("eq.title"), ft.Icons.GRAPHIC_EQ, profiles, current,
            lambda p: self._request(session, "eq", "profile", profile=p),
            enabled=data.get("enabled", False),
            unknown=t("eq.current", code=f"{current:02X}") if current not in (None, 10) else "—",
            refresh=self._refresh(session, "eq", data) if data.get("error") else None,
        )]
        self._feedback(controls, data, "eq.working")
        return controls

    def _latency(self, session, data):
        modes = [(mode, t("latency." + mode)) for mode in ("off", "auto", "on")]
        controls = [self._picker(
            t("latency.title"), ft.Icons.SPORTS_ESPORTS, modes, data.get("mode"),
            lambda mode: self._request(session, "latency", "mode", mode=mode), enabled=True,
        )]
        enabled = data.get("enabled")
        expected = {"off": False, "on": True}.get(data.get("mode"))
        if data.get("error") or enabled is None or enabled != expected:
            status = t("latency.unknown") if enabled is None else t("tray.on" if enabled else "tray.off")
            controls.append(ft.Text(render(data.get("error") or status), size=13, color=COLOR_HOME_MUTED))
        return controls

    @staticmethod
    def _battery(state):
        sides = ("device",) if state.get("single_body") else ("left", "right", "case")
        cells = []
        for side, raw in zip(sides, state.get("battery", (BATTERY_UNKNOWN,) * 3)):
            reading = battery_state(raw)
            if side == "case" and reading is None:
                continue
            indicator = BatteryIndicator(t("battery." + side))
            value = t("notification.battery_percent", percent=reading[0]) if reading else "—"
            indicator.update_value(raw, value_text=value)
            if cells:
                cells.append(ft.Container(width=1, height=32, bgcolor=COLOR_HOME_BORDER))
            cells.append(ft.Container(indicator, expand=True, alignment=ft.Alignment.CENTER))
        return ft.Container(ft.Row(cells, spacing=8), padding=8, border_radius=12,
                            border=ft.Border.all(1, COLOR_HOME_BORDER))

    def present(self, state, name, image_path):
        connected = bool(state.get("connected"))
        self.title_text.value = state.get("name") or name or "Mi Buds Client"
        self.title_text.tooltip = self.title_text.value
        self.subtitle_text.value = t("tray.connected" if connected else "tray.disconnected")
        self.subtitle_text.visible = True
        if self._image_path != image_path:
            self._image_path = image_path
            self._image.set_catalog_image(image_path)
        self._open.content = t("tray.open")
        self._quit.tooltip = t("tray.quit")
        session, language = state.get("session"), get_language()
        controls = []
        if connected:
            controls.append(self._battery(state))
        noise, eq = state.get("noise", {}), state.get("eq", {})
        sections = (
            ("noise", noise if noise.get("modes") else None, self._noise),
            ("eq", eq if eq.get("visible") else None, self._eq),
            ("latency", state.get("latency") if state.get("latency_available") else None, self._latency),
        )
        for key, data, build in sections:
            signature = (session, language, data) if connected and data is not None else None
            if signature != self._previous.get(key):
                self._previous[key] = signature
                self._sections[key] = build(session, data) if signature else []
            controls.extend(self._sections.get(key, ()))
        self.body.controls = controls
        self.body.visible = bool(controls)
        # Natural row heights can grow for translations or errors. The body
        # scrolls inside a bounded viewport while header and actions stay put.
        height = 168 + sum(36 if isinstance(c, ft.Text) else 72 for c in controls)
        return min(height, TRAY_PANEL_HEIGHT)
