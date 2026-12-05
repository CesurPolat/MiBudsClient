"""ANC codec and function-list capabilities; not hardware certification."""
from dataclasses import dataclass

from infrastructure.bluetooth.packets.config_transport import parse_config_records
from infrastructure.bluetooth.packets.rcsp import build_command_frame
from features.device.catalog.catalog_options import firmware_at_least


ANC_FUNCTIONS = (1002, 1003, 1006, 1007)
TRANSPARENCY_FUNCTIONS = (1004, 1005)
OLD_ADAPTIVE_MODELS = frozenset(("l76", "l77", "k73", "k73a", "l77s"))
# L71's APK UI explicitly suppresses the generic level names. This is an
# interpretation exception, not a permission gate for this or other models.
SPECIAL_ANC_MODEL = "miwear.headphone.l71g"
ANC_LEVEL_LABELS = {
    0: "noise.anc_balanced", 1: "noise.anc_light", 2: "noise.anc_deep",
    3: "noise.anc_adaptive", 4: "noise.anc_wind", 5: "noise.anc_deep_plus",
}
TRANSPARENCY_LEVEL_LABELS = {
    0: "noise.trans_standard", 1: "noise.trans_voice",
    2: "noise.trans_ambient", 3: "noise.trans_voice_plus",
}


def noise_backend_enabled(caps):
    """ANC/transparency access follows func_list, without a model allowlist."""
    return bool(noise_capabilities(caps).modes)


class NoiseRejectedError(ConnectionError):
    """Raised when the device rejects a noise control command with non-zero status."""


class NoiseTimeoutError(TimeoutError):
    """Raised when the device does not respond to a noise control command before deadline."""


class NoiseUnconfirmedError(TimeoutError):
    """Raised when a write ACK succeeded but device state was not confirmed before deadline."""

    def __init__(self, message, *, last_state=None):
        super().__init__(message)
        self.last_state = last_state


@dataclass(frozen=True)
class NoiseCapabilities:
    modes: tuple = ()
    anc_levels: tuple = ()
    transparency_levels: tuple = ()
    adaptive: str | None = None
    wear_type: int | None = None
    anc_schema: str = "unknown"
    transparency_schema: str = "unknown"
    adaptive_transport: str | None = None
    adaptive_available: bool | str | None = None

    def __post_init__(self):
        transport = self.adaptive_transport
        if transport is None:
            transport = self.adaptive if self.adaptive in ("level", "switch") else "none"
        adaptive = transport if transport in ("level", "switch") else None
        available = self.adaptive_available
        if available is None:
            available = (True if transport in ("level", "switch")
                         else "unresolved" if transport == "unresolved" else False)
        object.__setattr__(self, "adaptive", adaptive)
        object.__setattr__(self, "adaptive_transport", transport)
        object.__setattr__(self, "adaptive_available", available)

    @property
    def anc_supported(self) -> bool:
        return 1 in self.modes

    def levels(self, mode):
        return self.anc_levels if mode == 1 else self.transparency_levels if mode == 2 else ()

    def special_levels(self, mode):
        if mode == 1 and self.anc_schema == "discrete_legacy":
            return tuple(value for value in self.anc_levels if value in (3, 4))
        return ()

    def slider_levels(self, mode):
        special = self.special_levels(mode)
        return tuple(value for value in self.levels(mode) if value not in special)

    def has_slider(self) -> bool:
        return len(self.slider_levels(1)) > 1 or len(self.slider_levels(2)) > 1

    def level_label_key(self, mode, value):
        if value not in self.levels(mode):
            return None
        if mode == 1 and self.anc_schema == "discrete_legacy":
            return ANC_LEVEL_LABELS.get(value)
        if mode == 2 and self.transparency_schema == "discrete_legacy":
            return TRANSPARENCY_LEVEL_LABELS.get(value)
        return None


