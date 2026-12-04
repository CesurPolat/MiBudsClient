"""Flet canvas time-series line chart for earbud battery history."""

from datetime import datetime
import time
from typing import Callable

import flet as ft
import flet.canvas as cv

from app.i18n import t
from app.ui.constants import (
    COLOR_BATTERY_LOW,
    COLOR_BG,
    COLOR_HOME_BATTERY,
    COLOR_HOME_BORDER,
    COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED_BORDER,
    COLOR_HOME_SURFACE,
    COLOR_HOME_SURFACE_TOP,
    COLOR_TEXT_PRIMARY,
)

from .history import BatterySample
from .stream import battery_state
from .view import BATTERY_LOW_THRESHOLD

SERIES_COLOR_LEFT = COLOR_HOME_SELECTED_BORDER
SERIES_COLOR_RIGHT = COLOR_HOME_BATTERY
SERIES_COLOR_CASE = "#F5A623"
SERIES_COLOR_DEVICE = COLOR_HOME_BATTERY

_GRID_COLOR = "#252D36"
_CROSSHAIR_COLOR = "#66FFFFFF"
_LABEL_COLOR = COLOR_HOME_MUTED
_PAD_LEFT = 36.0
_PAD_RIGHT = 12.0
_PAD_TOP = 10.0
_PAD_BOTTOM = 22.0
_TOOLTIP_ESTIMATED_WIDTH = 126.0


def _format_tick(ts: float, window_seconds: float) -> str:
    dt = datetime.fromtimestamp(ts)
    if window_seconds > 24 * 3600:
        return dt.strftime("%d/%m")
    return dt.strftime("%H:%M")


def _format_hover_time(ts: float, window_seconds: float) -> str:
    dt = datetime.fromtimestamp(ts)
    if window_seconds > 24 * 3600:
        return dt.strftime("%d/%m %H:%M")
    return dt.strftime("%H:%M")


def _compact_segment(
    segment: list[tuple[float, float, int, bool]],
) -> list[tuple[float, float, int, bool]]:
    """Drop intermediate points whose percentage matches the previous kept point."""
    if len(segment) <= 2:
        return segment
    compacted = [segment[0]]
    for point in segment[1:-1]:
        if point[2] != compacted[-1][2]:
            compacted.append(point)
    compacted.append(segment[-1])
    return compacted


