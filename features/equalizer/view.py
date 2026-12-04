"""Flet EQ settings section, custom profile manager, Home quick controls, and Tray state."""

import flet as ft

from app.i18n import render, t
from app.preferences import (
    get_eq_active_hardware_custom_id,
    get_eq_active_software_custom_id,
    get_eq_custom_profiles,
    get_eq_custom_profiles_seeded,
    get_eq_pinned_profiles,
    get_eq_software_active_profile,
    get_eq_software_bands,
    set_eq_active_hardware_custom_id,
    set_eq_active_software_custom_id,
    set_eq_custom_profiles,
    set_eq_custom_profiles_seeded,
    set_eq_pinned_profiles,
    set_eq_software_active_profile,
    set_eq_software_bands,
)
from app.ui.components.common import settings_input_border
from app.ui.components.setting_items import SettingItem
from app.ui.constants import (
    COLOR_DISABLED,
    COLOR_DIVIDER,
    COLOR_HOME_BORDER,
    COLOR_HOME_CONTROL,
    COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED,
    COLOR_HOME_SELECTED_BORDER,
    COLOR_HOME_SURFACE,
    COLOR_TEXT_PRIMARY,
    HOME_CONTROL_HEADER_HEIGHT,
    ICON_BORDER_RADIUS,
)

from .controller import EqSettingsController
from .icons import EQ_ICON_KEY_MAP, HW_PROFILE_ICONS
from .profiles import (
    CUSTOM_PROFILE_ICON_KEYS,
    CustomEqProfile,
    DEFAULT_CUSTOM_ICON,
    DEFAULT_CUSTOM_PROFILES,
    SOFTWARE_BAND_FREQUENCIES,
    SOFTWARE_GAIN_BOUND,
    SOFTWARE_PRESETS,
    SOFTWARE_PRESET_MAP,
    default_software_bands,
    format_frequency,
    hw_profile_id,
    is_custom_profile_id,
    map_bands_to_target,
    new_custom_profile,
    parse_hw_profile_id,
)
from .protocol import EqBand, PROFILE_KEYS