def noise_capabilities(caps):
    """Use the centrally resolved catalog options, preserving gear order."""
    anc = next((fid for fid in ANC_FUNCTIONS if fid in caps.functions), None)
    trans = next((fid for fid in TRANSPARENCY_FUNCTIONS if fid in caps.functions), None)

    def gears(fid):
        values = caps.options.get(fid, {}).get("tws_gear", [])
        if not isinstance(values, list):
            return ()
        return tuple(dict.fromkeys(v for v in values if type(v) is int and 0 <= v <= 255))

    options = caps.options.get(anc, {})
    code = caps.model.rsplit(".", 1)[-1].casefold()
    anc_levels, trans_levels = gears(anc), gears(trans)
    unresolved = getattr(caps, "unresolved_options", ())
    if anc and 3 in anc_levels and any(code == old or code == old + "g" for old in OLD_ADAPTIVE_MODELS):
        adaptive_transport = "level"
    elif anc and options.get("auto_fit") == 1:
        adaptive_transport = "switch"
    elif anc and (anc, "ota_tws_gear") in unresolved:
        adaptive_transport = "unresolved"
    else:
        adaptive_transport = "none"
    adaptive = adaptive_transport if adaptive_transport in ("level", "switch") else None
    adaptive_available = (True if adaptive is not None
                          else "unresolved" if adaptive_transport == "unresolved" else False)
    wear = options.get("anc_wear_type")
    # APK NoiseReductionVM exceptions are interpretation rules, not gates.
    if code in ("n76", "n76g", "k73", "k73g", "k73a", "k73ag", "k75", "k75g"):
        wear = 1
    elif code in ("n77", "n77g", "m75a", "m75ag") or (
        caps.model == SPECIAL_ANC_MODEL and firmware_at_least(caps.firmware_version, "2.5.6.4")
    ):
        wear = 2
    anc_schema = "unknown"
    if caps.model == SPECIAL_ANC_MODEL:
        anc_schema = "l71_special"
    elif anc_levels == tuple(range(20)):
        anc_schema = "multilevel_20"
    elif anc_levels and all(v in ANC_LEVEL_LABELS for v in anc_levels):
        anc_schema = "discrete_legacy"
    trans_schema = ("discrete_legacy" if trans_levels
                    and all(v in TRANSPARENCY_LEVEL_LABELS for v in trans_levels) else "unknown")
    return NoiseCapabilities((0,) + ((1,) if anc else ()) + ((2,) if trans else ())
                             if anc or trans else (), anc_levels, trans_levels, adaptive,
                             wear if type(wear) is int and wear in (1, 2, 3) else None,
                             anc_schema, trans_schema, adaptive_transport, adaptive_available)


@dataclass(frozen=True)
class NoiseState:
    mode: int
    level: int | None = None
    extra: bytes = b""
    adaptive: bool | None = None
    wear: int | None = None
    adaptive_error: object = None
    wear_error: object = None

    @property
    def adaptive_enabled(self) -> bool | None:
        return self.adaptive

    def effective_adaptive(self, capabilities: NoiseCapabilities) -> bool | None:
        if capabilities.adaptive_transport == "level":
            return self.mode == 1 and self.level == 3
        if capabilities.adaptive_transport == "switch":
            return self.adaptive
        return None


def wear_requirement(capabilities, wear, mode):
    if mode == 0 or wear is None or capabilities.wear_type in (None, 1):
        return None
    left, right = bool(wear & 8), bool(wear & 4)
    if not (left or right):
        return "noise.wear_one"
    if mode == 1 and capabilities.wear_type == 3 and not (left and right):
        return "noise.wear_both"
    return None


def build_noise_mode(counter, mode):
    if type(mode) is not int or mode not in (0, 1, 2):
        raise ValueError("Unknown noise mode")
    return build_command_frame(0x08, counter, bytes((2, 4, mode)))


def build_noise_level(counter, mode, level, supported_levels):
    if (type(mode) is not int or mode not in (1, 2) or type(level) is not int
            or not 0 <= level <= 255 or level not in supported_levels):
        raise ValueError("Unsupported noise level")
    return build_command_frame(0xF2, counter, bytes((4, 0, 11, mode, level)))


def build_noise_read(counter):
    return build_command_frame(0xF3, counter, bytes.fromhex("00 0b"))


def build_config_read(counter, config_id):
    if type(config_id) is not int or not 0 <= config_id <= 0xFFFF:
        raise ValueError("Invalid config ID")
    return build_command_frame(0xF3, counter, config_id.to_bytes(2, "big"))


def build_adaptive_write(counter, enabled):
    if type(enabled) is not bool:
        raise ValueError("Adaptive noise state must be boolean")
    return build_command_frame(0xF2, counter, bytes((3, 0, 37, int(enabled))))


def parse_adaptive_state(data):
    value = _records(data).get(37)
    if value not in (b"\x00", b"\x01"):
        raise ValueError("Invalid adaptive noise state")
    return value == b"\x01"


def parse_noise_state(data):
    value = _records(data).get(11)
    if value is None or len(value) < 2:
        raise ValueError("Missing or truncated noise state")
    return NoiseState(value[0], value[1], value[2:])


def _records(data):
    return parse_config_records(data)


def parse_noise_notification(packet):
    """F4 uses request SEQ or response STATUS/SEQ, never ACK state."""
    if packet.opcode != 0xF4:
        return None
    offset = 1 if packet.flags & 0x80 else 2
    if len(packet.payload) < offset or (offset == 2 and packet.payload[0]):
        return None
    records = _records(packet.payload[offset:])
    return parse_noise_state(packet.payload[offset:]) if 11 in records else None
