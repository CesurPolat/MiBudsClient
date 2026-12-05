"""Home noise controls backed only by device-confirmed state."""
import math

import flet as ft

from app.i18n import t, render
from app.ui.constants import COLOR_DISABLED, COLOR_TEXT_PRIMARY, ICON_BORDER_RADIUS
from app.ui.constants import HOME_CONTROL_HEADER_HEIGHT
from app.ui.constants import (
    COLOR_HOME_CONTROL, COLOR_HOME_BORDER, COLOR_HOME_SELECTED,
    COLOR_HOME_SELECTED_BORDER,
)

from .controller import NoiseSettingsController
from .protocol import NoiseCapabilities, wear_requirement


class NoiseSettings:
    @classmethod
    def for_device(cls, controller, publish, on_update):
        panel = cls(on_update=on_update)
        actions = NoiseSettingsController(controller, panel, publish)
        panel._on_action = actions.action
        return panel

    def __init__(self, on_action=None, on_update=lambda: None):
        self._on_action, self._on_update = on_action, on_update
        self.capabilities = NoiseCapabilities()
        self._connected = self._backend_enabled = self._busy = False
        self._token = 0
        self._session = self._state = self._error = self._adaptive_error = None
        self._pending = {}
        self._operation = None
        self._preview = None
        self._last_anc_manual = None
        self.quick_status = ft.Text(size=12, color=COLOR_DISABLED, visible=False)
        self.retry_button = ft.TextButton(t("connection.retry"), visible=False,
                                         on_click=lambda _: self._act("read"))
        self.quick_mode_buttons = {}
        self._mode_icons, self._mode_progress = {}, {}
        for mode, icon in ((0, ft.Icons.DO_NOT_DISTURB), (1, ft.Icons.HEADPHONES), (2, ft.Icons.HEARING)):
            self._mode_icons[mode] = ft.Icon(icon, size=20)
            self._mode_progress[mode] = ft.ProgressRing(
                width=20, height=20, stroke_width=2, color="#9BC7FF", visible=False,
                semantics_label=t("noise.working"))
            self.quick_mode_buttons[mode] = ft.Button(
                content=ft.Column([
                    ft.Stack([self._mode_icons[mode], self._mode_progress[mode]], width=20, height=20),
                    ft.Text(t("noise.mode_" + str(mode)), size=11, weight="w500",
                            text_align=ft.TextAlign.CENTER),
                ], spacing=4, tight=True, alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                height=76, expand=True, disabled=True,
                on_click=lambda _, value=mode: self._choose_mode(value))
        self.quick_mode = ft.Row(list(self.quick_mode_buttons.values()), spacing=6, disabled=True)
        self.quick_level = ft.Slider(
            min=0, max=1, value=0, height=40, disabled=True,
            active_color="#1976D2", inactive_color="#343A46", thumb_color="#DCEBFF",
            overlay_color="#224FC3F7", year_2023=True,
            padding=ft.Padding.symmetric(horizontal=6),
            on_change=self._preview_quick_level,
            on_change_end=self._select_quick_level)
        self.quick_level_label = ft.Text(size=11, color=COLOR_DISABLED,
                                         text_align=ft.TextAlign.CENTER)
        self.special_level_buttons = {}
        self._special_icons = {}
        self._special_progress = {}
        self._special_labels = {}
        for value, icon in ((3, ft.Icons.AUTO_AWESOME), (4, ft.Icons.AIR)):
            self._special_icons[value] = ft.Icon(icon, size=16)
            self._special_progress[value] = ft.ProgressRing(width=14, height=14, stroke_width=2,
                                                            visible=False, color="#9BC7FF",
                                                            semantics_label=t("noise.working"))
            label_key = "noise.anc_adaptive" if value == 3 else "noise.anc_wind"
            self._special_labels[value] = ft.Text(t(label_key), size=11)
            self.special_level_buttons[value] = ft.Button(
                content=ft.Row([
                    ft.Stack([self._special_icons[value], self._special_progress[value]],
                             width=16, height=16, alignment=ft.Alignment.CENTER),
                    self._special_labels[value],
                ], spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER),
                expand=True, height=36, visible=False,
                on_click=lambda _, level=value: self._select_special_level(level))
        self.special_level_controls = ft.Row(list(self.special_level_buttons.values()),
                                             spacing=6, visible=False)
        self._level_progress = ft.ProgressBar(height=2, color="#4FC3F7", bgcolor="transparent",
                                              opacity=0, semantics_label=t("noise.working"))
        self.quick_level_controls = ft.Container(
            content=ft.Column([self.quick_level, self._level_progress, self.quick_level_label],
                              spacing=0, tight=True,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            visible=False, padding=ft.Padding.only(top=4),
            theme=ft.Theme(slider_theme=ft.SliderTheme(
                track_height=4,
                active_tick_mark_color="#1976D2", inactive_tick_mark_color="#343A46",
                disabled_active_tick_mark_color="#1976D2", disabled_inactive_tick_mark_color="#343A46",
                disabled_active_track_color="#1976D2", disabled_inactive_track_color="#343A46",
                disabled_thumb_color="#9BC7FF")))
        self.quick_level_controls.dark_theme = self.quick_level_controls.theme
        self._header_icon = ft.Icon(ft.Icons.HEADPHONES, size=20, color=COLOR_TEXT_PRIMARY)
        self._read_progress = ft.ProgressRing(width=20, height=20, stroke_width=2, visible=False,
                                              color="#9BC7FF", semantics_label=t("noise.working"))
        self._quick_body = ft.Column([self.quick_mode], spacing=8, tight=True,
                                     horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.quick_controls = ft.Column([
            ft.ListTile(
                dense=True, min_height=44, height=HOME_CONTROL_HEADER_HEIGHT,
                content_padding=ft.Padding.symmetric(horizontal=8),
                leading=ft.Container(
                    content=ft.Stack([self._header_icon, self._read_progress], width=20, height=20),
                    bgcolor=COLOR_HOME_CONTROL, border_radius=ICON_BORDER_RADIUS, width=32, height=32,
                    alignment=ft.Alignment.CENTER),
                title=ft.Text(t("noise.title"), size=14, color=COLOR_TEXT_PRIMARY, weight="medium")),
            ft.Container(content=self._quick_body,
                padding=ft.Padding.only(left=8, right=8, bottom=6)),
        ], spacing=0, tight=True, visible=False, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    def set_connection(self, connected, backend_enabled=False):
        if (self._connected, self._backend_enabled) == (connected, backend_enabled):
            self._render()
            return
        self._connected, self._backend_enabled = connected, backend_enabled
        self._token += 1
        self._state = self._session = self._error = self._adaptive_error = None
        self._preview = self._last_anc_manual = None
        self._busy = False
        self._pending, self._operation = {}, None
        self._render()
        if connected and backend_enabled:
            self._act("read")

    def _act(self, operation, **kwargs):
        if self._connected and self._backend_enabled and not self._busy and self._on_action:
            if operation == "read" or self._state is not None:
                self._on_action(operation, **kwargs)

    def tray_state(self):
        """Copy confirmed state; pending writes never become checked values."""
        mode = self._state.mode if self._state else None
        effective_adaptive = self._state.effective_adaptive(self.capabilities) if self._state else None
        adaptive_switch = self.capabilities.adaptive_transport == "switch"
        return {
            "modes": self.capabilities.modes,
            "mode": mode,
            "level": self._state.level if self._state else None,
            "levels": tuple((level, render(self._level_text(mode, level)))
                            for level in self.capabilities.levels(mode))
                      if not (adaptive_switch and effective_adaptive is True) else (),
            "adaptive": effective_adaptive,
            "adaptive_transport": self.capabilities.adaptive_transport,
            "adaptive_can_toggle": bool(mode == 1 and adaptive_switch),
            "enabled": bool(self._connected and self._backend_enabled and not self._busy
                            and self._state is not None and not self._error),
            "busy": self._busy,
            "error": render(self._error or self._adaptive_error) if (self._error or self._adaptive_error) else "",
            "can_read": self._connected and self._backend_enabled and not self._busy,
        }

    def select_from_tray(self, operation, mode=None, level=None, enabled=None):
        if operation == "read":
            self._act("read")
            return
        if operation == "adaptive":
            if (not self._error and self._state and self._state.mode == 1
                    and self.capabilities.adaptive_transport == "switch"):
                target = (not bool(self._state.adaptive)) if enabled is None else bool(enabled)
                self._act("adaptive", enabled=target)
            return
        if (operation != "write" or self._error or not self._state
                or type(mode) is not int or mode not in self.capabilities.modes):
            return
        if level is None:
            self._choose_mode(mode)
        elif (mode == self._state.mode and type(level) is int
              and level in self.capabilities.levels(mode) and level != self._state.level):
            self._act("write", mode=mode, level=level)

    def _choose_mode(self, mode):
        if mode in self.capabilities.modes and self._state and mode != self._state.mode:
            self._act("write", mode=mode)
        self._render()

    def _level_text(self, mode, value):
        levels = self.capabilities.levels(mode)
        if value not in levels:
            return t("noise.unknown", code=value)
        key = self.capabilities.level_label_key(mode, value)
        return t(key) if key else t("noise.level_value", value=levels.index(value) + 1)

    def _slider_selection(self, value):
        levels = self.capabilities.slider_levels(self._state.mode) if self._state else ()
        try:
            value = float(value)
            if not math.isfinite(value) or not 0 <= value <= len(levels) - 1:
                raise ValueError("Invalid level position")
            index = math.floor(value + .5)
            current = levels.index(self._state.level) if self._state.level in levels else None
            # Continuous rendering removes all marks. Keep keyboard increments
            # useful even when the native slider moves less than one gear.
            if current is not None and index == current and value != current:
                index += 1 if value > current else -1
        except (TypeError, ValueError, OverflowError):
            return None
        return value, levels[index]

    def _preview_quick_level(self, event):
        if self.quick_level.disabled:
            return
        selection = self._slider_selection(event.control.value)
        if selection is None:
            return
        position, level = selection
        self._preview = (self._state.mode, position, level)
        text = self._level_text(self._state.mode, level)
        self.quick_level_label.value = text
        # Flet publishes this event's control changes; no device write on drag.

    def _select_quick_level(self, event):
        selection = self._slider_selection(event.control.value)
        self._preview = None
        if selection is None or self.quick_level.disabled:
            self._render()
            return
        _, level = selection
        if level != self._state.level:
            self._act("write", mode=self._state.mode, level=level)
        self._render()

    def _select_special_level(self, level):
        if not self._state or self._state.mode != 1:
            return
        if level == 3 and self.capabilities.adaptive_transport == "switch":
            self._act("adaptive", enabled=not bool(self._state.adaptive))
            self._render()
            return
        if level not in self.capabilities.special_levels(1):
            return
        if level == self._state.level:
            regular = self.capabilities.slider_levels(1)
            if not regular:
                return
            level = self._last_anc_manual if self._last_anc_manual in regular else regular[0]
        self._act("write", mode=1, level=level)
        self._render()

    def begin(self, operation, session, **pending):
        if not self._connected or not self._backend_enabled or self._busy:
            return None
        self._token += 1
        self._preview = None
        self._session, self._busy = session, True
        self._operation, self._pending = operation, pending
        if operation == "adaptive":
            self._adaptive_error = None
        else:
            self._error = None
        self._render()
        self._on_update()
        return self._token

    def complete(self, token, state, error=None):
        if token != self._token or not self._connected or not self._busy:
            return
        operation = self._operation
        self._busy = False
        self._preview = None
        if operation == "adaptive":
            # A failed 0025 query/write is bound to the adaptive control and
            # preserves the last real device state without locking all ANC.
            if state is not None:
                self._state = state
            self._adaptive_error = error
        elif operation == "write":
            if state is not None:
                self._state = state
            self._error = error
            if not error and state is not None:
                self._adaptive_error = state.adaptive_error
        else:
            self._state = None if error else state
            self._error = error
            self._adaptive_error = None if error else (state.adaptive_error if state else None)
        self._pending, self._operation = {}, None
        self._render()

    def notification(self, session, state):
        if self._connected and not self._busy and self._session == session:
            self._state, self._error, self._adaptive_error = state, None, state.adaptive_error
            self._render()

    def _render(self):
        enabled = self._connected and self._backend_enabled and not self._busy and self._state is not None and not self._error
        mode = self._state.mode if self._state else None
        level = self._state.level if self._state else None
        self.quick_mode.disabled = not enabled
        adaptive_switch = self.capabilities.adaptive_transport == "switch"
        adaptive_state = self._state.effective_adaptive(self.capabilities) if self._state else None
        adaptive_active = adaptive_state is True
        for value, button in self.quick_mode_buttons.items():
            selected = mode == value
            pending = self._busy and self._operation == "write" and "level" not in self._pending and self._pending.get("mode") == value
            button.visible = value in self.capabilities.modes
            button.disabled = not enabled
            self._mode_icons[value].visible = not pending
            self._mode_progress[value].visible = pending
            button.style = ft.ButtonStyle(
                bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL, color=COLOR_TEXT_PRIMARY,
                side=ft.BorderSide(1, COLOR_HOME_SELECTED_BORDER if selected or pending else COLOR_HOME_BORDER),
                shape=ft.RoundedRectangleBorder(radius=ICON_BORDER_RADIUS), padding=8, elevation=0)
        all_levels = self.capabilities.levels(mode)
        levels = self.capabilities.slider_levels(mode)
        special_levels = self.capabilities.special_levels(mode)
        if mode == 1 and level in levels:
            self._last_anc_manual = level
        has_slider = self.capabilities.has_slider()
        display_levels = levels if len(levels) > 1 else (
            self.capabilities.slider_levels(1) or self.capabilities.slider_levels(2)
        )
        self.quick_level.max = max(1, len(display_levels) - 1)
        # Pending is a local thumb position, not a confirmed device setting.
        display_level = (self._pending.get("level", level)
                         if self._busy and self._operation == "write" and self._pending.get("mode") == mode
                         else level)
        preview = self._preview if self._preview and self._preview[0] == mode and not self._busy else None
        if preview:
            display_level = preview[2]
        if preview:
            slider_pos = preview[1]
        elif display_level in levels:
            slider_pos = levels.index(display_level)
        elif self._last_anc_manual in display_levels:
            slider_pos = display_levels.index(self._last_anc_manual)
        else:
            slider_pos = 0
        self.quick_level.value = slider_pos
        special_active = mode == 1 and level in special_levels
        slider_live = mode in (1, 2) and len(levels) > 1 and level in levels and not adaptive_active and not special_active
        self.quick_level.disabled = not enabled or not slider_live
        self.quick_level.visible = self.quick_level_controls.visible = has_slider
        self.quick_level_controls.opacity = 1 if slider_live else .35
        text = (t("noise.mode_0") if mode == 0 else
                t("noise.anc_adaptive") if adaptive_switch and adaptive_active else
                self._level_text(mode, display_level) if display_level is not None else t("noise.level"))
        self.quick_level_label.value = text
        show_switch_adaptive = mode == 1 and adaptive_switch
        any_special_visible = False
        for value, button in self.special_level_buttons.items():
            if value == 3 and show_switch_adaptive:
                visible = True
                selected = adaptive_active
                pending = self._busy and self._operation == "adaptive"
                self._special_labels[3].value = t("noise.anc_adaptive") + (" —" if adaptive_state is None else "")
            else:
                visible = value in special_levels
                selected = level == value and visible
                pending = self._busy and self._pending.get("mode") == 1 and self._pending.get("level") == value
                if value == 3:
                    self._special_labels[3].value = t("noise.anc_adaptive")
            button.visible = visible
            any_special_visible = any_special_visible or visible
            button.disabled = not enabled
            self._special_icons[value].visible = not pending
            self._special_progress[value].visible = pending
            button.style = ft.ButtonStyle(
                bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL, color=COLOR_TEXT_PRIMARY,
                side=ft.BorderSide(1, COLOR_HOME_SELECTED_BORDER if selected or pending else COLOR_HOME_BORDER),
                shape=ft.RoundedRectangleBorder(radius=ICON_BORDER_RADIUS), padding=8, elevation=0)
        self.special_level_controls.visible = any_special_visible
        self._level_progress.opacity = 1 if self._busy and "level" in self._pending else 0
        self._read_progress.visible = self._busy and self._operation == "read"
        self._header_icon.visible = not self._read_progress.visible
        active_error = self._error or self._adaptive_error
        self.quick_status.color = "red" if active_error else COLOR_DISABLED
        self.quick_status.value = ""
        if self._connected and not self._backend_enabled:
            self.quick_status.value = t("noise.unvalidated")
        elif active_error:
            self.quick_status.value = render(active_error)
        elif self._state and (mode not in self.capabilities.modes or (mode in (1, 2) and level not in all_levels)):
            self.quick_status.value = t("noise.unknown", code=mode if mode not in self.capabilities.modes else level)
        self.quick_status.visible = bool(self.quick_status.value)
        wear_reason = wear_requirement(self.capabilities, self._state.wear if self._state else None, mode)
        if not self.quick_status.value and wear_reason:
            self.quick_status.value = t(wear_reason)
            self.quick_status.visible = True
        self.retry_button.visible = bool(self._error) and self._connected and self._backend_enabled
        self.retry_button.disabled = self._busy
        self._quick_body.controls = [self.quick_mode] + [
            control for control in (self.quick_level_controls, self.special_level_controls, self.quick_status, self.retry_button)
            if control.visible
        ]
