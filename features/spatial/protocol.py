"""Spatial audio capabilities, codecs and state models; no hardware allowlists."""
from dataclasses import dataclass, field

from features.device.catalog.catalog_options import firmware_at_least
from infrastructure.bluetooth.packets.config_transport import parse_config_records
from infrastructure.bluetooth.packets.rcsp import build_command_frame

# Config IDs (DeviceConfigIdConstantKt)
CONFIG_SPATIAL_WRITE = 29        # 0x001D
CONFIG_SPATIAL_READ = 30         # 0x001E
CONFIG_VIRTUAL_SURROUND = 36     # 0x0024 (legacy standalone)
CONFIG_SCENE_RENDERING = 54      # 0x0036
CONFIG_NOTIFY_SOUND = 58         # 0x003A
CONFIG_BLUETOOTH_INFO = 74       # 0x004A
CONFIG_DOLBY_SPATIAL_MODE = 104  # 0x0068

SPATIAL_READ_CONFIGS = frozenset((
    CONFIG_SPATIAL_READ,
    CONFIG_VIRTUAL_SURROUND,
    CONFIG_SCENE_RENDERING,
    CONFIG_NOTIFY_SOUND,
    CONFIG_BLUETOOTH_INFO,
    CONFIG_DOLBY_SPATIAL_MODE,
))

SPATIAL_FUNCTIONS = (2001, 2002, 2003, 2004, 2005, 2007, 2009, 2020)
L71_MODEL = "miwear.headphone.l71g"
L71_OTA4_FIRMWARE = "2.5.6.4"
NOT_SUPPORT_96K_MODELS = frozenset(("n75", "n75g", "o71", "o71g"))

PREFERENCE_HIGH_QUALITY = 0
PREFERENCE_LOW_LATENCY = 1

AUDIO_MODE_XIAOMI = 0
AUDIO_MODE_DOLBY = 1

SCENE_UNKNOWN = 255
SCENE_LABEL_KEYS = {
    1: "spatial.scene_standard",
    2: "spatial.scene_music",
    3: "spatial.scene_video",
    4: "spatial.scene_game",
    5: "spatial.scene_audiobook",
}
AUDIO_MODE_LABEL_KEYS = {
    AUDIO_MODE_XIAOMI: "spatial.mode_xiaomi",
    AUDIO_MODE_DOLBY: "spatial.mode_dolby",
}


class SpatialRejectedError(ConnectionError):
    """Raised when the device rejects a spatial audio command with non-zero status."""


class SpatialTimeoutError(TimeoutError):
    """Raised when the device does not respond to a spatial audio command before deadline."""


class SpatialUnconfirmedError(TimeoutError):
    """Raised when a write ACK succeeded but device state was not confirmed before deadline."""

    def __init__(self, message, *, last_state=None):
        super().__init__(message)
        self.last_state = last_state


class SpatialAptx96kBlockedError(ValueError):
    """Raised when enabling spatial audio is blocked by active aptX Adaptive 96 kHz."""


def spatial_backend_enabled(caps) -> bool:
    """Spatial access follows catalog func_list without model allowlists."""
    return spatial_capabilities(caps).supported


@dataclass(frozen=True)
class SpatialCapabilities:
    spatial: bool = False
    preference: bool = False
    head_tracking: bool = False
    virtual_surround: bool = False
    audio_modes: tuple[int, ...] = ()
    scenes: tuple[int, ...] = ()
    notify_sound: bool = False
    legacy_virtual_surround: bool = False
    check_aptx_96k: bool = False
    personal_calibration_metadata: bool = False

    @property
    def supported(self) -> bool:
        return bool(
            self.spatial
            or self.notify_sound
            or self.legacy_virtual_surround
            or (self.scenes and self.spatial)
            or (len(self.audio_modes) > 1 and self.spatial)
        )

    @property
    def has_audio_mode_selector(self) -> bool:
        return self.spatial and len(self.audio_modes) > 1

    @property
    def has_scenes(self) -> bool:
        return self.spatial and bool(self.scenes)

    @property
    def has_detailed_settings(self) -> bool:
        return bool(
            self.preference
            or self.head_tracking
            or self.virtual_surround
            or self.has_audio_mode_selector
            or self.has_scenes
            or self.notify_sound
        )

    def read_configs(self) -> tuple[int, ...]:
        configs = []
        if self.spatial:
            configs.append(CONFIG_SPATIAL_READ)
        if self.has_audio_mode_selector:
            configs.append(CONFIG_DOLBY_SPATIAL_MODE)
        if self.has_scenes:
            configs.append(CONFIG_SCENE_RENDERING)
        if self.notify_sound:
            configs.append(CONFIG_NOTIFY_SOUND)
        if self.legacy_virtual_surround:
            configs.append(CONFIG_VIRTUAL_SURROUND)
        if self.check_aptx_96k:
            configs.append(CONFIG_BLUETOOTH_INFO)
        return tuple(configs)


