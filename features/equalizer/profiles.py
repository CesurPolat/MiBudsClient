"""Unified EQ profile models, software presets, and band interpolation."""

from dataclasses import dataclass
import math
import uuid

from .protocol import EqBand


EQ_SOURCES = ("hardware", "software")
DEFAULT_EQ_SOURCE = "hardware"

SOFTWARE_BAND_FREQUENCIES = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
SOFTWARE_GAIN_BOUND = 20

DEFAULT_CUSTOM_ICON = "equalizer"
CUSTOM_PROFILE_ICON_KEYS = (
    "equalizer",
    "graphic_eq",
    "music_note",
    "headphones",
    "speaker",
    "mic",
    "sports_esports",
    "movie",
    "electric_bolt",
    "piano",
    "waves",
    "star",
)


@dataclass(frozen=True)
class SoftwarePreset:
    id: str
    i18n_key: str
    icon_key: str
    gains: tuple[float, ...]

    @property
    def bands(self) -> tuple[tuple[int, float], ...]:
        return tuple(zip(SOFTWARE_BAND_FREQUENCIES, self.gains))


SOFTWARE_PRESETS: tuple[SoftwarePreset, ...] = (
    SoftwarePreset("sw:flat", "eq.default", "tune", (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)),
    SoftwarePreset("sw:bass", "eq.bass", "speaker", (6.0, 5.0, 4.0, 2.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0)),
    SoftwarePreset("sw:vocal", "eq.vocal", "mic", (-2.0, -1.0, 0.0, 2.0, 4.0, 4.0, 3.0, 1.5, 0.0, -1.0)),
    SoftwarePreset("sw:treble", "eq.treble", "graphic_eq", (0.0, 0.0, 0.0, 0.0, 0.5, 1.5, 3.0, 4.5, 5.5, 6.0)),
    SoftwarePreset("sw:balanced", "eq.balanced", "balance", (2.5, 2.0, 1.0, 0.0, -0.5, 0.0, 1.0, 2.0, 2.5, 2.0)),
)

SOFTWARE_PRESET_MAP: dict[str, SoftwarePreset] = {preset.id: preset for preset in SOFTWARE_PRESETS}


@dataclass(frozen=True)
class CustomEqProfile:
    id: str
    name: str
    bands: tuple[tuple[int, float], ...]
    icon: str = DEFAULT_CUSTOM_ICON

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "bands": [[int(freq), float(gain)] for freq, gain in self.bands],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CustomEqProfile | None":
        if not isinstance(data, dict):
            return None
        pid = data.get("id")
        name = data.get("name")
        raw_bands = data.get("bands")
        if not isinstance(pid, str) or not pid.startswith("custom:") or not isinstance(name, str):
            return None
        cleaned_name = name.strip()
        if not cleaned_name or not isinstance(raw_bands, list) or not raw_bands:
            return None
        bands: list[tuple[int, float]] = []
        for item in raw_bands:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                return None
            try:
                freq = int(item[0])
                gain = float(item[1])
            except (TypeError, ValueError):
                return None
            if freq < 1 or freq > 65535 or abs(gain) > 24:
                return None
            bands.append((freq, round(gain, 1)))
        raw_icon = data.get("icon")
        icon = raw_icon if isinstance(raw_icon, str) and raw_icon in CUSTOM_PROFILE_ICON_KEYS else DEFAULT_CUSTOM_ICON
        return cls(pid, cleaned_name, tuple(bands), icon)


