"""Home quick toggle card and Settings detail section for Spatial Audio."""
import flet as ft

from app.i18n import render, t
from app.ui.components.setting_items import ToggleSettingItem
from app.ui.constants import (
    COLOR_DISABLED,
    COLOR_DIVIDER,
    COLOR_HOME_BORDER,
    COLOR_HOME_CONTROL,
    COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED,
    COLOR_HOME_SELECTED_BORDER,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    HOME_CONTROL_HEADER_HEIGHT,
    ICON_BORDER_RADIUS,
)

from .controller import SpatialSettingsController
from .protocol import (
    AUDIO_MODE_DOLBY,
    AUDIO_MODE_LABEL_KEYS,
    PREFERENCE_HIGH_QUALITY,
    PREFERENCE_LOW_LATENCY,
    SCENE_LABEL_KEYS,
    SpatialCapabilities,
)


def _choice_button_style(selected: bool, pending: bool = False) -> ft.ButtonStyle:
    return ft.ButtonStyle(
        bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL,
        color=COLOR_TEXT_PRIMARY,
        side=ft.BorderSide(1, COLOR_HOME_SELECTED_BORDER if selected or pending else COLOR_HOME_BORDER),
        shape=ft.RoundedRectangleBorder(radius=ICON_BORDER_RADIUS),
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
        elevation=0,
    )