def spatial_capabilities(caps) -> SpatialCapabilities:
    """Resolve spatial capabilities from catalog func_list and extra_data."""
    funcs = caps.functions
    options = caps.options
    code = caps.model.rsplit(".", 1)[-1].casefold() if caps.model else ""

    spatial = 2002 in funcs
    preference = spatial and 2003 in funcs
    head_tracking = spatial and 2004 in funcs
    virtual_surround = spatial and 2005 in funcs
    legacy_virtual = 2001 in funcs and not virtual_surround

    # 2020: extra_data.mode (preserve catalog order)
    raw_modes = options.get(2020, {}).get("mode", []) if 2020 in funcs else []
    audio_modes = (
        tuple(dict.fromkeys(v for v in raw_modes if type(v) is int and v in AUDIO_MODE_LABEL_KEYS))
        if isinstance(raw_modes, list) else ()
    )

    # 2009: extra_data.sound_render.scenes (preserve catalog order; ignore 255)
    scenes = ()
    if 2009 in funcs:
        render_cfg = options.get(2009, {}).get("sound_render", {})
        raw_scenes = render_cfg.get("scenes", []) if isinstance(render_cfg, dict) else []
        if isinstance(raw_scenes, list):
            scenes = tuple(dict.fromkeys(
                v for v in raw_scenes if type(v) is int and v in SCENE_LABEL_KEYS
            ))

    # 2007: Spatial notify sound (APK: 2007 + isL71Ota4() >= 2.5.6.4)
    notify_sound = False
    if 2007 in funcs:
        if caps.model == L71_MODEL or code in ("l71", "l71g"):
            notify_sound = firmware_at_least(caps.firmware_version, L71_OTA4_FIRMWARE)
        else:
            notify_sound = True

    # 004A aptX Adaptive 96 kHz check: N75 / O71 / 2002 extra_data flag
    spatial_opts = options.get(2002, {})
    check_aptx_96k = spatial and (
        code in NOT_SUPPORT_96K_MODELS
        or spatial_opts.get("isNotSupportAptxAdaptive96k") is True
    )

    # 2018: metadata only until full host PCM/big-data pipeline exists
    personal_metadata = 2018 in funcs

    return SpatialCapabilities(
        spatial=spatial,
        preference=preference,
        head_tracking=head_tracking,
        virtual_surround=virtual_surround,
        audio_modes=audio_modes,
        scenes=scenes,
        notify_sound=notify_sound,
        legacy_virtual_surround=legacy_virtual,
        check_aptx_96k=check_aptx_96k,
        personal_calibration_metadata=personal_metadata,
    )


@dataclass(frozen=True)
class SpatialState:
    spatial_enabled: bool | None = None
    preference: int | None = None
    head_tracking: bool | None = None
    virtual_surround: bool | None = None
    raw_spatial_byte: int | None = None
    audio_mode: int | None = None
    scene_enabled: bool | None = None
    scene: int | None = None
    notify_sound: bool | None = None
    legacy_virtual_surround: bool | None = None
    aptx_96k: bool | None = None
    host_dolby_support: str = "unknown"
    errors: dict = field(default_factory=dict)

    def field_error(self, key: str):
        return self.errors.get(key)


def build_config_read(counter: int, config_id: int) -> bytes:
    if type(config_id) is not int or not 0 <= config_id <= 0xFFFF:
        raise ValueError("Invalid config ID")
    return build_command_frame(0xF3, counter, config_id.to_bytes(2, "big"))


def encode_spatial_byte(
    spatial_enabled: bool,
    preference: int = PREFERENCE_LOW_LATENCY,
    head_tracking: bool = False,
    virtual_surround: bool = False,
) -> int:
    """Encode 001D/001E bitfield matching DeviceConfigSpatialAudio.paramsToValue()."""
    if type(preference) is not int or not 0 <= preference <= 3:
        raise ValueError("Spatial preference must fit in 2 bits (0..3)")
    return (
        ((1 if virtual_surround else 0) << 4)
        | ((1 if head_tracking else 0) << 3)
        | ((preference & 0x03) << 1)
        | (1 if spatial_enabled else 0)
    )