DEFAULT_CUSTOM_PROFILES: tuple[CustomEqProfile, ...] = (
    CustomEqProfile(
        id="custom:preset_gaming",
        name="Gaming",
        bands=tuple(zip(SOFTWARE_BAND_FREQUENCIES, (-2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.5, 5.0, 3.5, 1.5))),
        icon="sports_esports",
    ),
    CustomEqProfile(
        id="custom:preset_cinema",
        name="Cinema",
        bands=tuple(zip(SOFTWARE_BAND_FREQUENCIES, (5.0, 4.0, 2.5, 1.0, 0.0, 2.0, 3.0, 2.0, 2.5, 2.0))),
        icon="movie",
    ),
    CustomEqProfile(
        id="custom:preset_deep_bass",
        name="Deep Bass",
        bands=tuple(zip(SOFTWARE_BAND_FREQUENCIES, (7.0, 6.0, 4.5, 2.0, 0.0, 0.0, 0.5, 1.0, 1.5, 1.5))),
        icon="speaker",
    ),
    CustomEqProfile(
        id="custom:preset_podcast",
        name="Podcast",
        bands=tuple(zip(SOFTWARE_BAND_FREQUENCIES, (-4.0, -3.0, -1.0, 1.5, 3.5, 4.5, 4.0, 2.0, 0.0, -1.0))),
        icon="mic",
    ),
    CustomEqProfile(
        id="custom:preset_rock",
        name="Rock",
        bands=tuple(zip(SOFTWARE_BAND_FREQUENCIES, (4.0, 3.0, 1.5, -1.0, -0.5, 1.0, 3.0, 4.0, 4.0, 3.0))),
        icon="electric_bolt",
    ),
)


def hw_profile_id(code: int) -> str:
    return f"hw:{int(code)}"


def parse_hw_profile_id(profile_id: str | None) -> int | None:
    if not isinstance(profile_id, str) or not profile_id.startswith("hw:"):
        return None
    try:
        return int(profile_id[3:])
    except ValueError:
        return None


def is_custom_profile_id(profile_id: str | None) -> bool:
    return isinstance(profile_id, str) and profile_id.startswith("custom:")


def is_software_preset_id(profile_id: str | None) -> bool:
    return isinstance(profile_id, str) and profile_id in SOFTWARE_PRESET_MAP


def new_custom_profile(name: str, bands, icon: str = DEFAULT_CUSTOM_ICON) -> CustomEqProfile:
    cleaned: list[tuple[int, float]] = []
    for band in bands:
        if isinstance(band, EqBand):
            cleaned.append((int(band.frequency), float(band.gain)))
        else:
            cleaned.append((int(band[0]), round(float(band[1]), 1)))
    chosen_icon = icon if icon in CUSTOM_PROFILE_ICON_KEYS else DEFAULT_CUSTOM_ICON
    return CustomEqProfile(
        id=f"custom:{uuid.uuid4().hex[:8]}",
        name=name.strip(),
        bands=tuple(cleaned),
        icon=chosen_icon,
    )


def format_frequency(frequency: int) -> str:
    if frequency >= 1000:
        khz = frequency / 1000.0
        return f"{khz:g} kHz"
    return f"{int(frequency)} Hz"


def default_software_bands() -> tuple[tuple[int, float], ...]:
    return SOFTWARE_PRESETS[0].bands


def map_bands_to_target(
    source_bands,
    target_frequencies: tuple[int, ...],
    bound: int | float,
    *,
    integer: bool = False,
) -> tuple[EqBand, ...] | tuple[tuple[int, float], ...]:
    """Interpolate a band curve onto target frequencies on a log-frequency scale."""
    normalized: list[tuple[int, float]] = []
    for item in source_bands:
        if isinstance(item, EqBand):
            normalized.append((int(item.frequency), float(item.gain)))
        else:
            normalized.append((int(item[0]), float(item[1])))
    if not normalized:
        normalized = [(freq, 0.0) for freq in target_frequencies]
    normalized.sort(key=lambda pair: pair[0])
    by_freq = {freq: gain for freq, gain in normalized}
    log_points = [(math.log10(max(1, freq)), gain) for freq, gain in normalized]

    result = []
    for target in target_frequencies:
        if target in by_freq:
            gain = by_freq[target]
        else:
            x = math.log10(max(1, target))
            if x <= log_points[0][0]:
                gain = log_points[0][1]
            elif x >= log_points[-1][0]:
                gain = log_points[-1][1]
            else:
                gain = 0.0
                for idx in range(len(log_points) - 1):
                    x0, y0 = log_points[idx]
                    x1, y1 = log_points[idx + 1]
                    if x0 <= x <= x1:
                        ratio = (x - x0) / (x1 - x0) if x1 != x0 else 0.0
                        gain = y0 + ratio * (y1 - y0)
                        break
        clamped = max(-float(bound), min(float(bound), gain))
        if integer:
            result.append(EqBand(int(target), int(round(clamped))))
        else:
            result.append((int(target), round(clamped, 1)))
    return tuple(result)
