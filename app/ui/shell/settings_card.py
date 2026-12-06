"""Settings card UI components."""

from typing import Callable

import flet as ft

from app.events.topics import Publisher
from app.i18n import t
from features.battery.history import BatteryHistoryStore
from features.battery.section import BatterySection
from features.device.catalog.capabilities import DeviceCapabilities
from features.device.identity import create_device_info_section
from features.device.info import DeviceInfoSection
from features.equalizer.view import EqualizerSettings
from features.gestures.view import GestureSettings
from features.latency.auto_mode import AutoModeSettingsAccordion
from features.latency.view import LowLatencyModeSettingItem
from features.noise.protocol import noise_capabilities, noise_backend_enabled
from features.noise.view import NoiseSettings
from features.spatial.protocol import spatial_capabilities, spatial_backend_enabled
from features.spatial.view import SpatialSettings
from features.settings.controller import SettingsController
from features.settings.view import GeneralSection

from ..constants import (
    CARD_BORDER_RADIUS,
    COLOR_BG,
    COLOR_HOME_BORDER,
    COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED,
    COLOR_HOME_SELECTED_BORDER,
)
from ..localization import refresh_translations
from .home_controls import HomeControls


class SettingsCard(ft.Container):
    """Card containing settings options."""

    def __init__(
        self,
        *,
        general: GeneralSection | None = None,
        battery_section: BatterySection | None = None,
        identity_section: DeviceInfoSection | None = None,
        gestures: GestureSettings | None = None,
        equalizer: EqualizerSettings | None = None,
        noise: NoiseSettings | None = None,
        spatial: SpatialSettings | None = None,
        latency_item: LowLatencyModeSettingItem | None = None,
        auto_settings: AutoModeSettingsAccordion | None = None,
        on_update: Callable[[], None] = lambda: None,
    ):
        self._capabilities = DeviceCapabilities()
        self._connected = False
        self._compact_navigation = False
        self.latency_item = latency_item if latency_item is not None else LowLatencyModeSettingItem()
        self.auto_settings = (
            auto_settings if auto_settings is not None else AutoModeSettingsAccordion({}, {}, "windows")
        )
        self.identity_section = identity_section if identity_section is not None else DeviceInfoSection(None)
        self.identity_item = self.identity_section.identity_item
        self.identity_image = self.identity_section.device_image
        self.identity_name = self.identity_section.name_text
        self.identity_model = self.identity_section.model_text
        self.identity_firmware = self.identity_section.firmware_text

        self.gestures = gestures if gestures is not None else GestureSettings(on_update=on_update)
        self.equalizer = equalizer if equalizer is not None else EqualizerSettings(on_update=on_update)
        self.equalizer.on_home_visibility_change = self._render_capabilities
        self.noise = noise if noise is not None else NoiseSettings(on_update=on_update)
        self.spatial = spatial if spatial is not None else SpatialSettings(on_update=on_update)
        self.home_controls_card = HomeControls(
            self.latency_item, self.noise.quick_controls, self.equalizer.quick_controls,
            self.spatial.quick_controls,
        )
        self.connection_panel = self.home_controls_card.connection_panel
        self.connection_card = self.home_controls_card.connection_card
        self.connected_controls = self.home_controls_card.connected_controls
        self.latency_card = self.home_controls_card.latency_card
        self.noise_card = self.home_controls_card.noise_card
        self.spatial_card = self.home_controls_card.spatial_card
        self.equalizer_card = self.home_controls_card.equalizer_card
        self.device_components = {"gestures": self.gestures}
        general = general if general is not None else GeneralSection()
        self.battery_section = (
            battery_section if battery_section is not None else BatterySection(on_update=on_update)
        )
        self.startup_item = general.startup_item
        self.language_selector = general.language_selector
        self._on_update = on_update
        self._selected_section = "general"
        self._sections = {
            "general": general,
            "battery": self.battery_section,
            "equalizer": self.equalizer,
            "spatial": self.spatial,
            "auto": self.auto_settings,
            "gestures": self.gestures, "identity": self.identity_section,
        }
        self.gestures.toggle_button.visible = False
        self.gestures.controls[0].visible = False
        self.equalizer.toggle.visible = False
        self._menu = ft.Column(spacing=4, width=150)
        self._menu_items = {}
        self._section_title = ft.Text(size=17, weight="w600", color="white")
        self._section_surface = ft.Container(
            content=ft.Column(list(self._sections.values()), spacing=0,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=0,
        )
        self._section_column = ft.Column([self._section_title, self._section_surface],
                                         spacing=14, expand=True,
                                         horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        items = ft.Row([self._menu, self._section_column], spacing=16,
                       vertical_alignment=ft.CrossAxisAlignment.START)

        super().__init__(
            content=ft.Column(
                [items], spacing=0, scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            bgcolor=COLOR_BG,
            border=ft.Border.all(1, COLOR_HOME_BORDER),
            border_radius=CARD_BORDER_RADIUS,
            padding=14
        )
        self._render_capabilities()

    def set_capabilities(self, capabilities):
        if capabilities != self._capabilities:
            self.gestures.set_connection(False)
            self.equalizer.set_connection(False)
            self.noise.set_connection(False)
            self.spatial.set_connection(False)
        self._capabilities = capabilities
        self._render_capabilities()

    def _render_capabilities(self):
        caps = self._capabilities
        self.identity_section.set_device(
            caps.name if self._connected else "", caps.model if self._connected else "",
        )
        available = {
            feature: self._connected and caps.supports(feature)
            for feature in ("latency", "eq", "gestures")
        }
        self.noise.capabilities = noise_capabilities(caps)
        noise_available = self._connected and bool(self.noise.capabilities.modes)
        self.spatial.capabilities = spatial_capabilities(caps)
        spatial_available = self._connected and self.spatial.capabilities.supported
        self.equalizer.set_connection(available["eq"], capabilities=caps, device_connected=self._connected)
        self.home_controls_card.update_available_controls(
            connected=self._connected, latency=available["latency"],
            noise=noise_available,
            spatial=False,
            equalizer=available["eq"] or self.equalizer.software_home_visible,
        )
        self.noise.set_connection(noise_available, noise_backend_enabled(caps))
        self.spatial.set_connection(spatial_available, spatial_backend_enabled(caps))
        self.battery_section.set_connected(self._connected and caps.supports("battery"))
        for feature, panel in self.device_components.items():
            panel.visible = available[feature]
            panel.set_connection(panel.visible)
        self.refresh_connection_panel()
        self._available_sections = {
            "general": True,
            "battery": True,
            "equalizer": True,
            "spatial": spatial_available,
            "auto": available["latency"],
            "gestures": available["gestures"],
            "identity": True,
        }
        if not self._available_sections[self._selected_section]:
            self._selected_section = "general"
        self._render_sections()

    def _render_sections(self):
        labels = {
            "general": (ft.Icons.SETTINGS_OUTLINED, "settings.general"),
            "battery": (ft.Icons.BATTERY_STD, "settings.battery"),
            "equalizer": (ft.Icons.GRAPHIC_EQ, "eq.title"),
            "spatial": (ft.Icons.SURROUND_SOUND, "spatial.title"),
            "auto": (ft.Icons.SPORTS_ESPORTS, "auto.title"),
            "gestures": (ft.Icons.TOUCH_APP, "gesture.title"),
            "identity": (ft.Icons.INFO_OUTLINE, "settings.device_info"),
        }
        self._section_title.value = t(labels[self._selected_section][1])
        self._menu.width = 52 if self._compact_navigation else 150
        for key, (icon, label) in labels.items():
            selected = key == self._selected_section
            if key not in self._menu_items:
                item = ft.Container(
                    content=ft.Row([ft.Icon(icon, size=20),
                                    ft.Text(size=12, expand=True, max_lines=2)], spacing=10),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=12), border_radius=12,
                    ink=True, on_click=lambda e, section=key: self.select_section(section),
                )
                self._menu_items[key] = item
                self._menu.controls.append(item)
            item = self._menu_items[key]
            item.visible = self._available_sections[key]
            item.tooltip = t(label)
            item.bgcolor = COLOR_HOME_SELECTED if selected else "transparent"
            item.gradient = (ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                colors=[COLOR_HOME_SELECTED_BORDER, COLOR_HOME_SELECTED]) if selected else None)
            item.border = ft.Border.all(1, COLOR_HOME_SELECTED_BORDER if selected else "transparent")
            item.shadow = (ft.BoxShadow(blur_radius=10, color="#302463FF",
                                       offset=ft.Offset(0, 3)) if selected else None)
            row = item.content
            row.alignment = (ft.MainAxisAlignment.CENTER if self._compact_navigation
                             else ft.MainAxisAlignment.START)
            row.controls[0].color = "white" if selected else COLOR_HOME_MUTED
            text = row.controls[1]
            text.value = t(label)
            text.color = "white" if selected else COLOR_HOME_MUTED
            text.weight = "w600" if selected else "w400"
            text.visible = not self._compact_navigation
        for key, panel in self._sections.items():
            panel.visible = key == self._selected_section and self._available_sections[key]
        for key, panel in (("gestures", self.gestures),):
            active = key == self._selected_section and self._available_sections[key]
            if panel._opened != active:
                panel._toggle(None)

    def set_viewport_width(self, width: float) -> bool:
        compact = width < 500
        if compact == self._compact_navigation:
            return False
        self._compact_navigation = compact
        self._render_sections()
        return True

    def select_section(self, section):
        if not self._available_sections.get(section) or section == self._selected_section:
            return
        self._selected_section = section
        if section == "battery":
            self.battery_section.refresh()
        elif section == "equalizer":
            self.equalizer.refresh()
        elif section == "spatial":
            self.spatial.refresh()
        self._render_sections()
        self._on_update()

    def set_firmware_version(self, version: str | None) -> None:
        self.identity_section.set_firmware_version(version)

    def set_catalog_device(self, name: str, image_path: str = "") -> None:
        self.identity_section.set_catalog_device(name, image_path)

    def update_connection_state(self, state: str, reason: str = "") -> None:
        """Show device controls only while the earbuds are connected."""
        self.connection_panel.update_connection_state(state, reason)
        connected = state == "connected"
        self._connected = connected
        if not connected:
            self.set_firmware_version(None)
        self._render_capabilities()

    def _waiting_for_initial_eq(self) -> bool:
        return (
            self.equalizer.source == "hardware"
            and self._connected
            and self._capabilities.supports("eq")
            and not self.equalizer.ready
        )

    def refresh_connection_panel(self):
        waiting = self._waiting_for_initial_eq()
        failure_reason = None
        if waiting and self.equalizer.initial_read_failed:
            failure_reason = self.equalizer.status.value or ""
        self.home_controls_card.refresh_connection_panel(
            connected=self._connected, waiting_for_eq=waiting,
            eq_failure_reason=failure_reason,
        )

    def retry_connection(self, reconnect):
        if self._waiting_for_initial_eq():
            self.equalizer.retry_initial_read()
            self.refresh_connection_panel()
            self._on_update()
        else:
            reconnect()

    def set_latency_mode(self, mode: str) -> None:
        self.latency_item.set_mode(mode)

    def set_device_identity_result(self, text: str, pending: bool = False) -> None:
        self.identity_section.set_lookup_result(text, pending)

    def set_low_latency_rules(self, platform: str, exclusions: list[str], inclusions: list[str]) -> None:
        self.auto_settings.set_rules(platform, exclusions, inclusions)

    def set_wait_until_app_close(self, enabled: bool) -> None:
        self.auto_settings.set_wait_until_app_close(enabled)

    @property
    def startup_switch(self) -> ft.Switch:
        """Access the underlying switch for startup setting."""
        return self.startup_item.switch

    def refresh_translations(self) -> None:
        refresh_translations(self)
        refresh_translations(self.home_controls_card)


def create_settings_card(
    *, controller, latency, publish: Publisher,
    update_status: Callable[[str, str], None], on_update: Callable[[], None],
    on_language_change: Callable | None = None,
    battery_history: BatteryHistoryStore | None = None,
    device_id: str | None = None,
    on_refresh_battery: Callable[[], None] | None = None,
    on_idle_disconnect_change: Callable[[bool], None] | None = None,
    on_idle_minutes_change: Callable[[int], None] | None = None,
    software_eq=None,
) -> SettingsCard:
    """Assemble the settings and home controls from their feature views."""
    general = SettingsController(
        update_status=update_status, on_update=on_update, on_language_change=on_language_change,
    )
    return SettingsCard(
        general=general.view,
        battery_section=BatterySection(
            history=battery_history,
            device_id=device_id,
            on_refresh=on_refresh_battery,
            on_idle_disconnect_change=on_idle_disconnect_change,
            on_idle_minutes_change=on_idle_minutes_change,
            on_update=on_update,
        ),
        identity_section=create_device_info_section(
            controller, publish=publish, on_update=on_update, update_status=update_status,
        ),
        gestures=GestureSettings.for_device(controller, publish, on_update),
        equalizer=EqualizerSettings.for_device(controller, publish, on_update, software_eq=software_eq),
        noise=NoiseSettings.for_device(controller, publish, on_update),
        spatial=SpatialSettings.for_device(controller, publish, on_update),
        latency_item=LowLatencyModeSettingItem.for_controller(latency),
        auto_settings=AutoModeSettingsAccordion.for_controller(latency),
        on_update=on_update,
    )
