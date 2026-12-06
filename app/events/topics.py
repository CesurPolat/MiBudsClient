"""Message types shared by application PubSub publishers and subscribers."""

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any, Literal, NotRequired, Protocol, TypedDict, Unpack, overload


class PubSubTopic(str, Enum):
    APP = "app"
    AUTO_HOLD_RELEASED = "auto_hold_released"
    BATTERY = "battery"
    CAPABILITIES_CHANGED = "capabilities_changed"
    CATALOG_DEVICE = "catalog_device"
    CONFIG_NOTIFICATION = "config_notification"
    CONNECTION_EVENT = "connection_event"
    CONNECTION_NOTIFICATION_TIMEOUT = "connection_notification_timeout"
    CONNECTION_REPORT_STATUS = "connection_report_status"
    CONNECTION_STATE = "connection_state"
    DEBUG_CONSOLE = "debug_console"
    DEVICE_CANDIDATES = "device_candidates"
    DEVICE_IDENTITY = "device_identity"
    EQ_SETTINGS = "eq_settings"
    ERROR_REPORT = "error_report"
    ERROR_REPORT_STATUS = "error_report_status"
    FIRMWARE_INFO = "firmware_info"
    FULLSCREEN_STATE = "fullscreen_state"
    GESTURE_SETTINGS = "gesture_settings"
    LANGUAGE = "language"
    LATENCY = "latency"
    NOISE_NOTIFICATION = "noise_notification"
    NOISE_SETTINGS = "noise_settings"
    SPATIAL_NOTIFICATION = "spatial_notification"
    SPATIAL_SETTINGS = "spatial_settings"
    REPORT_EXCEPTION = "report_exception"
    STATUS = "status"
    TRAY_DEVICE_ACTION = "tray_device_action"
    UPDATE_NOTIFICATION = "update_notification"
    WINDOW = "window"


class AppMessage(TypedDict):
    action: str


class AutoHoldReleasedMessage(TypedDict):
    app_id: str


class BatteryMessage(TypedDict):
    left: NotRequired[int]
    right: NotRequired[int]
    case: NotRequired[int]
    transient: NotRequired[bool]
    session: NotRequired[int | None]


class CapabilitiesChangedMessage(TypedDict):
    session: NotRequired[int | None]


class CatalogDeviceMessage(TypedDict):
    name: str
    image_path: str
    session: NotRequired[int | None]


class ConfigNotificationMessage(TypedDict):
    session: int | None
    records: Mapping[int, Any]
    eq: Any
    gestures: NotRequired[Any]


class ConnectionEventMessage(TypedDict):
    event: str


class ConnectionNotificationTimeoutMessage(TypedDict):
    token: int


class ConnectionReportStatusMessage(TypedDict):
    action: str
    state: str
    occurred_at: str


class ConnectionStateMessage(TypedDict):
    state: str
    reason: NotRequired[Any]


class DebugConsoleMessage(TypedDict):
    action: str


class DeviceCandidatesMessage(TypedDict):
    devices: Sequence[tuple[str, str]]


class DeviceIdentityMessage(TypedDict):
    text: Any


class EqSettingsMessage(TypedDict):
    token: Any
    result: Any
    profiles: Any
    operation: str
    custom_profile_id: NotRequired[int | None]
    software_status: NotRequired[Any]
    profile_id: NotRequired[str | None]


class ErrorReportMessage(TypedDict):
    report: Any


class ErrorReportStatusMessage(TypedDict):
    state: str


class FirmwareInfoMessage(TypedDict):
    identity: Any


class FullscreenStateMessage(TypedDict):
    is_fullscreen: bool
    app_id: str


class GestureSettingsMessage(TypedDict):
    token: Any
    result: Any
    capabilities: Any


class LanguageMessage(TypedDict):
    language: str


class LatencyMessage(TypedDict):
    enabled: NotRequired[bool | None]
    mode: NotRequired[str]
    source: NotRequired[str]


class NoiseNotificationMessage(TypedDict):
    session: int | None
    state: Any


class NoiseSettingsMessage(TypedDict):
    token: Any
    state: Any
    error: NotRequired[Any]


class SpatialNotificationMessage(TypedDict):
    session: int | None
    state: Any