class BatteryHistoryChart(ft.Container):
    """Responsive vector line chart rendered with Flet's built-in Canvas."""

    def __init__(self, *, on_resize_redraw: Callable[[], None] = lambda: None):
        self._on_redraw = on_resize_redraw
        self._samples: list[BatterySample] = []
        self._window_seconds: float = 24 * 3600
        self._visible_series: dict[str, bool] = {"left": True, "right": True, "case": True}
        self._single_body = False
        self._has_any_history = False
        self._canvas_width = 380.0
        self._canvas_height = 186.0
        self._plotted_samples: list[tuple[float, BatterySample]] = []
        self._hovered_index: int | None = None

        self._canvas = cv.Canvas(
            shapes=[],
            expand=True,
            on_resize=self._handle_resize,
        )
        self._gesture = ft.GestureDetector(
            content=self._canvas,
            on_hover=self._handle_hover,
            on_exit=self._handle_exit,
            hover_interval=35,
            expand=True,
        )
        self._tooltip_rows = ft.Column(spacing=3, tight=True)
        self._tooltip_box = ft.Container(
            content=self._tooltip_rows,
            left=0,
            top=8,
            padding=ft.Padding.symmetric(horizontal=9, vertical=6),
            border_radius=10,
            bgcolor=COLOR_BG,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
            shadow=ft.BoxShadow(blur_radius=12, color="#66000000", offset=ft.Offset(0, 4)),
            visible=False,
            ignore_interactions=True,
        )
        self._empty_text = ft.Text(
            t("battery.history_empty"),
            color=COLOR_HOME_MUTED,
            size=12,
            text_align=ft.TextAlign.CENTER,
        )
        self._empty_state = ft.Container(
            content=ft.Column(
                [
                    ft.Icon(ft.Icons.SHOW_CHART, size=28, color=COLOR_HOME_MUTED),
                    self._empty_text,
                ],
                spacing=8,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
                tight=True,
            ),
            alignment=ft.Alignment.CENTER,
            expand=True,
            visible=True,
        )

        super().__init__(
            content=ft.Stack([self._gesture, self._tooltip_box, self._empty_state], expand=True),
            height=210,
            padding=12,
            border_radius=16,
            bgcolor=COLOR_HOME_SURFACE,
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=[COLOR_HOME_SURFACE_TOP, COLOR_HOME_SURFACE],
            ),
            border=ft.Border.all(1, COLOR_HOME_BORDER),
        )

    def _handle_resize(self, e: cv.CanvasResizeEvent) -> None:
        width = float(getattr(e, "width", 0) or 0)
        height = float(getattr(e, "height", 0) or 0)
        if width <= 0 or height <= 0:
            return
        if abs(width - self._canvas_width) < 1 and abs(height - self._canvas_height) < 1:
            return
        self._canvas_width = width
        self._canvas_height = height
        self._hovered_index = None
        self._tooltip_box.visible = False
        self._redraw()
        self._on_redraw()

    def _handle_hover(self, e: ft.HoverEvent) -> None:
        if not self._plotted_samples:
            return
        pos = getattr(e, "local_position", None)
        if pos is None:
            return
        pointer_x = float(pos.x)
        if pointer_x < _PAD_LEFT - 8 or pointer_x > self._canvas_width - _PAD_RIGHT + 8:
            if self._hovered_index is not None:
                self._clear_hover()
            return

        nearest_idx = min(
            range(len(self._plotted_samples)),
            key=lambda i: abs(self._plotted_samples[i][0] - pointer_x),
        )
        if nearest_idx == self._hovered_index:
            return
        self._hovered_index = nearest_idx
        self._redraw()
        self._on_redraw()

    def _handle_exit(self, _e) -> None:
        if self._hovered_index is not None:
            self._clear_hover()

    def _clear_hover(self) -> None:
        self._hovered_index = None
        self._tooltip_box.visible = False
        self._redraw()
        self._on_redraw()

    def set_data(
        self,
        samples: list[BatterySample],
        *,
        window_seconds: float,
        visible_series: dict[str, bool],
        single_body: bool,
        has_any_history: bool,
    ) -> None:
        self._samples = list(samples)
        self._window_seconds = float(window_seconds)
        self._visible_series = dict(visible_series)
        self._single_body = bool(single_body)
        self._has_any_history = bool(has_any_history)
        if self._hovered_index is not None and self._hovered_index >= len(self._samples):
            self._hovered_index = None
        self._redraw()

    def _active_series(self) -> list[tuple[str, str, str]]:
        if self._single_body:
            if not self._visible_series.get("left", True):
                return []
            return [("left", SERIES_COLOR_DEVICE, "battery.device")]
        candidates = (
            ("left", SERIES_COLOR_LEFT, "battery.left"),
            ("right", SERIES_COLOR_RIGHT, "battery.right"),
            ("case", SERIES_COLOR_CASE, "battery.case"),
        )
        return [
            (name, color, label_key)
            for name, color, label_key in candidates
            if self._visible_series.get(name, True)
        ]

    def _update_tooltip(self, sample_x: float, sample: BatterySample, active_series: list[tuple[str, str, str]]) -> None:
        rows: list[ft.Control] = [
            ft.Text(
                _format_hover_time(sample.ts, self._window_seconds),
                size=10,
                color=COLOR_HOME_MUTED,
                weight="w500",
                no_wrap=True,
            )
        ]
        has_value = False
        for series_name, color, label_key in active_series:
            state = battery_state(getattr(sample, series_name))
            if state is None:
                continue
            has_value = True
            percent, charging = state
            low = percent <= BATTERY_LOW_THRESHOLD and not charging
            row_controls: list[ft.Control] = [
                ft.Container(width=7, height=7, border_radius=4, bgcolor=color),
                ft.Text(t(label_key), size=11, color=COLOR_HOME_MUTED, no_wrap=True),
            ]
            if charging:
                row_controls.append(ft.Icon(ft.Icons.BOLT, size=11, color=COLOR_TEXT_PRIMARY))
            row_controls.append(
                ft.Text(
                    f"%{percent}",
                    size=11,
                    weight="w600",
                    color=COLOR_BATTERY_LOW if low else COLOR_TEXT_PRIMARY,
                    no_wrap=True,
                )
            )
            rows.append(
                ft.Row(
                    row_controls,
                    spacing=5,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

        if not has_value:
            self._tooltip_box.visible = False
            return

        self._tooltip_rows.controls = rows
        if sample_x + 12 + _TOOLTIP_ESTIMATED_WIDTH <= self._canvas_width:
            left = sample_x + 10
        else:
            left = max(_PAD_LEFT, sample_x - _TOOLTIP_ESTIMATED_WIDTH - 10)
        self._tooltip_box.left = left
        self._tooltip_box.top = _PAD_TOP
        self._tooltip_box.visible = True

    def _redraw(self) -> None:
        width = max(120.0, self._canvas_width)
        height = max(100.0, self._canvas_height)
        plot_left = _PAD_LEFT
        plot_right = max(plot_left + 20.0, width - _PAD_RIGHT)
        plot_top = _PAD_TOP
        plot_bottom = max(plot_top + 20.0, height - _PAD_BOTTOM)
        plot_w = plot_right - plot_left
        plot_h = plot_bottom - plot_top

        shapes: list[cv.Shape] = []
        grid_paint = ft.Paint(color=_GRID_COLOR, stroke_width=1, style=ft.PaintingStyle.STROKE)
        label_style = ft.TextStyle(size=10, color=_LABEL_COLOR)

        for pct in (0, 25, 50, 75, 100):
            y = plot_bottom - (pct / 100.0) * plot_h
            shapes.append(cv.Line(plot_left, y, plot_right, y, paint=grid_paint))
            if pct in (0, 50, 100):
                shapes.append(
                    cv.Text(
                        plot_left - 6,
                        y,
                        f"{pct}%",
                        style=label_style,
                        alignment=ft.Alignment.CENTER_RIGHT,
                    )
                )

        if not self._samples:
            self._plotted_samples = []
            self._hovered_index = None
            self._tooltip_box.visible = False
            self._empty_text.value = t(
                "battery.history_empty_range" if self._has_any_history else "battery.history_empty"
            )
            self._empty_state.visible = True
            self._canvas.shapes = shapes
            return

        self._empty_state.visible = False

        now = max(time.time(), self._samples[-1].ts)
        start_ts = now - self._window_seconds
        span = max(1.0, now - start_ts)

        tick_count = 4 if plot_w >= 240 else 3
        for idx in range(tick_count):
            ratio = idx / (tick_count - 1)
            tick_ts = start_ts + span * ratio
            x = plot_left + plot_w * ratio
            if idx == 0:
                align = ft.Alignment.TOP_LEFT
            elif idx == tick_count - 1:
                align = ft.Alignment.TOP_RIGHT
            else:
                align = ft.Alignment.TOP_CENTER
            shapes.append(
                cv.Text(
                    x,
                    plot_bottom + 5,
                    _format_tick(tick_ts, self._window_seconds),
                    style=label_style,
                    alignment=align,
                )
            )

        self._plotted_samples = [
            (
                plot_left + ((min(max(sample.ts, start_ts), now) - start_ts) / span) * plot_w,
                sample,
            )
            for sample in self._samples
        ]

        active_series = self._active_series()
        gap_threshold = max(3600.0, self._window_seconds * 0.35)

        for series_name, color, _label_key in active_series:
            segments: list[list[tuple[float, float, int, bool]]] = []
            bridges: list[tuple[tuple[float, float], tuple[float, float]]] = []
            current: list[tuple[float, float, int, bool]] = []
            prev_ts: float | None = None
            prev_xy: tuple[float, float] | None = None
            saw_gap = False

            for x, sample in self._plotted_samples:
                if sample.gap:
                    saw_gap = True

                raw = getattr(sample, series_name)
                state = battery_state(raw)
                if state is None:
                    saw_gap = True
                    continue

                if prev_ts is not None and (sample.ts - prev_ts) > gap_threshold:
                    saw_gap = True

                percent, charging = state
                y = plot_bottom - (percent / 100.0) * plot_h

                if prev_xy is not None and saw_gap:
                    if current:
                        segments.append(_compact_segment(current))
                        current = []
                    bridges.append((prev_xy, (x, y)))

                current.append((x, y, percent, charging))
                prev_ts = sample.ts
                prev_xy = (x, y)
                saw_gap = False

            if current:
                segments.append(_compact_segment(current))

            line_paint = ft.Paint(
                color=color,
                stroke_width=2.2,
                style=ft.PaintingStyle.STROKE,
                stroke_cap=ft.StrokeCap.ROUND,
                stroke_join=ft.StrokeJoin.ROUND,
            )
            dashed_color = f"#99{color[1:]}" if color.startswith("#") and len(color) == 7 else color
            dashed_paint = ft.Paint(
                color=dashed_color,
                stroke_width=1.6,
                style=ft.PaintingStyle.STROKE,
                stroke_cap=ft.StrokeCap.ROUND,
                stroke_dash_pattern=[5, 4],
            )
            dot_paint = ft.Paint(color=color, style=ft.PaintingStyle.FILL)
            ring_paint = ft.Paint(color=color, stroke_width=1.4, style=ft.PaintingStyle.STROKE)

            for (x1, y1), (x2, y2) in bridges:
                shapes.append(cv.Line(x1, y1, x2, y2, paint=dashed_paint))

            for segment in segments:
                if len(segment) >= 2:
                    elements: list[cv.Path.PathElement] = [cv.Path.MoveTo(segment[0][0], segment[0][1])]
                    for x, y, _, _ in segment[1:]:
                        elements.append(cv.Path.LineTo(x, y))
                    shapes.append(cv.Path(elements=elements, paint=line_paint))

                if len(segment) == 1:
                    x, y, _, charging = segment[0]
                    shapes.append(cv.Circle(x, y, 3.5, paint=dot_paint))
                    if charging:
                        shapes.append(cv.Circle(x, y, 6.0, paint=ring_paint))
                else:
                    if len(segment) <= 16:
                        for x, y, _, _ in segment[:-1]:
                            shapes.append(cv.Circle(x, y, 2.5, paint=dot_paint))
                    last_x, last_y, _, last_charging = segment[-1]
                    shapes.append(cv.Circle(last_x, last_y, 3.5, paint=dot_paint))
                    if last_charging:
                        shapes.append(cv.Circle(last_x, last_y, 6.0, paint=ring_paint))

        if self._hovered_index is not None and 0 <= self._hovered_index < len(self._plotted_samples):
            hover_x, hover_sample = self._plotted_samples[self._hovered_index]
            shapes.append(
                cv.Line(
                    hover_x,
                    plot_top,
                    hover_x,
                    plot_bottom,
                    paint=ft.Paint(color=_CROSSHAIR_COLOR, stroke_width=1, style=ft.PaintingStyle.STROKE),
                )
            )
            for series_name, color, _label_key in active_series:
                state = battery_state(getattr(hover_sample, series_name))
                if state is None:
                    continue
                percent, _charging = state
                hy = plot_bottom - (percent / 100.0) * plot_h
                shapes.append(
                    cv.Circle(
                        hover_x,
                        hy,
                        5.0,
                        paint=ft.Paint(color=color, style=ft.PaintingStyle.FILL),
                    )
                )
                shapes.append(
                    cv.Circle(
                        hover_x,
                        hy,
                        7.5,
                        paint=ft.Paint(color="white", stroke_width=1.4, style=ft.PaintingStyle.STROKE),
                    )
                )
            self._update_tooltip(hover_x, hover_sample, active_series)
        else:
            self._tooltip_box.visible = False

        self._canvas.shapes = shapes
