"""Battery history section shown in Settings."""

from datetime import datetime
import math
import threading
from typing import Callable

import flet as ft

from app.i18n import t
from app.preferences import (
    IDLE_DISCONNECT_MINUTES_OPTIONS,
    get_idle_disconnect_enabled,
    get_idle_disconnect_minutes,
)
from app.ui.components.setting_items import ToggleSettingItem
from app.ui.constants import (
    COLOR_BATTERY_LOW,
    COLOR_DIVIDER,
    COLOR_HOME_BATTERY,
    COLOR_HOME_BORDER,
    COLOR_HOME_CONTROL,
    COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED,
    COLOR_HOME_SELECTED_BORDER,
    COLOR_TEXT_PRIMARY,
)

from .chart import (
    BatteryHistoryChart,
    SERIES_COLOR_CASE,
    SERIES_COLOR_DEVICE,
    SERIES_COLOR_LEFT,
    SERIES_COLOR_RIGHT,
)
from .history import BatteryHistoryStore
from .stream import BATTERY_UNKNOWN, battery_state
from .view import BATTERY_LOW_THRESHOLD

TIME_RANGES = (
    ("6h", 6 * 3600, "battery.range_6h"),
    ("24h", 24 * 3600, "battery.range_24h"),
    ("7d", 7 * 24 * 3600, "battery.range_7d"),
)
DEFAULT_RANGE_KEY = "24h"