class EqualizerSettings(ft.Column):
    @classmethod
    def for_device(cls, controller, publish, on_update, *, software_eq=None):
        panel = cls(on_update=on_update, software_eq=software_eq)
        actions = EqSettingsController(controller, panel, publish, software_eq=software_eq)
        panel._on_action = actions.action
        return panel

    def __init__(self, on_action=None, on_update=lambda: None, software_eq=None):
        self._on_action = on_action
        self._on_update = on_update
        self._software_eq = software_eq
        self.on_home_visibility_change = lambda: None

        self.custom_supported = False
        self._connected = False
        self._device_connected = False
        self._opened = True
        self._busy = False
        self._sw_busy = False
        self._sw_setup_busy = False
        self._needs_refresh = True
        self._token = 0
        self._sw_token = 0
        self._state = None
        self._profiles = ()
        self._device_model = ""
        self._device_name = ""
        self._device_address = ""

        self.source = "hardware"
        self._pinned_cache: dict[str, list[str] | None] = {}
        self._custom_profiles: list[CustomEqProfile] = self._load_custom_profiles()
        self._active_hw_custom_id: str | None = get_eq_active_hardware_custom_id()
        self._active_sw_custom_id: str | None = get_eq_active_software_custom_id()
        self._neutralizing_hw_for_sw: bool = False
        self._sw_active_profile: str = get_eq_software_active_profile()
        self._sw_draft: tuple[tuple[int, float], ...] = self._load_software_bands()
        self._sw_status = self._software_eq.status() if self._software_eq is not None else None

        # Editor modes: "live" (normal Custom EQ), "create" (new named profile), "edit" (edit named profile)
        self._editor_mode: str = "live"
        self._editing_profile_id: str | None = None
        self._editor_draft: tuple[tuple[int, float], ...] = ()
        self._editor_icon: str = DEFAULT_CUSTOM_ICON
        self._create_blocked_hint = False

        self.draft = ()
        self.status = ft.Text(t("eq.connect"), size=12, color=COLOR_DISABLED)
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip=t("eq.refresh"),
            icon_size=18,
            disabled=True,
            on_click=lambda _: self._act("read"),
        )
        # Kept for compatibility with existing references.
        self.profile = ft.Dropdown(
            label=t("eq.profile"),
            disabled=True,
            options=[],
            on_select=self._select,
            color=COLOR_TEXT_PRIMARY,
            filled=True,
            visible=False,
        )

        # Home quick controls
        self.quick_status = ft.Text(t("eq.connect"), size=12, color=COLOR_DISABLED, visible=False)
        self.quick_profiles = ft.Column(spacing=4, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self._feedback_active = False
        self._feedback_started = False
        self._feedback_profile = None
        self._button_feedback = {}
        self.quick_refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip=t("eq.refresh"),
            disabled=True,
            visible=False,
            on_click=lambda _: self._act("read"),
        )
        self.quick_controls = ft.Column(
            [
                ft.ListTile(
                    dense=True,
                    min_height=44,
                    height=HOME_CONTROL_HEADER_HEIGHT,
                    content_padding=ft.Padding.symmetric(horizontal=8),
                    leading=ft.Container(
                        content=ft.Icon(ft.Icons.GRAPHIC_EQ, size=20, color=COLOR_TEXT_PRIMARY),
                        bgcolor=COLOR_HOME_CONTROL,
                        border_radius=ICON_BORDER_RADIUS,
                        width=32,
                        height=32,
                        alignment=ft.Alignment.CENTER,
                    ),
                    title=ft.Text(t("eq.title"), size=14, color=COLOR_TEXT_PRIMARY, weight="medium"),
                    trailing=self.quick_refresh_button,
                ),
                ft.Container(
                    content=ft.Column(
                        [self.quick_profiles, self.quick_status],
                        spacing=4,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    padding=ft.Padding.only(left=8, right=8, bottom=6),
                ),
            ],
            spacing=0,
            tight=True,
            visible=False,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

        # Settings Section: Software EQ setup banner (at the bottom, highlighted if user clicks blocked action)
        self._sw_setup_text = ft.Text(size=12, color=COLOR_HOME_MUTED)
        self._sw_include_text = ft.Text(size=11, color=COLOR_DISABLED, selectable=True, visible=False)
        self._sw_setup_btn = ft.Button(
            content=t("eq.software_setup_action"),
            icon=ft.Icons.BUILD_CIRCLE_OUTLINED,
            on_click=lambda _: self._sw_act("sw_setup"),
            style=ft.ButtonStyle(
                bgcolor=COLOR_HOME_SELECTED,
                color=COLOR_TEXT_PRIMARY,
                shape=ft.RoundedRectangleBorder(radius=10),
            ),
        )
        self._sw_download_btn = ft.TextButton(
            content="Equalizer APO",
            icon=ft.Icons.OPEN_IN_NEW,
            url="https://sourceforge.net/projects/equalizerapo/",
            visible=False,
            style=ft.ButtonStyle(color=COLOR_HOME_SELECTED_BORDER),
        )
        self._sw_refresh_btn = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip=t("eq.refresh"),
            icon_size=18,
            icon_color=COLOR_HOME_MUTED,
            on_click=lambda _: self._refresh_software_status(),
            width=34,
            height=34,
            padding=0,
        )
        self._sw_setup_banner = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.INFO_OUTLINE, size=16, color=COLOR_HOME_SELECTED_BORDER),
                            ft.Container(content=self._sw_setup_text, expand=True),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                    ),
                    self._sw_include_text,
                    ft.Row(
                        [self._sw_setup_btn, self._sw_download_btn, self._sw_refresh_btn],
                        spacing=8,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ],
                spacing=6,
                tight=True,
            ),
            padding=10,
            border_radius=12,
            bgcolor=COLOR_HOME_SURFACE,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
            visible=False,
        )

        # Inline feedback shown right below "+ New profile" when blocked
        self._blocked_hint_text = ft.Text(size=11, color="amber", expand=True)
        self._blocked_hint_bar = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, size=15, color="amber"),
                    self._blocked_hint_text,
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            border_radius=8,
            bgcolor="#22FFC107",
            border=ft.Border.all(1, "#66FFC107"),
            visible=False,
        )

        # Settings Section: Unified Custom EQ & Profile Editor card
        self._profile_name_input = ft.TextField(
            hint_text=t("eq.profile_name_placeholder"),
            dense=True,
            autofocus=True,
            color=COLOR_TEXT_PRIMARY,
            filled=True,
            fill_color=COLOR_HOME_CONTROL,
            border=settings_input_border(10),
            on_submit=lambda _: self._save_editor(),
        )
        self._profile_name_error = ft.Text(size=11, color="red", visible=False)
        self._icon_picker = ft.Column(spacing=6, tight=True)
        self._profile_name_box = ft.Column(
            [self._profile_name_input, self._icon_picker, self._profile_name_error],
            spacing=6,
            tight=True,
            visible=False,
        )

        self.sliders = []
        self.rows = ft.Column(spacing=0, tight=True)
        self._custom_heading = ft.Text(t("eq.custom"), size=13, weight="w600", color=COLOR_TEXT_PRIMARY, expand=True)
        self._cancel_editor_btn = ft.IconButton(
            icon=ft.Icons.CLOSE,
            tooltip=t("eq.cancel"),
            icon_size=16,
            icon_color=COLOR_HOME_MUTED,
            width=30,
            height=30,
            padding=0,
            visible=False,
            on_click=lambda _: self._cancel_editor(),
        )
        self.save_button = ft.Button(
            content=t("eq.save"),
            disabled=True,
            on_click=lambda _: self._save_editor(),
            style=ft.ButtonStyle(
                bgcolor=COLOR_HOME_SELECTED,
                color=COLOR_TEXT_PRIMARY,
                shape=ft.RoundedRectangleBorder(radius=10),
            ),
        )
        self.save_as_button = ft.TextButton(
            content=t("eq.save_as_profile"),
            icon=ft.Icons.ADD_CIRCLE_OUTLINE,
            disabled=True,
            on_click=lambda _: self._start_create_profile(from_current=True),
            style=ft.ButtonStyle(color=COLOR_TEXT_PRIMARY),
        )
        self.reset_button = ft.TextButton(
            content=t("eq.reset"),
            disabled=True,
            on_click=lambda _: self._reset_editor(),
            style=ft.ButtonStyle(color=COLOR_HOME_MUTED),
        )
        self.custom_body = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [self._custom_heading, self._cancel_editor_btn],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self._profile_name_box,
                    self.rows,
                    ft.Row(
                        [self.save_button, self.save_as_button, self.reset_button],
                        spacing=8,
                        wrap=True,
                    ),
                ],
                spacing=8,
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=10,
            border_radius=12,
            bgcolor=COLOR_HOME_CONTROL,
            border=ft.Border.all(1, COLOR_HOME_SELECTED_BORDER),
            visible=False,
        )

        # Settings Section: Profiles card (built-in + custom + inline editor)
        self._new_profile_button = ft.TextButton(
            content=t("eq.new_profile"),
            icon=ft.Icons.ADD,
            on_click=lambda _: self._start_create_profile(),
            style=ft.ButtonStyle(
                color=COLOR_HOME_SELECTED_BORDER,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            ),
        )
        self._builtin_profiles_list = ft.Column(spacing=6, tight=True)
        self._custom_profiles_list = ft.Column(spacing=6, tight=True)
        self._profiles_card = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        t("eq.profiles_title"),
                        size=13,
                        weight="w600",
                        color=COLOR_TEXT_PRIMARY,
                    ),
                    self._builtin_profiles_list,
                    ft.Divider(height=1, color=COLOR_DIVIDER),
                    ft.Row(
                        [
                            ft.Text(
                                t("eq.custom_profiles_title"),
                                size=13,
                                weight="w600",
                                color=COLOR_TEXT_PRIMARY,
                                expand=True,
                            ),
                            self._new_profile_button,
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self._blocked_hint_bar,
                    self.custom_body,
                    self._custom_profiles_list,
                ],
                spacing=8,
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=10,
            border_radius=12,
            bgcolor=COLOR_HOME_SURFACE,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
        )

        self.body = ft.Column(
            [
                self.status,
                self._profiles_card,
                self._sw_setup_banner,
            ],
            spacing=10,
            visible=True,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.toggle = SettingItem(ft.Icons.GRAPHIC_EQ, "blue_700", t("eq.title"), on_click=self._toggle)
        self.toggle.visible = False
        super().__init__(
            [self.toggle, self.body],
            spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self._render()

    @staticmethod
    def _load_custom_profiles() -> list[CustomEqProfile]:
        result: list[CustomEqProfile] = []
        for raw in get_eq_custom_profiles():
            parsed = CustomEqProfile.from_dict(raw)
            if parsed is not None:
                result.append(parsed)
        if not get_eq_custom_profiles_seeded():
            existing_ids = {item.id for item in result}
            for starter in DEFAULT_CUSTOM_PROFILES:
                if starter.id not in existing_ids:
                    result.append(starter)
            set_eq_custom_profiles([profile.to_dict() for profile in result])
            set_eq_custom_profiles_seeded(True)
        return result

    def _save_custom_profiles(self) -> None:
        set_eq_custom_profiles([profile.to_dict() for profile in self._custom_profiles])

    def _load_software_bands(self) -> tuple[tuple[int, float], ...]:
        saved = get_eq_software_bands()
        if saved:
            limit = float(SOFTWARE_GAIN_BOUND)
            return tuple(
                (int(freq), max(-limit, min(limit, round(float(gain), 1))))
                for freq, gain in saved
            )
        preset = SOFTWARE_PRESET_MAP.get(self._sw_active_profile)
        if preset is not None:
            return preset.bands
        custom = self._find_custom_profile(self._sw_active_profile)
        if custom is not None:
            return map_bands_to_target(custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND)
        return default_software_bands()

    def _toggle(self, _):
        self._opened = not self._opened
        self.body.visible = self._opened
        self.toggle.trailing.icon = ft.Icons.EXPAND_LESS if self._opened else ft.Icons.CHEVRON_RIGHT
        if self._opened and self.source == "hardware" and self._needs_refresh and self._connected:
            self._act("read")
        self._on_update()

    @property
    def software_home_visible(self) -> bool:
        return self._device_connected and self.source == "software"

    @property
    def ready(self):
        if self.source == "software":
            return True
        return self._connected and self._state is not None and bool(self._profiles)

    @property
    def initial_read_failed(self):
        return (
            self.source == "hardware"
            and self._connected
            and not self.ready
            and not self._busy
            and self.status.color == "red"
        )

    def retry_initial_read(self):
        self._act("read")

    def refresh(self) -> None:
        """Re-check Software EQ backend status when the user opens the Equalizer section."""
        if self._software_eq is not None:
            self._sw_status = self._software_eq.status()
            if self._sw_status.configured:
                self._create_blocked_hint = False
        self._render()

    def _refresh_software_status(self) -> None:
        self.refresh()
        self._on_update()

    def set_device_context(self, device_name: str = "", device_address: str = "", *, reapply: bool = True) -> None:
        self._device_name = device_name or ""
        self._device_address = device_address or ""
        if (
            reapply
            and self.source == "software"
            and self._device_connected
            and (self._device_name or self._device_address)
            and self._sw_status
            and self._sw_status.configured
        ):
            self._apply_software_bands(self._sw_draft, profile_id=self._sw_active_profile)

    def set_connection(self, connected, *, capabilities=None, device_connected: bool | None = None):
        if capabilities is not None:
            self._device_model = capabilities.model or capabilities.name or ""
            self.custom_supported = capabilities.supports("custom_eq")
        if device_connected is None:
            device_connected = bool(connected)
        self._device_connected = bool(device_connected)

        # Automatically select Software EQ only when a connected device has no Hardware EQ.
        desired_source = "software" if (self._device_connected and not connected) else "hardware"
        source_changed = desired_source != self.source
        if source_changed:
            self.source = desired_source
            self._editor_mode = "live"
            self._editing_profile_id = None
            self._editor_draft = ()
            if desired_source == "hardware":
                if self._software_eq is not None:
                    self._sw_act("sw_bypass")
            else:
                if self._software_eq is not None:
                    self._sw_status = self._software_eq.status()
                    if self._sw_status.configured:
                        self._apply_software_bands(self._sw_draft, profile_id=self._sw_active_profile)

        if self._connected == connected:
            self.quick_controls.visible = connected or self.software_home_visible
            self._render()
            return
        self._connected = connected
        self._token += 1
        self._busy = False
        self._needs_refresh = True
        self._state = None
        self._profiles = ()
        self.draft = ()
        if not connected and self.source == "hardware":
            if self._software_eq is not None:
                self._sw_act("sw_bypass")
            self.status.value = t("eq.connect")
            self.status.color = COLOR_DISABLED
        elif connected and self.source == "hardware":
            if self._software_eq is not None:
                self._sw_status = self._software_eq.status()
            self.status.value = t("eq.open")
            self.status.color = COLOR_DISABLED
        self.quick_controls.visible = connected or self.software_home_visible
        self._render()
        if connected:
            self._act("read")

    def _scope_key(self) -> str:
        if self.source == "software":
            return "software"
        return f"hardware:{self._device_model or 'default'}"

    def _find_custom_profile(self, profile_id: str | None) -> CustomEqProfile | None:
        for item in self._custom_profiles:
            if item.id == profile_id:
                return item
        return None

    def _available_builtin_ids(self) -> list[str]:
        if self.source == "software":
            return [preset.id for preset in SOFTWARE_PRESETS]
        return [hw_profile_id(p) for p in self._profiles if p in PROFILE_KEYS]

    def _get_saved_pinned(self, scope: str) -> list[str] | None:
        if scope not in self._pinned_cache:
            self._pinned_cache[scope] = get_eq_pinned_profiles(scope)
        return self._pinned_cache[scope]

    def _save_pinned(self, scope: str, profile_ids: list[str]) -> None:
        cleaned = list(dict.fromkeys(profile_ids))
        self._pinned_cache[scope] = cleaned
        set_eq_pinned_profiles(scope, cleaned)

    def _pinned_ids(self) -> list[str]:
        scope = self._scope_key()
        saved = self._get_saved_pinned(scope)
        builtins = self._available_builtin_ids()
        custom_ids = [item.id for item in self._custom_profiles]
        valid = set(builtins) | set(custom_ids)
        if saved is None:
            return list(builtins)
        return [pid for pid in saved if pid in valid]

    def _is_pinned(self, profile_id: str) -> bool:
        return profile_id in self._pinned_ids()

    def _toggle_pin(self, profile_id: str) -> None:
        current = self._pinned_ids()
        if profile_id in current:
            updated = [pid for pid in current if pid != profile_id]
        else:
            updated = [*current, profile_id]
        self._save_pinned(self._scope_key(), updated)
        self._render()
        self._on_update()

    def _profile_label(self, profile_id: str) -> str:
        hw_code = parse_hw_profile_id(profile_id)
        if hw_code is not None:
            key = PROFILE_KEYS.get(hw_code)
            return t("eq." + key) if key else t("eq.current", code=f"{hw_code:02X}")
        preset = SOFTWARE_PRESET_MAP.get(profile_id)
        if preset is not None:
            return t(preset.i18n_key)
        custom = self._find_custom_profile(profile_id)
        if custom is not None:
            return custom.name
        return profile_id

    def _profile_icon(self, profile_id: str):
        hw_code = parse_hw_profile_id(profile_id)
        if hw_code is not None:
            return HW_PROFILE_ICONS.get(hw_code, ft.Icons.GRAPHIC_EQ)
        preset = SOFTWARE_PRESET_MAP.get(profile_id)
        if preset is not None:
            return EQ_ICON_KEY_MAP.get(preset.icon_key, ft.Icons.GRAPHIC_EQ)
        custom = self._find_custom_profile(profile_id)
        if custom is not None:
            return EQ_ICON_KEY_MAP.get(custom.icon, ft.Icons.EQUALIZER)
        return EQ_ICON_KEY_MAP["custom"]

    def _profile_icon_key(self, profile_id: str) -> str:
        hw_code = parse_hw_profile_id(profile_id)
        if hw_code is not None:
            return f"hw:{hw_code}"
        preset = SOFTWARE_PRESET_MAP.get(profile_id)
        if preset is not None:
            return preset.icon_key
        custom = self._find_custom_profile(profile_id)
        if custom is not None:
            return custom.icon
        return DEFAULT_CUSTOM_ICON

    def _custom_uses_software(self) -> bool:
        return self.source == "software" or not self.custom_supported

    def _active_profile_id(self) -> str | None:
        if self.source == "software":
            return self._sw_active_profile
        if not self._connected:
            return None
        if self._active_sw_custom_id and self._find_custom_profile(self._active_sw_custom_id) is not None:
            return self._active_sw_custom_id
        if not self._state or self._state.profile is None:
            return None
        if self._state.profile == 10 and self._active_hw_custom_id:
            if self._find_custom_profile(self._active_hw_custom_id) is not None:
                return self._active_hw_custom_id
        return hw_profile_id(self._state.profile)

    def _can_select_profile_id(self, profile_id: str) -> bool:
        if self.source == "software":
            return not self._sw_busy and bool(self._sw_status and self._sw_status.configured)
        if is_custom_profile_id(profile_id):
            if self._custom_uses_software():
                return not self._sw_busy and bool(self._sw_status and self._sw_status.configured)
            enabled = self._connected and not self._busy and not self._needs_refresh and self._state is not None
            return bool(enabled and self.custom_supported and self._state and self._state.custom)
        enabled = self._connected and not self._busy and not self._needs_refresh and self._state is not None
        if not enabled:
            return False
        hw_code = parse_hw_profile_id(profile_id)
        return hw_code is not None and hw_code in self._profiles

    def _default_hardware_profile(self) -> int | None:
        for candidate in (0, 16, 21):
            if candidate in self._profiles:
                return candidate
        return None

    def select_profile_id(self, profile_id: str) -> None:
        if not self._can_select_profile_id(profile_id):
            return
        if self.source == "software":
            self._select_software_profile(profile_id)
            return
        hw_code = parse_hw_profile_id(profile_id)
        if hw_code is not None:
            self._neutralizing_hw_for_sw = False
            self._active_sw_custom_id = None
            set_eq_active_software_custom_id(None)
            if self._software_eq is not None:
                self._sw_act("sw_bypass")
            self._select_profile(hw_code)
            return
        custom = self._find_custom_profile(profile_id)
        if custom is None:
            return
        if self._custom_uses_software():
            bands = map_bands_to_target(custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND)
            self._active_sw_custom_id = custom.id
            set_eq_active_software_custom_id(custom.id)
            self._sw_draft = bands
            set_eq_software_bands([[f, g] for f, g in bands])
            self._apply_software_bands(bands, profile_id=custom.id)
            # Reset earbuds hardware EQ to neutral Default so hardware + software EQ don't stack.
            default_hw = self._default_hardware_profile()
            if (
                default_hw is not None
                and self._connected
                and not self._busy
                and not self._needs_refresh
                and self._state is not None
                and self._state.profile != default_hw
            ):
                self._neutralizing_hw_for_sw = True
                self._act("profile", profile=default_hw)
            self._render()
            self._on_update()
            return
        if self.custom_supported and self._state and self._state.custom:
            target_freqs = tuple(b.frequency for b in self._state.custom.bands)
            mapped = map_bands_to_target(
                custom.bands, target_freqs, self._state.custom.bound, integer=True,
            )
            self.draft = mapped
            self._act("save", bands=mapped, custom_profile_id=custom.id)

    def _select_software_profile(self, profile_id: str) -> None:
        preset = SOFTWARE_PRESET_MAP.get(profile_id)
        if preset is not None:
            bands = preset.bands
        else:
            custom = self._find_custom_profile(profile_id)
            if custom is None:
                return
            bands = map_bands_to_target(custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND)
        self._sw_active_profile = profile_id
        self._sw_draft = bands
        set_eq_software_active_profile(profile_id)
        set_eq_software_bands([[f, g] for f, g in bands])
        self._apply_software_bands(bands, profile_id=profile_id)
        self._render()
        self._on_update()

    def _apply_software_bands(self, bands: tuple[tuple[int, float], ...], *, profile_id: str | None = None) -> None:
        self._sw_act(
            "sw_apply",
            bands=bands,
            profile_id=profile_id,
            device_name=self._device_name,
            device_address=self._device_address,
        )

    def tray_state(self, capabilities):
        """Copy display state on the Flet loop for the native/Flet tray thread."""
        if self.source == "software":
            pinned = self._pinned_ids()
            items = tuple(
                {
                    "id": pid,
                    "label": str(self._profile_label(pid)),
                    "icon": self._profile_icon_key(pid),
                    "custom": is_custom_profile_id(pid),
                }
                for pid in pinned
            )
            configured = bool(self._sw_status and self._sw_status.configured)
            return {
                "visible": True,
                "source": "software",
                "items": items,
                "profiles": (),
                "current": self._sw_active_profile,
                "enabled": configured and not self._sw_busy,
                "busy": self._sw_busy,
                "error": render(self.status.value) if self.status.color == "red" else "",
                "can_read": False,
            }

        scope = self._scope_key()
        saved_pinned = self._get_saved_pinned(scope)
        pinned = self._pinned_ids()
        if saved_pinned is None and not pinned and capabilities.supports("eq"):
            pinned = [hw_profile_id(p) for p in capabilities.profiles if p in PROFILE_KEYS]
        sw_ready = bool(self._sw_status and self._sw_status.configured)
        items = tuple(
            {
                "id": pid,
                "label": str(self._profile_label(pid)),
                "icon": self._profile_icon_key(pid),
                "custom": is_custom_profile_id(pid),
            }
            for pid in pinned
            if (
                (parse_hw_profile_id(pid) in capabilities.profiles)
                or (is_custom_profile_id(pid) and (capabilities.supports("custom_eq") or sw_ready))
            )
        )
        return {
            "visible": capabilities.supports("eq"),
            "source": "hardware",
            "items": items,
            "profiles": tuple(p for p in capabilities.profiles if p in PROFILE_KEYS),
            "current": self._active_profile_id(),
            "enabled": bool(
                self.ready
                and self._state.profile is not None
                and not self._busy
                and not self._sw_busy
                and not self._needs_refresh
            ),
            "busy": self._busy or self._sw_busy,
            "error": render(self.status.value) if self.status.color == "red" else "",
            "can_read": self._connected and not self._busy,
        }

    def select_from_tray(self, operation, profile=None, profile_id=None):
        if operation == "read":
            self._act("read")
        elif operation == "select" and isinstance(profile_id, str):
            self.select_profile_id(profile_id)
        elif operation == "profile" and type(profile) is int:
            self._select_profile(profile)

    def _set_feedback(self, active):
        if active and not self._feedback_started:
            self._feedback_started = True
            self._feedback_active = True
        elif not self._connected or self._needs_refresh:
            self._feedback_active = False
        self._paint_feedback()

    def _paint_feedback(self):
        for pid, feedback in self._button_feedback.items():
            selected = self._feedback_active and pid == self._feedback_profile
            feedback.border = ft.Border.all(1, "#664FC3F7" if selected else "transparent")

    def _pulse_feedback(self, _, pid):
        if pid != self._feedback_profile or not self._feedback_active:
            return
        self._feedback_active = False
        self._paint_feedback()
        self._on_update()

    def _act(self, operation, **kwargs):
        if operation not in ("read", "profile") and not self.custom_supported:
            return
        if not self._connected or self._busy or (operation != "read" and self._needs_refresh):
            return
        if self._on_action:
            if operation == "profile" and kwargs.get("profile") is not None:
                self._feedback_profile = hw_profile_id(kwargs["profile"])
            elif kwargs.get("custom_profile_id"):
                self._feedback_profile = kwargs["custom_profile_id"]
            else:
                self._feedback_profile = None
            self._paint_feedback()
            bands = kwargs.pop("bands", tuple(self.draft))
            self._on_action(operation, bands=bands, **kwargs)

    def _sw_act(self, operation, **kwargs):
        if self._software_eq is None or self._on_action is None:
            return
        if operation == "sw_setup" and self._sw_setup_busy:
            return
        self._on_action(operation, **kwargs)

    def _select(self, event):
        try:
            profile = int(event.control.value)
        except (TypeError, ValueError):
            return
        self._select_profile(profile)

    def _select_profile(self, profile):
        if profile in self._profiles and self._state:
            if profile != 10:
                self._active_hw_custom_id = None
                set_eq_active_hardware_custom_id(None)
            if profile != self._state.profile:
                self._act("profile", profile=profile)
            else:
                self._render()
                self._on_update()

    # ─────────────────────────────────────────────────────────────────────────
    # Unified Profile Creation / Editing Flow
    # ─────────────────────────────────────────────────────────────────────────

    def _use_hardware_bands_for_editor(self) -> bool:
        return (
            self.source == "hardware"
            and self.custom_supported
            and self._state is not None
            and self._state.custom is not None
        )

    def _editor_bound(self) -> int:
        if self._use_hardware_bands_for_editor():
            return int(self._state.custom.bound)
        return SOFTWARE_GAIN_BOUND

    def _editor_uses_integers(self) -> bool:
        return self._use_hardware_bands_for_editor()

    def _can_create_custom_profile(self) -> bool:
        if self._custom_uses_software():
            return bool(self._sw_status and self._sw_status.configured) and not self._sw_busy
        return bool(
            self._connected
            and not self._busy
            and not self._needs_refresh
            and self.custom_supported
            and self._state
            and self._state.custom
        )

    def _start_create_profile(self, *, from_current: bool = False) -> None:
        if not self._can_create_custom_profile():
            self._create_blocked_hint = True
            if self._software_eq is not None and self._custom_uses_software():
                self._sw_status = self._software_eq.status()
            self._render()
            self._on_update()
            return
        self._create_blocked_hint = False
        self._editor_mode = "create"
        self._editing_profile_id = None
        self._editor_icon = DEFAULT_CUSTOM_ICON
        self._profile_name_input.value = ""
        self._profile_name_error.visible = False
        if self._use_hardware_bands_for_editor():
            if from_current and self.draft:
                self._editor_draft = tuple((b.frequency, float(b.gain)) for b in self.draft)
            else:
                self._editor_draft = tuple((b.frequency, 0.0) for b in self._state.custom.bands)
        else:
            self._editor_draft = tuple(self._sw_draft) if from_current else default_software_bands()
        self._render()
        self._on_update()

    def _start_edit_profile(self, profile_id: str) -> None:
        custom = self._find_custom_profile(profile_id)
        if custom is None:
            return
        self._editor_mode = "edit"
        self._editing_profile_id = custom.id
        self._editor_icon = custom.icon
        self._profile_name_input.value = custom.name
        self._profile_name_error.visible = False
        if self._use_hardware_bands_for_editor():
            freqs = tuple(b.frequency for b in self._state.custom.bands)
            mapped = map_bands_to_target(custom.bands, freqs, self._state.custom.bound, integer=True)
            self._editor_draft = tuple((b.frequency, float(b.gain)) for b in mapped)
        else:
            self._editor_draft = map_bands_to_target(
                custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND,
            )
        self._render()
        self._on_update()

    def _cancel_editor(self) -> None:
        was_hw_editor = self._use_hardware_bands_for_editor()
        self._editor_mode = "live"
        self._editing_profile_id = None
        self._editor_draft = ()
        self._profile_name_error.visible = False
        if was_hw_editor and self._connected and not self._busy and not self._needs_refresh and self._state is not None:
            if self._state.profile == 10 and self._state.custom:
                self._act("preview", bands=self._state.custom.bands)
            elif self._state.profile in self._profiles:
                self._act("profile", profile=self._state.profile)
        elif self._software_eq is not None and self._custom_uses_software():
            if self.source == "hardware" and self._active_sw_custom_id is None:
                self._sw_act("sw_bypass")
            elif self.source == "hardware" and self._active_sw_custom_id is not None:
                active_custom = self._find_custom_profile(self._active_sw_custom_id)
                if active_custom is not None:
                    bands = map_bands_to_target(
                        active_custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND,
                    )
                    self._apply_software_bands(bands, profile_id=active_custom.id)
            elif self.source == "software":
                self._apply_software_bands(self._sw_draft, profile_id=self._sw_active_profile)
        self._render()
        self._on_update()

    def _select_editor_icon(self, icon_key: str) -> None:
        if icon_key in CUSTOM_PROFILE_ICON_KEYS and icon_key != self._editor_icon:
            self._editor_icon = icon_key
            self._render_icon_picker()
            self._on_update()

    def _render_icon_picker(self) -> None:
        buttons = []
        for key in CUSTOM_PROFILE_ICON_KEYS:
            selected = key == self._editor_icon
            buttons.append(
                ft.IconButton(
                    icon=EQ_ICON_KEY_MAP.get(key, ft.Icons.EQUALIZER),
                    icon_size=16,
                    icon_color=COLOR_TEXT_PRIMARY if selected else COLOR_HOME_MUTED,
                    width=34,
                    height=34,
                    padding=0,
                    on_click=lambda _, k=key: self._select_editor_icon(k),
                    style=ft.ButtonStyle(
                        bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_SURFACE,
                        side=ft.BorderSide(
                            1, COLOR_HOME_SELECTED_BORDER if selected else COLOR_HOME_BORDER,
                        ),
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                )
            )
        self._icon_picker.controls = [
            ft.Row(buttons[i:i + 6], spacing=6)
            for i in range(0, len(buttons), 6)
        ]

    def _save_editor(self) -> None:
        if self._editor_mode in ("create", "edit"):
            name = (self._profile_name_input.value or "").strip()
            if not name:
                self._profile_name_error.value = t("eq.profile_name_required")
                self._profile_name_error.visible = True
                self._on_update()
                return
            bands = self._editor_draft or default_software_bands()
            if self._editor_mode == "create":
                profile = new_custom_profile(name, bands, icon=self._editor_icon)
                self._custom_profiles.append(profile)
                self._save_custom_profiles()
                # Pin newly created custom profile to Home & Tray
                pinned = self._pinned_ids()
                if profile.id not in pinned:
                    self._save_pinned(self._scope_key(), [*pinned, profile.id])
                saved_id = profile.id
            else:
                saved_id = self._editing_profile_id
                self._custom_profiles = [
                    CustomEqProfile(item.id, name, bands, self._editor_icon)
                    if item.id == saved_id
                    else item
                    for item in self._custom_profiles
                ]
                self._save_custom_profiles()

            self._editor_mode = "live"
            self._editing_profile_id = None
            self._editor_draft = ()
            self._profile_name_error.visible = False

            # Apply the newly created/updated profile if possible in current source
            if saved_id and self._can_select_profile_id(saved_id):
                self.select_profile_id(saved_id)
            else:
                self._render()
                self._on_update()
            return

        # Live Custom EQ save
        if self.source == "software":
            set_eq_software_bands([[f, g] for f, g in self._sw_draft])
            self._apply_software_bands(self._sw_draft, profile_id=self._sw_active_profile)
            return
        self._act("save", bands=tuple(self.draft), custom_profile_id=self._active_hw_custom_id)

    def _reset_editor(self) -> None:
        if self._editor_mode in ("create", "edit"):
            self._editor_draft = tuple((freq, 0.0) for freq, _ in self._editor_draft)
            self._render()
            self._on_update()
            return
        if self.source == "software":
            self._sw_draft = default_software_bands()
            self._sw_active_profile = "sw:flat"
            set_eq_software_active_profile("sw:flat")
            set_eq_software_bands([[f, g] for f, g in self._sw_draft])
            self._apply_software_bands(self._sw_draft, profile_id="sw:flat")
            self._render()
            self._on_update()
            return
        self._active_hw_custom_id = None
        set_eq_active_hardware_custom_id(None)
        self._act("reset")

    def _delete_custom_profile(self, profile_id: str) -> None:
        self._custom_profiles = [item for item in self._custom_profiles if item.id != profile_id]
        self._save_custom_profiles()
        if self._editing_profile_id == profile_id:
            self._editor_mode = "live"
            self._editing_profile_id = None
            self._editor_draft = ()
        if self._active_hw_custom_id == profile_id:
            self._active_hw_custom_id = None
            set_eq_active_hardware_custom_id(None)
        if self._active_sw_custom_id == profile_id:
            self._active_sw_custom_id = None
            set_eq_active_software_custom_id(None)
            if self._software_eq is not None:
                self._sw_act("sw_bypass")
        if self._sw_active_profile == profile_id:
            self._sw_active_profile = "sw:flat"
            self._sw_draft = default_software_bands()
            set_eq_software_active_profile("sw:flat")
            set_eq_software_bands([[f, g] for f, g in self._sw_draft])
            if self.source == "software" and self._sw_status and self._sw_status.configured:
                self._apply_software_bands(self._sw_draft, profile_id="sw:flat")
        pinned = self._pinned_ids()
        if profile_id in pinned:
            self._save_pinned(self._scope_key(), [pid for pid in pinned if pid != profile_id])
        self._render()
        self._on_update()

    def _update_gain_label(self, index: int, text: str) -> None:
        label = self.rows.controls[index].controls[2]
        label.value = text
        try:
            label.update()
        except Exception:
            self._on_update()

    def _change(self, index, event):
        if self._editor_mode in ("create", "edit"):
            if not (0 <= index < len(self._editor_draft)):
                return
            freq, _ = self._editor_draft[index]
            bound = max(1, self._editor_bound())
            if self._editor_uses_integers():
                gain = float(max(-bound, min(bound, round(float(event.control.value)))))
                text = f"{int(gain):+d} dB"
            else:
                gain = max(-float(bound), min(float(bound), round(float(event.control.value) * 2) / 2.0))
                text = f"{gain:+.1f} dB"
            draft = list(self._editor_draft)
            draft[index] = (freq, gain)
            self._editor_draft = tuple(draft)
            self._update_gain_label(index, text)
            return

        if self.source == "software":
            if self._sw_busy or not (0 <= index < len(self._sw_draft)):
                return
            freq, _ = self._sw_draft[index]
            gain = round(float(event.control.value) * 2) / 2.0
            gain = max(-float(SOFTWARE_GAIN_BOUND), min(float(SOFTWARE_GAIN_BOUND), gain))
            draft = list(self._sw_draft)
            draft[index] = (freq, gain)
            self._sw_draft = tuple(draft)
            self._update_gain_label(index, f"{gain:+.1f} dB")
            return

        if (
            self._busy
            or not self._connected
            or self._needs_refresh
            or not self._state
            or not self._state.custom
            or not (0 <= index < len(self.draft))
        ):
            return
        band = self.draft[index]
        bound = max(1, int(self._state.custom.bound))
        gain = max(-bound, min(bound, round(float(event.control.value))))
        draft = list(self.draft)
        draft[index] = EqBand(band.frequency, gain)
        self.draft = tuple(draft)
        self._update_gain_label(index, f"{gain:+d} dB")

    def _change_end(self, _):
        if self._editor_mode in ("create", "edit"):
            if self._use_hardware_bands_for_editor() and self._connected and not self._busy and not self._needs_refresh:
                bound = max(1, int(self._state.custom.bound))
                preview_bands = tuple(
                    EqBand(int(f), max(-bound, min(bound, int(round(g)))))
                    for f, g in self._editor_draft
                )
                self._act("preview", bands=preview_bands)
            elif self._custom_uses_software() and self._sw_status and self._sw_status.configured:
                self._apply_software_bands(self._editor_draft)
            return
        if self.source == "software":
            set_eq_software_bands([[f, g] for f, g in self._sw_draft])
            if self._sw_status and self._sw_status.configured:
                self._apply_software_bands(self._sw_draft, profile_id=self._sw_active_profile)
            return
        self._act("preview")

    def begin(self, operation):
        if not self._connected or self._busy:
            return None
        self._token += 1
        self._busy = True
        self._feedback_started = False
        if self.source == "hardware":
            self.status.value = t("eq.reading" if operation == "read" else "eq.working")
            self.status.color = COLOR_DISABLED
        self._render()
        self._on_update()
        return self._token

    def begin_software(self, operation):
        if operation == "sw_setup" and self._sw_setup_busy:
            return None
        self._sw_token += 1
        self._sw_busy = True
        if operation == "sw_setup":
            self._sw_setup_busy = True
        if self.source == "software" and operation != "sw_bypass":
            self.status.value = t("eq.working")
            self.status.color = COLOR_DISABLED
        self._render()
        self._on_update()
        return self._sw_token

    def notification(self, result):
        if self._connected and not self._busy and result.state is not None:
            self._state = result.state
            if result.state.profile != 10:
                self._active_hw_custom_id = None
                set_eq_active_hardware_custom_id(None)
            if (
                self._active_sw_custom_id
                and result.state.profile is not None
                and result.state.profile != self._default_hardware_profile()
            ):
                self._active_sw_custom_id = None
                set_eq_active_software_custom_id(None)
                if self._software_eq is not None:
                    self._sw_act("sw_bypass")
            self._needs_refresh = False
            self._render()

    def complete(self, token, result, profiles, operation, **extra):
        if operation.startswith("sw_"):
            if operation == "sw_setup":
                self._sw_setup_busy = False
            if token != self._sw_token:
                return
            self._sw_busy = False
            if extra.get("software_status") is not None:
                self._sw_status = extra["software_status"]
            if operation != "sw_bypass":
                self.status.value = render(result.message) if result.message else ""
                self.status.color = "green" if result.success else "red"
            self._render()
            return

        if token != self._token or not self._connected or not self._busy:
            return
        self._busy = False
        self._needs_refresh = not result.success
        if result.state is not None:
            self._state = result.state
            self._profiles = tuple(p for p in profiles if p in PROFILE_KEYS)
            if operation != "preview":
                self.draft = result.state.custom.bands if result.state.custom else ()
            if operation == "read" and result.success and self.source == "hardware" and not self.custom_supported:
                if self._active_sw_custom_id:
                    custom = self._find_custom_profile(self._active_sw_custom_id)
                    default_hw = self._default_hardware_profile()
                    if (
                        custom is not None
                        and self._software_eq is not None
                        and (default_hw is None or result.state.profile == default_hw)
                    ):
                        self._sw_status = self._software_eq.status()
                        if self._sw_status.configured:
                            bands = map_bands_to_target(
                                custom.bands, SOFTWARE_BAND_FREQUENCIES, SOFTWARE_GAIN_BOUND,
                            )
                            self._sw_draft = bands
                            self._apply_software_bands(bands, profile_id=custom.id)
                        else:
                            self._active_sw_custom_id = None
                    else:
                        self._active_sw_custom_id = None
                        set_eq_active_software_custom_id(None)
            elif operation == "save" and result.success:
                custom_id = extra.get("custom_profile_id")
                self._active_hw_custom_id = custom_id
                set_eq_active_hardware_custom_id(custom_id)
            elif operation == "profile" and result.success and result.state.profile != 10:
                self._active_hw_custom_id = None
                set_eq_active_hardware_custom_id(None)
                if self._neutralizing_hw_for_sw:
                    self._neutralizing_hw_for_sw = False
                else:
                    self._active_sw_custom_id = None
                    set_eq_active_software_custom_id(None)
        else:
            self._neutralizing_hw_for_sw = False
        if self.source == "hardware":
            self.status.value = render(result.message)
            self.status.color = "green" if result.success else "red"
        self._render()

    def _build_profile_row(self, profile_id: str, *, custom: bool) -> ft.Container:
        active = self._active_profile_id() == profile_id
        pinned = self._is_pinned(profile_id)
        can_select = self._can_select_profile_id(profile_id)
        label = self._profile_label(profile_id)
        icon = self._profile_icon(profile_id)

        pin_color = (
            COLOR_TEXT_PRIMARY
            if active and pinned
            else ("white70" if active else (COLOR_HOME_SELECTED_BORDER if pinned else COLOR_HOME_MUTED))
        )
        action_color = "white70" if active else COLOR_HOME_MUTED

        select_area = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        icon,
                        size=16,
                        color=COLOR_TEXT_PRIMARY if active else COLOR_HOME_MUTED,
                    ),
                    ft.Text(
                        label,
                        size=13,
                        color=COLOR_TEXT_PRIMARY,
                        weight="w600" if active else "w400",
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            expand=True,
            padding=ft.Padding.symmetric(horizontal=8, vertical=7),
            border_radius=8,
            ink=can_select,
            opacity=1.0 if can_select else 0.5,
            on_click=(lambda _, pid=profile_id: self.select_profile_id(pid)) if can_select else None,
        )

        actions: list[ft.Control] = [
            ft.IconButton(
                icon=ft.Icons.PUSH_PIN if pinned else ft.Icons.PUSH_PIN_OUTLINED,
                icon_size=16,
                icon_color=pin_color,
                tooltip=t("eq.unpin_home_tray" if pinned else "eq.pin_home_tray"),
                on_click=lambda _, pid=profile_id: self._toggle_pin(pid),
                width=30,
                height=30,
                padding=0,
            ),
        ]
        if custom:
            actions.extend(
                [
                    ft.IconButton(
                        icon=ft.Icons.EDIT_OUTLINED,
                        icon_size=16,
                        icon_color=action_color,
                        tooltip=t("eq.edit_profile"),
                        on_click=lambda _, pid=profile_id: self._start_edit_profile(pid),
                        width=30,
                        height=30,
                        padding=0,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_size=16,
                        icon_color=action_color,
                        tooltip=t("eq.delete_profile"),
                        on_click=lambda _, pid=profile_id: self._delete_custom_profile(pid),
                        width=30,
                        height=30,
                        padding=0,
                    ),
                ]
            )

        return ft.Container(
            content=ft.Row(
                [select_area, *actions],
                spacing=2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.only(left=2, right=4, top=1, bottom=1),
            border_radius=10,
            bgcolor=COLOR_HOME_SELECTED if active else COLOR_HOME_CONTROL,
            border=ft.Border.all(
                1, COLOR_HOME_SELECTED_BORDER if active else COLOR_HOME_BORDER,
            ),
        )

    def _render_source_buttons(self) -> None:
        self.refresh_button.visible = False
        self.refresh_button.disabled = True

    def _render_home_quick_controls(self) -> None:
        is_sw = self.source == "software"
        self.quick_refresh_button.visible = False
        self.quick_refresh_button.disabled = True

        pinned = self._pinned_ids()
        active_id = self._active_profile_id()
        buttons = []
        for pid in pinned:
            can_select = self._can_select_profile_id(pid)
            selected = pid == active_id
            btn = ft.TextButton(
                content=ft.Column(
                    [
                        ft.Icon(self._profile_icon(pid), size=16, color=COLOR_TEXT_PRIMARY),
                        ft.Text(
                            self._profile_label(pid),
                            size=10,
                            color=COLOR_TEXT_PRIMARY,
                            style=ft.TextStyle(height=1.0),
                            text_align=ft.TextAlign.CENTER,
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                    spacing=2,
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                height=60,
                data=pid,
                disabled=not can_select,
                style=ft.ButtonStyle(
                    bgcolor=COLOR_HOME_SELECTED if selected else COLOR_HOME_CONTROL,
                    side=ft.BorderSide(
                        1, COLOR_HOME_SELECTED_BORDER if selected else COLOR_HOME_BORDER,
                    ),
                    color=COLOR_TEXT_PRIMARY,
                    shape=ft.RoundedRectangleBorder(radius=10),
                    padding=ft.Padding.symmetric(horizontal=2, vertical=2),
                ),
                on_click=lambda e: self.select_profile_id(e.control.data),
            )
            buttons.append(btn)

        wrappers = {}
        for button in buttons:
            pid = button.data
            feedback = self._button_feedback.get(pid)
            if feedback is None:
                feedback = ft.Container(
                    expand=True,
                    height=64,
                    padding=2,
                    border_radius=14,
                    border=ft.Border.all(1, "transparent"),
                    animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
                    on_animation_end=lambda e, p=pid: self._pulse_feedback(e, p),
                )
            feedback.content = button
            wrappers[pid] = feedback

        self._button_feedback = wrappers
        wrapper_list = list(wrappers.values())
        self.quick_profiles.controls = [
            ft.Row(wrapper_list[i:i + 5], spacing=4, height=64)
            for i in range(0, len(wrapper_list), 5)
        ]
        self.quick_status.value = self.status.value
        self.quick_status.color = self.status.color
        self.quick_status.visible = (
            (self._connected or is_sw)
            and not self._busy
            and not self._sw_busy
            and self.status.color == "red"
        )
        self._set_feedback(self._connected and self._busy and self._feedback_profile in wrappers)
        self._paint_feedback()

    def _build_band_rows(self, bands, *, bound: int, integer: bool, enabled: bool) -> None:
        self.sliders = []
        self.rows.controls = []
        safe_bound = max(1, int(bound))
        divisions = (2 * safe_bound) if integer else (safe_bound * 4)
        for index, item in enumerate(bands):
            freq = item.frequency if isinstance(item, EqBand) else item[0]
            raw_gain = item.gain if isinstance(item, EqBand) else item[1]
            clamped = max(-float(safe_bound), min(float(safe_bound), float(raw_gain)))
            gain = int(round(clamped)) if integer else round(clamped, 1)
            slider = ft.Slider(
                min=-safe_bound,
                max=safe_bound,
                divisions=divisions,
                value=gain,
                label="{value} dB",
                disabled=not enabled,
                expand=True,
                on_change=lambda e, i=index: self._change(i, e),
                on_change_end=self._change_end,
            )
            self.sliders.append(slider)
            gain_text = f"{int(gain):+d} dB" if integer else f"{float(gain):+.1f} dB"
            self.rows.controls.append(
                ft.Row(
                    [
                        ft.Text(format_frequency(freq), size=11, color=COLOR_HOME_MUTED, width=48),
                        slider,
                        ft.Text(
                            gain_text,
                            size=11,
                            color=COLOR_TEXT_PRIMARY,
                            width=52,
                            text_align=ft.TextAlign.RIGHT,
                        ),
                    ],
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

    def _render(self):
        self._render_source_buttons()

        is_sw = self.source == "software"
        uses_sw_for_custom = self._custom_uses_software()
        if uses_sw_for_custom and self._software_eq is not None and self._sw_status is None:
            self._sw_status = self._software_eq.status()

        can_create = self._can_create_custom_profile()
        if can_create:
            self._create_blocked_hint = False
        self._new_profile_button.style = ft.ButtonStyle(
            color=COLOR_HOME_SELECTED_BORDER if can_create else COLOR_HOME_MUTED,
            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        )
        blocked_reason = ""
        if not can_create:
            if uses_sw_for_custom and self._sw_status is not None:
                blocked_reason = render(self._sw_status.detail)
            else:
                blocked_reason = t("eq.connect")
        self._new_profile_button.tooltip = blocked_reason if not can_create else None
        self._blocked_hint_bar.visible = self._create_blocked_hint and not can_create and bool(blocked_reason)
        self._blocked_hint_text.value = blocked_reason

        # Software setup banner (at bottom; highlighted when user attempted to create a profile)
        show_sw_banner = (
            uses_sw_for_custom
            and (self._device_connected or is_sw or self._create_blocked_hint)
            and self._sw_status is not None
            and not self._sw_status.configured
        )
        if show_sw_banner:
            self._sw_setup_banner.visible = True
            self._sw_setup_text.value = render(self._sw_status.detail)
            self._sw_setup_btn.visible = self._sw_status.available
            self._sw_setup_btn.disabled = self._sw_busy
            self._sw_download_btn.visible = (
                not self._sw_status.available and self._sw_status.backend == "equalizer_apo"
            )
            self._sw_refresh_btn.disabled = self._sw_busy
            self._sw_include_text.value = self._sw_status.include_line
            self._sw_include_text.visible = bool(self._sw_status.include_line and self._sw_status.available)
            self._sw_setup_banner.border = ft.Border.all(
                1, "#88FFC107" if self._create_blocked_hint else COLOR_HOME_BORDER,
            )
        else:
            self._sw_setup_banner.visible = False

        # Status visibility
        if is_sw:
            self.status.visible = bool(self.status.value) and (
                self._sw_busy or self.status.color == "red"
            )
        else:
            self.status.visible = not self._connected or self._busy or self.status.color == "red"

        # Built-in & Custom profile rows
        builtins = self._available_builtin_ids()
        if builtins:
            self._builtin_profiles_list.controls = [
                self._build_profile_row(pid, custom=False) for pid in builtins
            ]
        else:
            self._builtin_profiles_list.controls = [
                ft.Text(t("eq.connect"), size=12, color=COLOR_DISABLED)
            ]

        if self._custom_profiles:
            self._custom_profiles_list.controls = [
                self._build_profile_row(item.id, custom=True) for item in self._custom_profiles
            ]
        else:
            self._custom_profiles_list.controls = [
                ft.Text(t("eq.no_custom_profiles"), size=12, color=COLOR_DISABLED)
            ]

        # Unified Custom EQ / Profile Editor card
        in_profile_mode = self._editor_mode in ("create", "edit")
        self._profile_name_box.visible = in_profile_mode
        self._cancel_editor_btn.visible = in_profile_mode

        if in_profile_mode:
            self.custom_body.visible = True
            self._custom_heading.value = (
                t("eq.new_profile") if self._editor_mode == "create" else t("eq.edit_profile")
            )
            self._render_icon_picker()
            self.save_button.disabled = False
            self.save_as_button.visible = False
            self.reset_button.disabled = False
            self._build_band_rows(
                self._editor_draft,
                bound=self._editor_bound(),
                integer=self._editor_uses_integers(),
                enabled=True,
            )
        elif is_sw:
            configured = bool(self._sw_status and self._sw_status.configured)
            editor_enabled = configured and not self._sw_busy
            self.custom_body.visible = True
            self._custom_heading.value = t("eq.custom")
            self.save_button.disabled = not editor_enabled
            self.save_as_button.visible = True
            self.save_as_button.disabled = self._sw_busy
            self.reset_button.disabled = not editor_enabled
            self._build_band_rows(
                self._sw_draft,
                bound=SOFTWARE_GAIN_BOUND,
                integer=False,
                enabled=editor_enabled,
            )
        else:
            hw_enabled = self._connected and not self._busy and not self._needs_refresh
            show_hw_custom = bool(self.custom_supported and self._state and self._state.custom)
            self.custom_body.visible = show_hw_custom
            self._custom_heading.value = t("eq.custom")
            self.save_button.disabled = self.reset_button.disabled = not (hw_enabled and show_hw_custom)
            self.save_as_button.visible = show_hw_custom
            self.save_as_button.disabled = not (hw_enabled and show_hw_custom)
            if show_hw_custom:
                self._build_band_rows(
                    self.draft,
                    bound=int(self._state.custom.bound),
                    integer=True,
                    enabled=hw_enabled,
                )
            else:
                self.sliders = []
                self.rows.controls = []

        # Keep legacy dropdown updated for compatibility
        current = self._state.profile if self._state else None
        self.profile.options = [ft.DropdownOption(str(p), t("eq." + PROFILE_KEYS[p])) for p in self._profiles]
        self.profile.value = str(current) if current is not None else None
        self.profile.disabled = not (self._connected and not self._busy and not self._needs_refresh and current is not None)

        self._render_home_quick_controls()