class SpatialSettingsMessage(TypedDict):
    token: Any
    state: Any
    error: NotRequired[Any]


class ReportExceptionMessage(TypedDict):
    error: BaseException
    action: NotRequired[str]


class StatusMessage(TypedDict):
    text: Any
    color: NotRequired[str]


class TrayDeviceActionMessage(TypedDict):
    session: int | None
    feature: Literal["eq", "noise", "latency"]
    operation: str
    profile: NotRequired[int]
    profile_id: NotRequired[str]
    mode: NotRequired[int | str | None]
    level: NotRequired[int | None]
    enabled: NotRequired[bool | None]


class UpdateNotificationMessage(TypedDict):
    latest_ver: str


class WindowMessage(TypedDict):
    action: Literal["show", "hide"]


class Publisher(Protocol):
    @overload
    def __call__(self, topic: Literal[PubSubTopic.APP], /, **message: Unpack[AppMessage]) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.AUTO_HOLD_RELEASED], /, **message: Unpack[AutoHoldReleasedMessage],
    ) -> None: ...

    @overload
    def __call__(self, topic: Literal[PubSubTopic.BATTERY], /, **message: Unpack[BatteryMessage]) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CAPABILITIES_CHANGED], /, **message: Unpack[CapabilitiesChangedMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CATALOG_DEVICE], /, **message: Unpack[CatalogDeviceMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CONFIG_NOTIFICATION], /, **message: Unpack[ConfigNotificationMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CONNECTION_EVENT], /, **message: Unpack[ConnectionEventMessage],
    ) -> None: ...

    @overload
    def __call__(
        self,
        topic: Literal[PubSubTopic.CONNECTION_NOTIFICATION_TIMEOUT],
        /,
        **message: Unpack[ConnectionNotificationTimeoutMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CONNECTION_REPORT_STATUS], /, **message: Unpack[ConnectionReportStatusMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.CONNECTION_STATE], /, **message: Unpack[ConnectionStateMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.DEBUG_CONSOLE], /, **message: Unpack[DebugConsoleMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.DEVICE_CANDIDATES], /, **message: Unpack[DeviceCandidatesMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.DEVICE_IDENTITY], /, **message: Unpack[DeviceIdentityMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.EQ_SETTINGS], /, **message: Unpack[EqSettingsMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.ERROR_REPORT], /, **message: Unpack[ErrorReportMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.ERROR_REPORT_STATUS], /, **message: Unpack[ErrorReportStatusMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.FIRMWARE_INFO], /, **message: Unpack[FirmwareInfoMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.FULLSCREEN_STATE], /, **message: Unpack[FullscreenStateMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.GESTURE_SETTINGS], /, **message: Unpack[GestureSettingsMessage],
    ) -> None: ...

    @overload
    def __call__(self, topic: Literal[PubSubTopic.LANGUAGE], /, **message: Unpack[LanguageMessage]) -> None: ...

    @overload
    def __call__(self, topic: Literal[PubSubTopic.LATENCY], /, **message: Unpack[LatencyMessage]) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.NOISE_NOTIFICATION], /, **message: Unpack[NoiseNotificationMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.NOISE_SETTINGS], /, **message: Unpack[NoiseSettingsMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.SPATIAL_NOTIFICATION], /, **message: Unpack[SpatialNotificationMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.SPATIAL_SETTINGS], /, **message: Unpack[SpatialSettingsMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.REPORT_EXCEPTION], /, **message: Unpack[ReportExceptionMessage],
    ) -> None: ...

    @overload
    def __call__(self, topic: Literal[PubSubTopic.STATUS], /, **message: Unpack[StatusMessage]) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.TRAY_DEVICE_ACTION], /, **message: Unpack[TrayDeviceActionMessage],
    ) -> None: ...

    @overload
    def __call__(
        self, topic: Literal[PubSubTopic.UPDATE_NOTIFICATION], /, **message: Unpack[UpdateNotificationMessage],
    ) -> None: ...

    @overload
    def __call__(self, topic: Literal[PubSubTopic.WINDOW], /, **message: Unpack[WindowMessage]) -> None: ...

    @overload
    def __call__(self, topic: PubSubTopic, /, **message: object) -> None: ...

    def __call__(self, topic: PubSubTopic, /, **message: object) -> None: ...