class SpatialSettings(ft.Container):
    @classmethod
    def for_device(cls, controller, publish, on_update):
        panel = cls(on_update=on_update)
        actions = SpatialSettingsController(controller, panel, publish)
        panel._on_action = actions.action
        return panel

    def __init__(self, on_action=None, on_update=lambda: None):
        self._on_action, self._on_update = on_action, on_update
        self.capabilities = SpatialCapabilities()
        self._connected = self._backend_enabled = self._busy = False
        self._token = 0
        self._session = self._state = self._error = None
        self._field_errors: dict[str, object] = {}
        self._operation = None
        self._pending: dict = {}
        self._highlight_primary = False

        # ── Home Quick Controls Card ──────────────────────────────────────
        self._header_icon = ft.Icon(ft.Icons.SURROUND_SOUND, size=20, color=COLOR_TEXT_PRIMARY)
        self._read_progress = ft.ProgressRing(
            width=20, height=20, stroke_width=2, visible=False,
            color="#9BC7FF", semantics_label=t("spatial.working"),
        )
        self._quick_spatial_icon = ft.Icon(ft.Icons.SURROUND_SOUND, size=16)
        self._quick_spatial_progress = ft.ProgressRing(
            width=14, height=14, stroke_width=2, visible=False,
            color="#9BC7FF", semantics_label=t("spatial.working"),
        )
        self._quick_spatial_label = ft.Text(t("spatial.title"), size=11, weight="w500")
        self.quick_spatial_button = ft.Button(
            content=ft.Row([
                ft.Stack([self._quick_spatial_icon, self._quick_spatial_progress],
                         width=16, height=16, alignment=ft.Alignment.CENTER),
                self._quick_spatial_label,
            ], spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER),
            expand=True, height=40, disabled=True, visible=False,
            on_click=lambda _: self._toggle_quick_primary(),
        )
        self._quick_spatial_wrap = ft.Container(
            content=self.quick_spatial_button,
            expand=True,
            border_radius=ICON_BORDER_RADIUS + 1,
            border=ft.Border.all(2, "transparent"),
            animate=ft.Animation(320, ft.AnimationCurve.EASE_OUT),
            on_animation_end=self._on_highlight_end,
        )

        self._quick_head_icon = ft.Icon(ft.Icons.SPATIAL_TRACKING, size=16)
        self._quick_head_progress = ft.ProgressRing(
            width=14, height=14, stroke_width=2, visible=False,
            color="#9BC7FF", semantics_label=t("spatial.working"),
        )
        self._quick_head_label = ft.Text(t("spatial.head_tracking"), size=11, weight="w500")
        self.quick_head_button = ft.Button(
            content=ft.Row([
                ft.Stack([self._quick_head_icon, self._quick_head_progress],
                         width=16, height=16, alignment=ft.Alignment.CENTER),
                self._quick_head_label,
            ], spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER),
            expand=True, height=40, disabled=True, visible=False,
            on_click=lambda _: self._toggle_head_tracking(),
        )

        self._quick_buttons_row = ft.Row(
            [self._quick_spatial_wrap, self.quick_head_button], spacing=6,
        )
        self.quick_status = ft.Text(size=12, color=COLOR_DISABLED, visible=False)
        self.quick_retry_button = ft.TextButton(
            t("connection.retry"), visible=False, on_click=lambda _: self._act("read"),
        )
        self._quick_body = ft.Column(
            [self._quick_buttons_row], spacing=6, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.quick_controls = ft.Column([
            ft.ListTile(
                dense=True, min_height=44, height=HOME_CONTROL_HEADER_HEIGHT,
                content_padding=ft.Padding.symmetric(horizontal=8),
                leading=ft.Container(
                    content=ft.Stack([self._header_icon, self._read_progress], width=20, height=20),
                    bgcolor=COLOR_HOME_CONTROL, border_radius=ICON_BORDER_RADIUS, width=32, height=32,
                    alignment=ft.Alignment.CENTER),
                title=ft.Text(t("spatial.title"), size=14, color=COLOR_TEXT_PRIMARY, weight="medium")),
            ft.Container(content=self._quick_body,
                         padding=ft.Padding.only(left=8, right=8, bottom=6)),
        ], spacing=0, tight=True, visible=False, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        # ── Settings Detailed Section ─────────────────────────────────────
        self._main_toggle = ToggleSettingItem(
            ft.Icons.SURROUND_SOUND, COLOR_HOME_SELECTED, t("spatial.title"),
            value=False,
            on_change=lambda e: self._act("spatial", spatial_enabled=bool(e.control.value)),
        )
        self._head_toggle = ToggleSettingItem(
            ft.Icons.SPATIAL_TRACKING, COLOR_HOME_CONTROL, t("spatial.head_tracking"),
            value=False,
            on_change=lambda e: self._act("spatial", head_tracking=bool(e.control.value)),
        )
        self._surround_toggle = ToggleSettingItem(
            ft.Icons.SPATIAL_AUDIO_OFF, COLOR_HOME_CONTROL, t("spatial.virtual_surround"),
            value=False,
            on_change=lambda e: self._act("spatial", virtual_surround=bool(e.control.value)),
        )
        self._notify_toggle = ToggleSettingItem(
            ft.Icons.NOTIFICATIONS_ACTIVE, COLOR_HOME_CONTROL, t("spatial.notify_sound"),
            value=False,
            on_change=lambda e: self._act("notify_sound", enabled=bool(e.control.value)),
        )
        self._legacy_surround_toggle = ToggleSettingItem(
            ft.Icons.SURROUND_SOUND, COLOR_HOME_CONTROL, t("spatial.virtual_surround"),
            value=False,
            on_change=lambda e: self._act("legacy_virtual", enabled=bool(e.control.value)),
        )

        # Audio Mode selector (0068: Xiaomi / Dolby)
        self._audio_mode_title = ft.Text(t("spatial.audio_mode"), size=12, color=COLOR_TEXT_SECONDARY)
        self._audio_mode_row = ft.Row(spacing=6)
        self._audio_mode_group = ft.Container(
            content=ft.Column([self._audio_mode_title, self._audio_mode_row], spacing=6, tight=True),
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            visible=False,
        )

        # Preference selector (001D/001E bits 1-2)
        self._pref_title = ft.Text(t("spatial.preference"), size=12, color=COLOR_TEXT_SECONDARY)
        self._pref_buttons = {}
        for pref_val, key in (
            (PREFERENCE_HIGH_QUALITY, "spatial.pref_high_quality"),
            (PREFERENCE_LOW_LATENCY, "spatial.pref_low_latency"),
        ):
            self._pref_buttons[pref_val] = ft.Button(
                content=ft.Text(t(key), size=11),
                expand=True, height=36,
                on_click=lambda _, v=pref_val: self._act("spatial", preference=v),
            )
        self._pref_group = ft.Container(
            content=ft.Column([self._pref_title, ft.Row(list(self._pref_buttons.values()), spacing=6)],
                              spacing=6, tight=True),
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            visible=False,
        )

        # Scene Rendering selector (0036)
        self._scene_title = ft.Text(t("spatial.scenes"), size=12, color=COLOR_TEXT_SECONDARY)
        self._scene_row = ft.Row(spacing=6, run_spacing=6, wrap=True)
        self._scene_group = ft.Container(
            content=ft.Column([self._scene_title, self._scene_row], spacing=6, tight=True),
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            visible=False,
        )

        # Status & refresh bar
        self._settings_status = ft.Text(size=12, color=COLOR_HOME_MUTED, visible=False)
        self._settings_progress = ft.ProgressBar(
            height=2, color="#4FC3F7", bgcolor="transparent", opacity=0,
            semantics_label=t("spatial.working"),
        )
        self._settings_retry_button = ft.TextButton(
            t("connection.retry"), visible=False,
            on_click=lambda _: self._act("read"),
        )

        self._settings_body = ft.Column(
            spacing=4, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        super().__init__(content=self._settings_body, padding=0)
        self._render()

    def set_connection(self, connected: bool, backend_enabled: bool = False):
        if (self._connected, self._backend_enabled) == (connected, backend_enabled):
            self._render()
            return
        self._connected, self._backend_enabled = connected, backend_enabled
        self._token += 1
        self._state = self._session = self._error = None
        self._field_errors = {}
        self._busy = False
        self._operation, self._pending = None, {}
        self._render()
        if connected and backend_enabled:
            self._act("read")

    def refresh(self):
        if self._connected and self._backend_enabled and not self._busy:
            self._act("read")

    def _act(self, operation: str, **kwargs):
        if self._connected and self._backend_enabled and not self._busy and self._on_action:
            self._on_action(operation, **kwargs)

    def _toggle_quick_primary(self):
        caps = self.capabilities
        state = self._state
        if caps.spatial:
            target = not bool(state.spatial_enabled) if state else True
            self._act("spatial", spatial_enabled=target)
        elif caps.legacy_virtual_surround:
            target = not bool(state.legacy_virtual_surround) if state else True
            self._act("legacy_virtual", enabled=target)
        elif caps.notify_sound:
            target = not bool(state.notify_sound) if state else True
            self._act("notify_sound", enabled=target)

    def _pulse_primary_button(self):
        self._highlight_primary = True
        self._render()
        self._on_update()

    def _on_highlight_end(self, _):
        if self._highlight_primary:
            self._highlight_primary = False
            self._render()
            self._on_update()

    def _toggle_head_tracking(self):
        if not self.capabilities.head_tracking or self._busy:
            return
        if not self._state or self._state.spatial_enabled is not True:
            self._pulse_primary_button()
            return
        self._act("spatial", head_tracking=not bool(self._state.head_tracking))

    def begin(self, operation: str, session, **pending):
        if not self._connected or not self._backend_enabled or self._busy:
            return None
        self._token += 1
        self._session, self._busy = session, True
        self._operation, self._pending = operation, pending
        if operation == "read":
            self._error = None
        else:
            self._field_errors.pop(self._operation_field_key(operation), None)
            self._error = None
        self._render()
        self._on_update()
        return self._token

    @staticmethod
    def _operation_field_key(operation: str) -> str:
        return {
            "spatial": "spatial",
            "audio_mode": "audio_mode",
            "scene": "scene",
            "notify_sound": "notify_sound",
            "legacy_virtual": "legacy_virtual_surround",
        }.get(operation, "spatial")

    def complete(self, token, state, error=None):
        if token != self._token or not self._connected or not self._busy:
            return
        operation = self._operation
        self._busy = False
        if state is not None:
            self._state = state
            self._field_errors = dict(state.errors)
        if error is not None:
            if operation == "read":
                self._error = error
            else:
                self._field_errors[self._operation_field_key(operation)] = error
        elif operation == "read":
            self._error = None
        self._operation, self._pending = None, {}
        self._render()

    def notification(self, session, state):
        if self._connected and not self._busy and self._session == session:
            self._state = state
            self._field_errors = dict(state.errors)
            self._error = None
            self._render()

    def _render(self):
        caps = self.capabilities
        state = self._state
        base_enabled = self._connected and self._backend_enabled and not self._busy
        spatial_on = bool(state and state.spatial_enabled is True)
        is_dolby = bool(state and state.audio_mode == AUDIO_MODE_DOLBY)
        xiaomi_sub_visible = caps.spatial and spatial_on and not is_dolby

        # ── Home Quick Card ───────────────────────────────────────────────
        self._read_progress.visible = self._busy and self._operation == "read"
        self._header_icon.visible = not self._read_progress.visible

        primary_visible = caps.spatial or caps.legacy_virtual_surround or caps.notify_sound
        if caps.spatial:
            primary_val = state.spatial_enabled if state else None
            primary_text = t("spatial.title")
            primary_pending = (self._busy and self._operation == "spatial"
                               and "spatial_enabled" in self._pending)
        elif caps.legacy_virtual_surround:
            primary_val = state.legacy_virtual_surround if state else None
            primary_text = t("spatial.virtual_surround")
            primary_pending = self._busy and self._operation == "legacy_virtual"
        else:
            primary_val = state.notify_sound if state else None
            primary_text = t("spatial.notify_sound")
            primary_pending = self._busy and self._operation == "notify_sound"

        self.quick_spatial_button.visible = self._quick_spatial_wrap.visible = primary_visible
        self.quick_spatial_button.disabled = not base_enabled
        self._quick_spatial_label.value = primary_text + (" —" if primary_val is None else "")
        self._quick_spatial_icon.visible = not primary_pending
        self._quick_spatial_progress.visible = primary_pending
        self.quick_spatial_button.style = _choice_button_style(primary_val is True, primary_pending or self._highlight_primary)
        self._quick_spatial_wrap.border = ft.Border.all(
            2, "#63B3FF" if self._highlight_primary else "transparent",
        )
        self._quick_spatial_wrap.shadow = (
            ft.BoxShadow(blur_radius=14, spread_radius=1, color="#804FC3F7")
            if self._highlight_primary else None
        )

        head_val = state.head_tracking if state else None
        head_pending = (self._busy and self._operation == "spatial"
                        and "head_tracking" in self._pending)
        self.quick_head_button.visible = caps.head_tracking and not is_dolby
        self.quick_head_button.disabled = not base_enabled
        self.quick_head_button.opacity = 1.0 if spatial_on else 0.45
        self._quick_head_label.value = t("spatial.head_tracking") + (" —" if head_val is None else "")
        self._quick_head_icon.visible = not head_pending
        self._quick_head_progress.visible = head_pending
        self.quick_head_button.style = _choice_button_style(
            spatial_on and not is_dolby and head_val is True, head_pending,
        )

        quick_err = self._error or self._field_errors.get("spatial") or self._field_errors.get("legacy_virtual_surround")
        self.quick_status.value = render(quick_err) if quick_err else ""
        self.quick_status.color = "red" if quick_err else COLOR_DISABLED
        self.quick_status.visible = bool(self.quick_status.value)
        self.quick_retry_button.visible = bool(self._error) and self._connected and self._backend_enabled
        self.quick_retry_button.disabled = self._busy
        self._quick_body.controls = [self._quick_buttons_row] + [
            c for c in (self.quick_status, self.quick_retry_button) if c.visible
        ]

        # ── Settings Detailed Section ─────────────────────────────────────
        self._settings_progress.opacity = 1 if self._busy else 0

        # 1. Main spatial switch (2002)
        self._main_toggle.visible = caps.spatial
        self._main_toggle.switch.value = bool(state and state.spatial_enabled is True)
        self._main_toggle.switch.disabled = not base_enabled
        self._main_toggle.title.value = t("spatial.title") + (" —" if (state is None or state.spatial_enabled is None) else "")

        # 2. Audio mode selector (2020 / 0068)
        self._audio_mode_group.visible = caps.has_audio_mode_selector and spatial_on
        if self._audio_mode_group.visible:
            cur_mode = state.audio_mode if state else None
            mode_btns = []
            for mode_val in caps.audio_modes:
                selected = cur_mode == mode_val
                pending = self._busy and self._operation == "audio_mode" and self._pending.get("mode") == mode_val
                mode_btns.append(ft.Button(
                    content=ft.Text(t(AUDIO_MODE_LABEL_KEYS[mode_val]), size=11),
                    expand=True, height=36,
                    disabled=not base_enabled,
                    style=_choice_button_style(selected, pending),
                    on_click=lambda _, m_val=mode_val: self._act("audio_mode", mode=m_val),
                ))
            self._audio_mode_row.controls = mode_btns

        # 3. Head tracking (2004)
        self._head_toggle.visible = xiaomi_sub_visible and caps.head_tracking
        self._head_toggle.switch.value = bool(state and state.head_tracking is True)
        self._head_toggle.switch.disabled = not base_enabled
        self._head_toggle.title.value = t("spatial.head_tracking") + (
            " —" if (state is None or state.head_tracking is None) else ""
        )

        # 4. Preference (2003)
        self._pref_group.visible = xiaomi_sub_visible and caps.preference
        if self._pref_group.visible:
            cur_pref = state.preference if state else None
            for pref_val, btn in self._pref_buttons.items():
                pending = (self._busy and self._operation == "spatial"
                           and self._pending.get("preference") == pref_val)
                btn.disabled = not base_enabled
                btn.style = _choice_button_style(cur_pref == pref_val, pending)

        # 5. Embedded virtual surround (2005 / 001D bit 4)
        self._surround_toggle.visible = xiaomi_sub_visible and caps.virtual_surround
        self._surround_toggle.switch.value = bool(state and state.virtual_surround is True)
        self._surround_toggle.switch.disabled = not base_enabled
        self._surround_toggle.title.value = t("spatial.virtual_surround") + (
            " —" if (state is None or state.virtual_surround is None) else ""
        )

        # 6. Xiaomi Scenes (2009 / 0036)
        self._scene_group.visible = xiaomi_sub_visible and caps.has_scenes
        if self._scene_group.visible:
            scene_on = bool(state and state.scene_enabled is True)
            cur_scene = state.scene if state else None
            scene_btns = [
                ft.Button(
                    content=ft.Text(t("spatial.scene_off"), size=11),
                    height=34,
                    disabled=not base_enabled,
                    style=_choice_button_style(
                        state is not None and state.scene_enabled is False,
                        self._busy and self._operation == "scene" and self._pending.get("enabled") is False,
                    ),
                    on_click=lambda _: self._act("scene", enabled=False),
                )
            ]
            for scene_val in caps.scenes:
                selected = scene_on and cur_scene == scene_val
                pending = (self._busy and self._operation == "scene"
                           and self._pending.get("enabled") is True
                           and self._pending.get("scene") == scene_val)
                scene_btns.append(ft.Button(
                    content=ft.Text(t(SCENE_LABEL_KEYS[scene_val]), size=11),
                    height=34,
                    disabled=not base_enabled,
                    style=_choice_button_style(selected, pending),
                    on_click=lambda _, s_val=scene_val: self._act("scene", enabled=True, scene=s_val),
                ))
            self._scene_row.controls = scene_btns

        # 7. Independent Spatial Notify Sound (2007 / 003A)
        self._notify_toggle.visible = caps.notify_sound
        self._notify_toggle.switch.value = bool(state and state.notify_sound is True)
        self._notify_toggle.switch.disabled = not base_enabled
        self._notify_toggle.title.value = t("spatial.notify_sound") + (
            " —" if (state is None or state.notify_sound is None) else ""
        )

        # 8. Independent Legacy Virtual Surround (2001 / 0024)
        self._legacy_surround_toggle.visible = caps.legacy_virtual_surround
        self._legacy_surround_toggle.switch.value = bool(state and state.legacy_virtual_surround is True)
        self._legacy_surround_toggle.switch.disabled = not base_enabled
        self._legacy_surround_toggle.title.value = t("spatial.virtual_surround") + (
            " —" if (state is None or state.legacy_virtual_surround is None) else ""
        )

        # Status & errors
        all_errors = ([self._error] if self._error else []) + list(self._field_errors.values())
        if all_errors:
            self._settings_status.value = render(all_errors[0])
            self._settings_status.color = "red"
            self._settings_status.visible = True
        else:
            self._settings_status.value = ""
            self._settings_status.visible = False
        self._settings_retry_button.visible = bool(self._error) and self._connected and self._backend_enabled
        self._settings_retry_button.disabled = self._busy

        controls: list[ft.Control] = [self._settings_progress]
        sections = [
            c for c in (
                self._main_toggle,
                self._audio_mode_group,
                self._head_toggle,
                self._surround_toggle,
                self._pref_group,
                self._scene_group,
                self._notify_toggle,
                self._legacy_surround_toggle,
            ) if c.visible
        ]
        for idx, control in enumerate(sections):
            if idx:
                controls.append(ft.Divider(height=1, color=COLOR_DIVIDER))
            controls.append(control)
        if self._settings_status.visible:
            controls.append(ft.Container(
                content=self._settings_status,
                padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            ))
        if self._settings_retry_button.visible:
            controls.append(ft.Container(
                content=self._settings_retry_button,
                padding=ft.Padding.only(left=4, top=4),
                alignment=ft.Alignment.CENTER_LEFT,
            ))
        self._settings_body.controls = controls
