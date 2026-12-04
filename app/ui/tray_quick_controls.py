"""Render device snapshots as a compact, icon-first tray control pod."""

import flet as ft

from app.i18n import get_language, render, t
from features.battery.stream import BATTERY_UNKNOWN, battery_state
from features.battery.view import BatteryIndicator
from features.equalizer.protocol import PROFILE_KEYS
from .components.common import DeviceImage
from .components.tray_panel import TrayPanel
from .constants import (
    COLOR_HOME_BATTERY, COLOR_HOME_BORDER, COLOR_HOME_CONTROL, COLOR_HOME_HALO,
    COLOR_HOME_MUTED, COLOR_HOME_SELECTED, COLOR_HOME_SELECTED_BORDER,
    COLOR_HOME_SURFACE, COLOR_HOME_SURFACE_TOP, COLOR_TEXT_PRIMARY,
    ICON_BORDER_RADIUS, TRAY_PANEL_HEIGHT,
)

_NOISE_MODE_ICONS = {
    0: ft.Icons.DO_NOT_DISTURB,
    1: ft.Icons.HEADPHONES,
    2: ft.Icons.HEARING,
}

_NOISE_LEVEL_ICONS = {
    0: ft.Icons.SIGNAL_CELLULAR_ALT_1_BAR,
    1: ft.Icons.SIGNAL_CELLULAR_ALT_2_BAR,
    2: ft.Icons.SIGNAL_CELLULAR_ALT,
    3: ft.Icons.AUTO_AWESOME,
    4: ft.Icons.AIR,
}

_LATENCY_MODE_ICONS = {
    "off": ft.Icons.DO_NOT_DISTURB,
    "auto": ft.Icons.AUTORENEW,
    "on": ft.Icons.SPEED,
}

_EQ_PROFILE_ICONS = {
    0: ft.Icons.TUNE,
    1: ft.Icons.MIC,
    2: ft.Icons.ELECTRIC_BOLT,
    3: ft.Icons.PIANO,
    4: ft.Icons.MUSIC_NOTE,
    5: ft.Icons.SPEAKER,
    6: ft.Icons.GRAPHIC_EQ,
    7: ft.Icons.VOLUME_UP,
    10: ft.Icons.SLIDERS if hasattr(ft.Icons, "SLIDERS") else ft.Icons.TUNE,
    11: ft.Icons.PIANO,
    12: ft.Icons.HEADPHONES,
    13: ft.Icons.VOLUME_DOWN,
    14: ft.Icons.WAVES,
    15: ft.Icons.WORKSPACE_PREMIUM,
    16: ft.Icons.SETTINGS_INPUT_COMPONENT,
    17: ft.Icons.PARK,
    18: ft.Icons.WATER,
    21: ft.Icons.BALANCE,
}

_EQ_ICON_KEYS = {
    "tune": ft.Icons.TUNE,
    "speaker": ft.Icons.SPEAKER,
    "mic": ft.Icons.MIC,
    "graphic_eq": ft.Icons.GRAPHIC_EQ,
    "balance": ft.Icons.BALANCE,
    "equalizer": ft.Icons.EQUALIZER,
    "custom": ft.Icons.EQUALIZER,
    "music_note": ft.Icons.MUSIC_NOTE,
    "headphones": ft.Icons.HEADPHONES,
    "sports_esports": ft.Icons.SPORTS_ESPORTS,
    "movie": ft.Icons.MOVIE,
    "electric_bolt": ft.Icons.ELECTRIC_BOLT,
    "piano": ft.Icons.PIANO,
    "waves": ft.Icons.WAVES,
    "star": ft.Icons.STAR,
}