class BatterySection(ft.Container):
    """Settings section displaying persisted battery history as a line chart."""

    def __init__(
        self,
        history: BatteryHistoryStore | None = None,
        *,
        device_id: str | None = None,
        on_refresh: Callable[[], None] | None = None,
        on_idle_disconnect_change: Callable[[bool], None] | None = None,
        on_idle_minutes_change: Callable[[int], None] | None = None,
        on_update: Callable[[], None] = lambda: None,
    ):
        self._history = history if history is not None else BatteryHistoryStore()
        self._device_id = device_id
        self._on_refresh = on_refresh
        self._on_idle_disconnect_change = on_idle_disconnect_change
        self._on_idle_minutes_change = on_idle_minutes_change
        self._on_update = on_update
        self._connected = False
        self._single_body = False
        self._selected_range = DEFAULT_RANGE_KEY
        self._visible_series = {"left": True, "right": True, "case": True}
        self._idle_enabled = get_idle_disconnect_enabled()
        self._idle_minutes = get_idle_disconnect_minutes()
        self._refresh_pending = False
        self._refresh_turns = 0
        self._refresh_timer: threading.Timer | None = None

        self._range_buttons: dict[str, ft.Container] = {}
        range_controls: list[ft.Control] = []
        for key, _seconds, label_key in TIME_RANGES:
            text = ft.Text(t(label_key), size=11, weight="w500", no_wrap=True)
            btn = ft.Container(
                content=text,
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                border_radius=10,
                ink=True,
                on_click=lambda _e, rkey=key: self.select_range(rkey),
            )
            self._range_buttons[key] = btn
            range_controls.append(btn)

        self._refresh_icon = ft.Icon(
            ft.Icons.REFRESH,
            size=18,
            color=COLOR_HOME_MUTED,
            rotate=ft.Rotate(0),
            animate_rotation=ft.Animation(400, ft.AnimationCurve.EASE_OUT),
        )
        self._refresh_button = ft.Container(
            content=self._refresh_icon,
            padding=6,
            border_radius=10,
            tooltip=t("battery.check"),
            ink=True,
            on_click=self._on_refresh_click,
            disabled=True,
            opacity=0.4,
        )
        self._clear_button = ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE,
            icon_size=18,
            icon_color=COLOR_HOME_MUTED,
            tooltip=t("battery.clear_history"),
            on_click=self._on_clear_click,
            style=ft.ButtonStyle(padding=6),
        )

        top_bar = ft.Row(
            [
                ft.Row(range_controls, spacing=6, wrap=True),
                ft.Row([self._refresh_button, self._clear_button], spacing=2, tight=True),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self._legend_chips: dict[str, ft.Container] = {}
        self._legend_dots: dict[str, ft.Container] = {}
        self._legend_labels: dict[str, ft.Text] = {}
        self._legend_values: dict[str, ft.Text] = {}
        self._legend_bolts: dict[str, ft.Icon] = {}

        legend_specs = (
            ("left", "battery.left", SERIES_COLOR_LEFT),
            ("right", "battery.right", SERIES_COLOR_RIGHT),
            ("case", "battery.case", SERIES_COLOR_CASE),
        )
        legend_controls: list[ft.Control] = []
        for key, label_key, color in legend_specs:
            dot = ft.Container(width=8, height=8, border_radius=4, bgcolor=color)
            label = ft.Text(t(label_key), size=11, color=COLOR_HOME_MUTED, no_wrap=True)
            bolt = ft.Icon(ft.Icons.BOLT, size=12, color=COLOR_TEXT_PRIMARY, visible=False)
            value = ft.Text("\u2014", size=12, weight="w600", color=COLOR_TEXT_PRIMARY, no_wrap=True)
            chip = ft.Container(
                content=ft.Row(
                    [dot, label, bolt, value],
                    spacing=5,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                border_radius=12,
                bgcolor=COLOR_HOME_CONTROL,
                border=ft.Border.all(1, COLOR_HOME_BORDER),
                ink=True,
                on_click=lambda _e, skey=key: self.toggle_series(skey),
            )
            self._legend_chips[key] = chip
            self._legend_dots[key] = dot
            self._legend_labels[key] = label
            self._legend_bolts[key] = bolt
            self._legend_values[key] = value
            legend_controls.append(chip)

        self._legend_row = ft.Row(
            legend_controls,
            spacing=8,
            run_spacing=8,
            wrap=True,
            opacity=1.0,
            animate_opacity=200,
        )

        self._chart = BatteryHistoryChart(on_resize_redraw=self._on_update)
        self._updated_text = ft.Text("", size=11, color=COLOR_HOME_MUTED, visible=False)

        self.idle_disconnect_item = ToggleSettingItem(
            ft.Icons.POWER_SETTINGS_NEW,
            "blue_grey_700",
            t("battery.idle_disconnect_title"),
            value=self._idle_enabled,
            on_change=self._on_idle_toggle,
        )
        self._idle_desc = ft.Text(
            t("battery.idle_disconnect_desc"),
            size=11,
            color=COLOR_HOME_MUTED,
        )
        self._idle_minute_buttons: dict[int, ft.Container] = {}
        minute_controls: list[ft.Control] = []
        for minutes in IDLE_DISCONNECT_MINUTES_OPTIONS:
            label = ft.Text(t("battery.idle_minutes", minutes=minutes), size=11, weight="w500", no_wrap=True)
            btn = ft.Container(
                content=label,
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                border_radius=10,
                ink=True,
                on_click=lambda _e, mins=minutes: self.select_idle_minutes(mins),
            )
            self._idle_minute_buttons[minutes] = btn
            minute_controls.append(btn)

        self._idle_options = ft.Container(
            content=ft.Column(
                [
                    self._idle_desc,
                    ft.Row(minute_controls, spacing=6, wrap=True),
                ],
                spacing=8,
            ),
            padding=ft.Padding.only(left=8, right=8, bottom=4),
            visible=self._idle_enabled,
        )

        super().__init__(
            content=ft.Column(
                [
                    top_bar,
                    self._legend_row,
                    self._chart,
                    self._updated_text,
                    ft.Divider(height=1, color=COLOR_DIVIDER),
                    self.idle_disconnect_item,
                    self._idle_options,
                ],
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=0,
        )
        self._render_range_buttons()
        self._render_idle_minute_buttons()
        self._render_legend_styles()
        self.refresh()

    def _window_seconds(self) -> float:
        for key, seconds, _label in TIME_RANGES:
            if key == self._selected_range:
                return float(seconds)
        return float(24 * 3600)

    def _series_color(self, key: str) -> str:
        if key == "left":
            return SERIES_COLOR_DEVICE if self._single_body else SERIES_COLOR_LEFT
        if key == "right":
            return SERIES_COLOR_RIGHT
        return SERIES_COLOR_CASE

    def _render_range_buttons(self) -> None:
        for key, btn in self._range_buttons.items():
            selected = key == self._selected_range
            btn.bgcolor = COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL
            btn.border = ft.Border.all(
                1, COLOR_HOME_SELECTED_BORDER if selected else COLOR_HOME_BORDER
            )
            text = btn.content
            text.color = "white" if selected else COLOR_HOME_MUTED
            text.weight = "w600" if selected else "w500"

    def _render_idle_minute_buttons(self) -> None:
        for minutes, btn in self._idle_minute_buttons.items():
            selected = minutes == self._idle_minutes
            btn.bgcolor = COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL
            btn.border = ft.Border.all(
                1, COLOR_HOME_SELECTED_BORDER if selected else COLOR_HOME_BORDER
            )
            text = btn.content
            text.color = "white" if selected else COLOR_HOME_MUTED
            text.weight = "w600" if selected else "w500"

    def _on_idle_toggle(self, e) -> None:
        self._idle_enabled = bool(e.control.value)
        self._idle_options.visible = self._idle_enabled
        if self._on_idle_disconnect_change is not None:
            self._on_idle_disconnect_change(self._idle_enabled)
        self._on_update()

    def select_idle_minutes(self, minutes: int) -> None:
        if minutes == self._idle_minutes or minutes not in self._idle_minute_buttons:
            return
        self._idle_minutes = minutes
        self._render_idle_minute_buttons()
        if self._on_idle_minutes_change is not None:
            self._on_idle_minutes_change(minutes)
        self._on_update()

    def _render_legend_styles(self) -> None:
        for key, chip in self._legend_chips.items():
            active = self._visible_series.get(key, True)
            color = self._series_color(key)
            self._legend_dots[key].bgcolor = color if active else COLOR_HOME_MUTED
            chip.opacity = 1.0 if active else 0.45
            chip.border = ft.Border.all(1, color if active else COLOR_HOME_BORDER)

    def select_range(self, range_key: str) -> None:
        if range_key == self._selected_range or range_key not in self._range_buttons:
            return
        self._selected_range = range_key
        self._render_range_buttons()
        self.refresh()
        self._on_update()

    def toggle_series(self, series_key: str) -> None:
        if series_key not in self._visible_series:
            return
        self._visible_series[series_key] = not self._visible_series[series_key]
        self._render_legend_styles()
        self.refresh()
        self._on_update()

    def _cancel_refresh_timer(self) -> None:
        if self._refresh_timer is not None:
            self._refresh_timer.cancel()
            self._refresh_timer = None

    def _reset_refresh_feedback(self) -> None:
        self._cancel_refresh_timer()
        self._refresh_pending = False
        self._refresh_icon.icon = ft.Icons.REFRESH
        self._refresh_icon.color = COLOR_HOME_MUTED
        self._legend_row.opacity = 1.0
        self._on_update()

    def _on_refresh_click(self, _e) -> None:
        if self._on_refresh is None or not self._connected or self._refresh_pending:
            return
        self._cancel_refresh_timer()
        self._refresh_pending = True
        self._refresh_turns += 1
        self._refresh_icon.icon = ft.Icons.REFRESH
        self._refresh_icon.color = COLOR_HOME_SELECTED_BORDER
        self._refresh_icon.rotate = ft.Rotate(self._refresh_turns * 2 * math.pi)
        self._legend_row.opacity = 0.45
        self._on_update()
        self._refresh_timer = threading.Timer(4.0, self._reset_refresh_feedback)
        self._refresh_timer.daemon = True
        self._refresh_timer.start()
        self._on_refresh()

    def notify_refreshed(self) -> None:
        """Show a brief confirmation effect when a manual refresh completes."""
        if not self._refresh_pending:
            return
        self._cancel_refresh_timer()
        self._refresh_pending = False
        self._legend_row.opacity = 1.0
        self._refresh_icon.icon = ft.Icons.CHECK
        self._refresh_icon.color = COLOR_HOME_BATTERY
        self._refresh_timer = threading.Timer(1.1, self._reset_refresh_feedback)
        self._refresh_timer.daemon = True
        self._refresh_timer.start()

    def _on_clear_click(self, _e) -> None:
        self._history.clear(self._device_id)
        self.refresh()
        self._on_update()

    def set_connected(self, connected: bool) -> None:
        self._connected = bool(connected)
        enabled = self._connected and self._on_refresh is not None
        self._refresh_button.disabled = not enabled
        self._refresh_button.opacity = 1.0 if enabled else 0.4
        if not enabled and self._refresh_pending:
            self._cancel_refresh_timer()
            self._refresh_pending = False
            self._refresh_icon.icon = ft.Icons.REFRESH
            self._refresh_icon.color = COLOR_HOME_MUTED
            self._legend_row.opacity = 1.0

    def set_device(self, device_id: str | None) -> None:
        if device_id == self._device_id:
            return
        self._device_id = device_id
        self.refresh()

    def set_single_body(self, single: bool) -> None:
        single = bool(single)
        if single == self._single_body:
            return
        self._single_body = single
        self._legend_labels["left"].value = t("battery.device" if single else "battery.left")
        self._legend_chips["right"].visible = not single
        self._legend_chips["case"].visible = not single
        self._render_legend_styles()
        self.refresh()

    def refresh(self) -> None:
        window = self._window_seconds()
        samples = self._history.samples(self._device_id, window_seconds=window)
        has_any = self._history.has_any_samples(self._device_id)
        latest = self._history.latest(self._device_id)

        self._clear_button.disabled = not has_any

        for key in ("left", "right", "case"):
            raw = getattr(latest, key) if latest is not None else BATTERY_UNKNOWN
            state = battery_state(raw)
            if state is None:
                self._legend_values[key].value = "\u2014"
                self._legend_values[key].color = COLOR_TEXT_PRIMARY
                self._legend_bolts[key].visible = False
            else:
                percent, charging = state
                low = percent <= BATTERY_LOW_THRESHOLD and not charging
                self._legend_values[key].value = f"%{percent}"
                self._legend_values[key].color = COLOR_BATTERY_LOW if low else COLOR_TEXT_PRIMARY
                self._legend_bolts[key].visible = charging

        if latest is not None:
            formatted = datetime.fromtimestamp(latest.ts).strftime("%H:%M")
            self._updated_text.value = t("battery.last_updated", time=formatted)
            self._updated_text.visible = True
        else:
            self._updated_text.visible = False

        self._chart.set_data(
            samples,
            window_seconds=window,
            visible_series=self._visible_series,
            single_body=self._single_body,
            has_any_history=has_any,
        )