def decode_spatial_byte(value: int) -> tuple[bool, int, bool, bool]:
    """Decode 001E bitfield matching DeviceConfigSpatialAudio.valueToParams()."""
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError("Invalid spatial byte")
    return (
        bool(value & 0x01),
        (value >> 1) & 0x03,
        bool(value & 0x08),
        bool(value & 0x10),
    )


def build_spatial_write(
    counter: int,
    spatial_enabled: bool,
    preference: int = PREFERENCE_LOW_LATENCY,
    head_tracking: bool = False,
    virtual_surround: bool = False,
) -> bytes:
    raw = encode_spatial_byte(spatial_enabled, preference, head_tracking, virtual_surround)
    return build_command_frame(0xF2, counter, bytes((3, 0, CONFIG_SPATIAL_WRITE, raw)))


def parse_spatial_record(value: bytes) -> tuple[bool, int, bool, bool, int]:
    if not value:
        raise ValueError("Empty spatial audio record")
    raw = value[0]
    spatial, pref, head, surround = decode_spatial_byte(raw)
    return spatial, pref, head, surround, raw


def parse_spatial_state(data: bytes) -> tuple[bool, int, bool, bool, int]:
    value = parse_config_records(data).get(CONFIG_SPATIAL_READ)
    if value is None:
        raise ValueError("Missing spatial audio config record (001E)")
    return parse_spatial_record(value)


def build_audio_mode_write(counter: int, mode: int, supported_modes: tuple[int, ...]) -> bytes:
    if type(mode) is not int or mode not in supported_modes:
        raise ValueError("Unsupported spatial audio mode")
    return build_command_frame(0xF2, counter, bytes((3, 0, CONFIG_DOLBY_SPATIAL_MODE, mode)))


def parse_audio_mode_record(value: bytes) -> int:
    if len(value) != 1:
        raise ValueError("Invalid spatial audio mode record")
    return value[0]


def parse_audio_mode(data: bytes) -> int:
    value = parse_config_records(data).get(CONFIG_DOLBY_SPATIAL_MODE)
    if value is None:
        raise ValueError("Missing spatial audio mode record (0068)")
    return parse_audio_mode_record(value)


def build_scene_write(counter: int, enabled: bool, scene: int | None, supported_scenes: tuple[int, ...]) -> bytes:
    if type(enabled) is not bool:
        raise ValueError("Scene enabled flag must be boolean")
    if enabled:
        if type(scene) is not int or scene not in supported_scenes:
            raise ValueError("Unsupported spatial scene")
        return build_command_frame(0xF2, counter, bytes((4, 0, CONFIG_SCENE_RENDERING, 1, scene)))
    return build_command_frame(0xF2, counter, bytes((3, 0, CONFIG_SCENE_RENDERING, 0)))


def parse_scene_record(value: bytes) -> tuple[bool, int]:
    if not value:
        raise ValueError("Empty scene rendering record")
    enabled = value[0] == 1
    scene = (value[1] & 0xFF) if len(value) > 1 else SCENE_UNKNOWN
    return enabled, scene


def parse_scene_state(data: bytes) -> tuple[bool, int]:
    value = parse_config_records(data).get(CONFIG_SCENE_RENDERING)
    if value is None:
        raise ValueError("Missing scene rendering record (0036)")
    return parse_scene_record(value)


def build_bool_config_write(counter: int, config_id: int, enabled: bool) -> bytes:
    if type(enabled) is not bool:
        raise ValueError("Switch state must be boolean")
    return build_command_frame(0xF2, counter, bytes((3, 0, config_id, int(enabled))))


def parse_bool_record(value: bytes) -> bool:
    if value not in (b"\x00", b"\x01"):
        raise ValueError("Invalid boolean config record")
    return value == b"\x01"


def parse_bool_config(data: bytes, config_id: int) -> bool:
    value = parse_config_records(data).get(config_id)
    if value is None:
        raise ValueError(f"Missing boolean config record ({config_id:04X})")
    return parse_bool_record(value)


def parse_bluetooth_info_96k_record(value: bytes) -> bool | None:
    """Match DeviceConfigBluetoothInfo.valueToParams(): codec byte 2 == 7, rate at byte 9."""
    if len(value) < 3:
        return None
    if value[2] != 7:
        return False
    if len(value) < 10:
        return None
    rate = value[9]
    return bool(rate & 0x80) and bool(rate & 0x20)


def parse_bluetooth_info_96k(data: bytes) -> bool | None:
    value = parse_config_records(data).get(CONFIG_BLUETOOTH_INFO)
    if value is None:
        raise ValueError("Missing bluetooth info record (004A)")
    return parse_bluetooth_info_96k_record(value)