class TrayQuickControls(TrayPanel):
    def __init__(self, *, on_action, on_open, on_quit):
        self._image = DeviceImage(size=26)
        self._image_path = ""
        self._image.bgcolor = COLOR_HOME_HALO
        super().__init__("Mi Buds Client", leading=self._image, compact=True)
        self._on_action = on_action
        self._previous = {}
        self._sections = {}
        self._section_heights = {}

        self.title_text.size = 13
        self.title_text.max_lines = 1
        self.title_text.overflow = ft.TextOverflow.ELLIPSIS
        self.subtitle_text.visible = False

        self._status_dot = ft.Container(
            width=7, height=7, border_radius=4, bgcolor=COLOR_HOME_MUTED,
        )
        self.heading.controls = [
            ft.Row([self._status_dot, self.title_text], spacing=6,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ]
        self.title_text.expand = True

        self._open = self._header_icon_button(ft.Icons.OPEN_IN_NEW, on_open, str(t("tray.open")))
        self._quit = self._header_icon_button(ft.Icons.POWER_SETTINGS_NEW, on_quit, str(t("tray.quit")))
        self.header.controls.extend([self._open, self._quit])
        self.header.spacing = 6
        self.header.vertical_alignment = ft.CrossAxisAlignment.CENTER

        self.padding = 10
        self.border_radius = 16
        self.gradient = ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[COLOR_HOME_SURFACE_TOP, COLOR_HOME_SURFACE],
        )
        self.body.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.body.spacing = 6
        self.content.spacing = 8
        self.footer.visible = False

    @staticmethod
    def _header_icon_button(icon, on_click, tooltip: str) -> ft.IconButton:
        return ft.IconButton(
            icon, on_click=on_click, tooltip=tooltip,
            icon_size=16, icon_color=COLOR_HOME_MUTED,
            style=ft.ButtonStyle(
                bgcolor=COLOR_HOME_CONTROL,
                side=ft.BorderSide(1, COLOR_HOME_BORDER),
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            width=28, height=28, padding=0,
        )

    def _request(self, session, feature, operation, **values):
        def dispatch(_):
            self._on_action(dict(session=session, feature=feature, operation=operation, **values))
        return dispatch

    @staticmethod
    def _icon_choice(icon, tooltip: str, on_click, *, selected: bool, enabled: bool = True,
                     expand: bool = True, width: int | None = None, height: int = 34) -> ft.Button:
        return ft.Button(
            content=ft.Icon(icon, size=18),
            tooltip=tooltip,
            on_click=on_click,
            disabled=not enabled,
            expand=True if expand else None,
            width=width,
            height=height,
            style=ft.ButtonStyle(
                bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL,
                color=COLOR_TEXT_PRIMARY if selected else COLOR_HOME_MUTED,
                side=ft.BorderSide(
                    1, COLOR_HOME_SELECTED_BORDER if selected else COLOR_HOME_BORDER,
                ),
                shape=ft.RoundedRectangleBorder(radius=ICON_BORDER_RADIUS),
                padding=0,
                elevation=0,
            ),
        )

    @staticmethod
    def _strip(lead_icon, lead_tooltip: str, primary_controls: list[ft.Control], *,
               busy: bool = False, extra_rows: list[ft.Control] | None = None,
               trailing: ft.Control | None = None):
        lead = (
            ft.ProgressRing(width=14, height=14, stroke_width=2, color=COLOR_HOME_SELECTED_BORDER)
            if busy else
            ft.Icon(lead_icon, size=15, color=COLOR_HOME_MUTED)
        )
        lead_box = ft.Container(
            lead, width=22, height=34, alignment=ft.Alignment.CENTER, tooltip=lead_tooltip,
        )
        top_row = ft.Row(
            [lead_box, *primary_controls, *([trailing] if trailing is not None else [])],
            spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        rows = [top_row, *(extra_rows or ())]
        return ft.Container(
            content=ft.Column(rows, spacing=5, tight=True,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=ft.Padding.symmetric(horizontal=7, vertical=6),
            border_radius=12,
            bgcolor=COLOR_HOME_SURFACE,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
        )

    def _noise(self, session, data):
        mode = data.get("mode")
        enabled = bool(data.get("enabled", False))
        busy = bool(data.get("busy"))
        mode_buttons = [
            self._icon_choice(
                _NOISE_MODE_ICONS.get(m, ft.Icons.NOISE_CONTROL_OFF),
                t(f"noise.mode_{m}"),
                self._request(session, "noise", "write", mode=m),
                selected=m == mode, enabled=enabled,
            )
            for m in data["modes"]
        ]
        extra = []
        height = 48

        levels = data.get("levels") or ()
        if levels:
            level = data.get("level")
            compact = len(levels) <= 5
            level_buttons = []
            for value, label in levels:
                icon = _NOISE_LEVEL_ICONS.get(value)
                if icon is not None:
                    btn = self._icon_choice(
                        icon, label,
                        self._request(session, "noise", "write", mode=mode, level=value),
                        selected=value == level, enabled=enabled,
                        expand=compact, width=None if compact else 36, height=28,
                    )
                else:
                    btn = ft.Button(
                        content=ft.Text(label, size=10, weight=ft.FontWeight.W_500,
                                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        tooltip=label,
                        on_click=self._request(session, "noise", "write", mode=mode, level=value),
                        disabled=not enabled,
                        expand=True if compact else None, height=28,
                        style=ft.ButtonStyle(
                            bgcolor=COLOR_HOME_SELECTED if value == level else COLOR_HOME_CONTROL,
                            color=COLOR_TEXT_PRIMARY if value == level else COLOR_HOME_MUTED,
                            side=ft.BorderSide(
                                1, COLOR_HOME_SELECTED_BORDER if value == level else COLOR_HOME_BORDER,
                            ),
                            shape=ft.RoundedRectangleBorder(radius=8),
                            padding=ft.Padding.symmetric(horizontal=6, vertical=0),
                            elevation=0,
                        ),
                    )
                level_buttons.append(btn)
            extra.append(ft.Row(
                [ft.Container(width=22), *level_buttons],
                spacing=5, run_spacing=5, wrap=not compact,
            ))
            height += 33

        if data.get("error"):
            extra.append(ft.Text(render(data["error"]), size=11, color=COLOR_HOME_MUTED))
            height += 20

        strip = self._strip(
            ft.Icons.HEADPHONES, t("noise.title"),
            [ft.Row(mode_buttons, spacing=5, expand=True)],
            busy=busy, extra_rows=extra,
        )
        return [strip], height

    def _latency(self, session, data):
        current = data.get("mode")
        enabled = data.get("enabled")
        expected = {"off": False, "on": True}.get(current)
        status = ""
        if enabled is None or enabled != expected:
            status = t("latency.unknown") if enabled is None else t("tray.on" if enabled else "tray.off")
        lead_tooltip = f"{t('latency.title')} · {status}" if status else t("latency.title")

        buttons = [
            self._icon_choice(
                _LATENCY_MODE_ICONS[mode],
                t("latency." + mode),
                self._request(session, "latency", "mode", mode=mode),
                selected=mode == current,
            )
            for mode in ("off", "auto", "on")
        ]
        extra = []
        height = 48
        if data.get("error"):
            extra.append(ft.Text(render(data["error"]), size=11, color=COLOR_HOME_MUTED))
            height += 20

        strip = self._strip(
            ft.Icons.SPORTS_ESPORTS, lead_tooltip,
            [ft.Row(buttons, spacing=5, expand=True)],
            extra_rows=extra,
        )
        return [strip], height

    @staticmethod
    def _resolve_eq_icon(icon_key: str):
        if isinstance(icon_key, str) and icon_key.startswith("hw:"):
            try:
                return _EQ_PROFILE_ICONS.get(int(icon_key[3:]), ft.Icons.GRAPHIC_EQ)
            except ValueError:
                return ft.Icons.GRAPHIC_EQ
        return _EQ_ICON_KEYS.get(icon_key, ft.Icons.GRAPHIC_EQ)

    def _eq(self, session, data):
        current = data.get("current")
        enabled = bool(data.get("enabled", False))
        busy = bool(data.get("busy"))
        items = data.get("items")
        if items is not None:
            entries = [
                (
                    item["id"],
                    item["label"],
                    self._resolve_eq_icon(item.get("icon", "")),
                    self._request(session, "eq", "select", profile_id=item["id"]),
                    item["id"] == current,
                )
                for item in items
            ]
        else:
            entries = [
                (
                    p,
                    t("eq." + PROFILE_KEYS[p]),
                    _EQ_PROFILE_ICONS.get(p, ft.Icons.GRAPHIC_EQ),
                    self._request(session, "eq", "profile", profile=p),
                    p == current,
                )
                for p in data.get("profiles", ())
                if p in PROFILE_KEYS
            ]
        buttons = [
            self._icon_choice(
                icon,
                label,
                callback,
                selected=selected,
                enabled=enabled,
                expand=True,
                height=34,
            )
            for _, label, icon, callback, selected in entries
        ]
        button_rows = [
            ft.Row(buttons[i:i + 5], spacing=5)
            for i in range(0, len(buttons), 5)
        ] or [ft.Row([], spacing=5)]
        extra = []
        rows = len(button_rows)
        height = 14 + rows * 39
        if data.get("error"):
            extra.append(ft.Text(render(data["error"]), size=11, color=COLOR_HOME_MUTED))
            height += 20

        strip = self._strip(
            ft.Icons.GRAPHIC_EQ, t("eq.title"),
            [ft.Column(button_rows, spacing=5, tight=True, expand=True)],
            busy=busy, extra_rows=extra,
        )
        return [strip], height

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
                cells.append(ft.Container(width=1, height=26, bgcolor=COLOR_HOME_BORDER))
            cells.append(ft.Container(indicator, expand=True, alignment=ft.Alignment.CENTER))
        return ft.Container(
            ft.Row(cells, spacing=4),
            padding=ft.Padding.symmetric(horizontal=6, vertical=4),
            border_radius=12,
            bgcolor=COLOR_HOME_CONTROL,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
        )

    def present(self, state, name, image_path):
        connected = bool(state.get("connected"))
        self.title_text.value = state.get("name") or name or "Mi Buds Client"
        self.title_text.tooltip = self.title_text.value
        status_label = t("tray.connected" if connected else "tray.disconnected")
        self._status_dot.bgcolor = COLOR_HOME_BATTERY if connected else COLOR_HOME_MUTED
        self._status_dot.tooltip = status_label
        if self._image_path != image_path:
            self._image_path = image_path
            self._image.set_catalog_image(image_path)
        self._open.tooltip = str(t("tray.open"))
        self._quit.tooltip = str(t("tray.quit"))
        session, language = state.get("session"), get_language()
        controls = []
        body_height = 0
        if connected:
            controls.append(self._battery(state))
            body_height += 78
        noise, eq = state.get("noise", {}), state.get("eq", {})
        sections = (
            ("noise", noise if noise.get("modes") else None, self._noise),
            ("latency", state.get("latency") if state.get("latency_available") else None, self._latency),
            ("eq", eq if eq.get("visible") else None, self._eq),
        )
        for key, data, build in sections:
            allow_disconnected = key == "eq" and isinstance(data, dict) and data.get("source") == "software"
            signature = (session, language, data) if (connected or allow_disconnected) and data is not None else None
            if signature != self._previous.get(key):
                self._previous[key] = signature
                if signature:
                    built, section_height = build(session, data)
                    self._sections[key] = built
                    self._section_heights[key] = section_height
                else:
                    self._sections[key] = []
                    self._section_heights[key] = 0
            section_controls = self._sections.get(key, ())
            if section_controls:
                controls.extend(section_controls)
                body_height += self._section_heights.get(key, 0) + 6
        self.body.controls = controls
        self.body.visible = bool(controls)
        self.content.controls[1].visible = bool(controls)
        # Compact header (38px) + padding/border (22px) + divider/gaps (~24px).
        height = (84 + body_height) if controls else 64
        return min(height, TRAY_PANEL_HEIGHT)
