"""Apply device and device-setting topics to the UI."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import flet as ft

from app.events.topics import (
    CapabilitiesChangedMessage,
    CatalogDeviceMessage,
    ConfigNotificationMessage,
    ConnectionReportStatusMessage,
    ConnectionStateMessage,
    DeviceCandidatesMessage,
    DeviceIdentityMessage,
    EqSettingsMessage,
    FirmwareInfoMessage,
    GestureSettingsMessage,
    NoiseNotificationMessage,
    NoiseSettingsMessage,
    PubSubTopic,
    SpatialNotificationMessage,
    SpatialSettingsMessage,
    StatusMessage,
)


class DeviceEvents:
    def __init__(self, *, settings, status_card, latency, tray, notifications,
                 get_capabilities, get_identity, get_session, is_connected,
                 refresh_latency, update_page, battery_history=None, get_device_id=None,
                 get_device_name=None, request_content_fit=None):
        self._settings = settings
        self._status_card = status_card
        self._latency = latency
        self._tray = tray
        self._notifications = notifications
        self._get_capabilities = get_capabilities
        self._get_identity = get_identity
        self._get_session = get_session
        self._is_connected = is_connected
        self._refresh_latency = refresh_latency
        self._update_page = update_page
        self._battery_history = battery_history
        self._get_device_id = get_device_id
        self._get_device_name = get_device_name
        self._request_content_fit = request_content_fit
        self._latest_report = float("-inf")
        self._report_state = None

    def _commit(self, *, fit_content: bool = False):
        self._update_page()
        if fit_content and self._request_content_fit is not None:
            self._request_content_fit()

    def topic_handlers(self):
        return {
            PubSubTopic.STATUS: self.on_status,
            PubSubTopic.CONNECTION_STATE: self.on_connection_state,
            PubSubTopic.CONNECTION_REPORT_STATUS: self.on_report_status,
            PubSubTopic.DEVICE_CANDIDATES: self.on_candidates,
            PubSubTopic.CATALOG_DEVICE: self.on_catalog_device,
            PubSubTopic.CAPABILITIES_CHANGED: self.on_capabilities_changed,
            PubSubTopic.DEVICE_IDENTITY: self.on_identity,
            PubSubTopic.FIRMWARE_INFO: self.on_firmware,
            PubSubTopic.GESTURE_SETTINGS: self.on_gesture_settings,
            PubSubTopic.EQ_SETTINGS: self.on_eq_settings,
            PubSubTopic.NOISE_SETTINGS: self.on_noise_settings,
            PubSubTopic.NOISE_NOTIFICATION: self.on_noise_notification,
            PubSubTopic.SPATIAL_SETTINGS: self.on_spatial_settings,
            PubSubTopic.SPATIAL_NOTIFICATION: self.on_spatial_notification,
            PubSubTopic.CONFIG_NOTIFICATION: self.on_config_notification,
        }

    def on_status(self, message: StatusMessage) -> None:
        self._status_card.update_status(message.get("text", ""), message.get("color", "white"))
        self._update_page()

    def on_connection_state(self, message: ConnectionStateMessage) -> None:
        state, reason = message.get("state", ""), message.get("reason", "")
        device_id = self._get_device_id() if self._get_device_id is not None else None
        if state == "connected":
            caps = self._get_capabilities() if self._get_capabilities is not None else None
            bt_name = (self._get_device_name() or "").strip() if self._get_device_name is not None else ""
            device_name = bt_name or (caps.name if caps is not None else "")
            self._settings.equalizer.set_device_context(device_name, device_id or "", reapply=False)
        elif state in {"disconnected", "failed"}:
            self._settings.equalizer.set_device_context("", "", reapply=False)
        self._refresh_capabilities()
        self._notifications.on_connection_state(state)
        self._settings.update_connection_state(state, reason)
        self._status_card.update_connection_state(state, reason)
        if state == "connected":
            self._settings.battery_section.set_device(device_id)
        elif state in {"disconnected", "failed"}:
            if self._battery_history is not None:
                self._battery_history.mark_disconnected(device_id)
        self._commit(fit_content=True)

    def on_report_status(self, message: ConnectionReportStatusMessage) -> None:
        if message.get("action") not in {"bluetooth_connect", "bluetooth_discovery", "bluetooth_receive"}:
            return
        state = message.get("state")
        if state not in {"queued", "sent", "failed"}:
            return
        try:
            occurred_at = datetime.fromisoformat(message.get("occurred_at", "").replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError, AttributeError):
            return
        if (occurred_at < self._latest_report
                or (occurred_at == self._latest_report and state == "queued"
                    and self._report_state in {"sent", "failed"})):
            return
        self._latest_report = occurred_at
        self._report_state = state
        self._settings.connection_panel.update_report_status(state)
        self._commit(fit_content=True)

    def on_candidates(self, message: DeviceCandidatesMessage) -> None:
        devices = message["devices"]
        selector = self._settings.connection_panel.device_selector
        selector.options = [ft.DropdownOption(address, name) for name, address in devices]
        selector.visible = len(devices) > 1
        self._commit(fit_content=True)

    def _session_matches(self, message: Mapping[str, Any]) -> bool:
        if self._get_session is None or "session" not in message or message["session"] is None:
            return True
        return message["session"] == self._get_session()

    def on_catalog_device(self, message: CatalogDeviceMessage) -> None:
        if not self._session_matches(message):
            return
        name, image_path = message.get("name", ""), message.get("image_path", "")
        self._tray.set_device(name, image_path)
        self._settings.set_catalog_device(name, image_path)
        self._status_card.update_catalog_device(name, image_path)
        self._update_page()

    def on_capabilities_changed(self, message: CapabilitiesChangedMessage) -> None:
        if not self._session_matches(message):
            return
        self._refresh_capabilities()
        self._commit(fit_content=True)

    def _refresh_capabilities(self):
        if self._get_capabilities is not None:
            capabilities = self._get_capabilities()
            self._settings.set_capabilities(capabilities)
            self._latency.set_device_capabilities(capabilities)
            self._latency.refresh_device_state()
            self._tray.refresh_menu()

    def on_identity(self, message: DeviceIdentityMessage) -> None:
        self._settings.set_device_identity_result(message["text"])
        self._update_page()

    def on_firmware(self, message: FirmwareInfoMessage) -> None:
        identity = message.get("identity")
        if identity is not None and self._get_identity is not None and self._get_identity() is identity:
            self._settings.set_firmware_version(identity.firmware_version)
            self._refresh_capabilities()
            self._commit(fit_content=True)

    def on_gesture_settings(self, message: GestureSettingsMessage) -> None:
        self._settings.gestures.complete(message["token"], message["result"], message["capabilities"])
        self._update_page()

    def on_eq_settings(self, message: EqSettingsMessage) -> None:
        self._settings.equalizer.complete(
            message["token"],
            message["result"],
            message["profiles"],
            message["operation"],
            custom_profile_id=message.get("custom_profile_id"),
            software_status=message.get("software_status"),
            profile_id=message.get("profile_id"),
        )
        self._settings.refresh_connection_panel()
        self._commit(fit_content=True)

    def on_noise_settings(self, message: NoiseSettingsMessage) -> None:
        self._settings.noise.complete(message["token"], message["state"], message.get("error"))
        self._commit(fit_content=True)

    def on_noise_notification(self, message: NoiseNotificationMessage) -> None:
        if self._get_session and message["session"] != self._get_session():
            return
        self._settings.noise.notification(message["session"], message["state"])
        self._commit(fit_content=True)

    def on_spatial_settings(self, message: SpatialSettingsMessage) -> None:
        self._settings.spatial.complete(message["token"], message["state"], message.get("error"))
        self._commit(fit_content=True)

    def on_spatial_notification(self, message: SpatialNotificationMessage) -> None:
        if self._get_session and message["session"] != self._get_session():
            return
        self._settings.spatial.notification(message["session"], message["state"])
        self._commit(fit_content=True)

    def on_config_notification(self, message: ConfigNotificationMessage) -> None:
        if (self._get_session is None or message["session"] != self._get_session()
                or (self._is_connected and not self._is_connected())):
            return
        records = message["records"]
        fit_content = False
        if message.get("eq") is not None:
            self._settings.equalizer.notification(message["eq"])
            fit_content = True
        if message.get("gestures") is not None:
            self._settings.gestures.notification(message["gestures"])
        if 47 in records:
            status = self._refresh_latency(commit=False)
            if status is not None:
                self._status_card.update_status(*status)
            fit_content = True
        self._commit(fit_content=fit_content)
