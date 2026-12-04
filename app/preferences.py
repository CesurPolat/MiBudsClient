"""Persisted user preferences for the application."""

import json
import os
import sys
from typing import Any, Dict


LOW_LATENCY_MODES = {"off", "auto", "on"}
DEFAULT_LOW_LATENCY_MODE = "off"
DEFAULT_LOW_LATENCY_HOLD_UNTIL_APP_CLOSE = True
IDLE_DISCONNECT_MINUTES_OPTIONS = (10, 15, 30, 60)
DEFAULT_IDLE_DISCONNECT_ENABLED = False
DEFAULT_IDLE_DISCONNECT_MINUTES = 30


def get_selected_bluetooth_address():
    value = _load_settings().get("bluetooth_address")
    return value if isinstance(value, str) else None


def set_selected_bluetooth_address(address):
    settings = _load_settings()
    settings["bluetooth_address"] = address
    _save_settings(settings)


def get_language_preference() -> str:
    """Old installations follow the system until a language is selected."""
    from .i18n import LANGUAGE_CHOICES
    value = _load_settings().get("language", "system")
    return value if isinstance(value, str) and value in LANGUAGE_CHOICES else "system"


def set_language_preference(language: str) -> None:
    from .i18n import LANGUAGE_CHOICES
    if language not in LANGUAGE_CHOICES:
        return
    settings = _load_settings()
    settings["language"] = language
    _save_settings(settings)


DEFAULT_LOW_LATENCY_EXCEPTIONS_WINDOWS = [
    "explorer.exe",
    "vlc.exe",
    "mpc-hc64.exe",
    "mpv.exe",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "zen.exe",
    "brave.exe",
    "opera.exe",
    "opera_gx.exe",
    "vivaldi.exe",
    "chromium.exe",
]

DEFAULT_LOW_LATENCY_EXCEPTIONS_LINUX = [
    "google-chrome",
    "microsoft-edge",
    "firefox",
    "zen",
    "zen-bin",
    "brave-browser",
    "opera",
    "vivaldi-stable",
    "chromium-browser",
]

DEFAULT_LOW_LATENCY_INCLUDES_WINDOWS: list[str] = []
DEFAULT_LOW_LATENCY_INCLUDES_LINUX: list[str] = []

def _normalize_exceptions(values: list[str]) -> list[str]:
    cleaned = [item.strip().lower() for item in values if isinstance(item, str) and item.strip()]
    return list(dict.fromkeys(cleaned))


def _platform_key(platform: str | None = None) -> str:
    candidate = (platform or "").strip().lower()
    if candidate in {"windows", "linux"}:
        return candidate

    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _default_exceptions(platform: str) -> list[str]:
    if platform == "windows":
        return list(DEFAULT_LOW_LATENCY_EXCEPTIONS_WINDOWS)
    return list(DEFAULT_LOW_LATENCY_EXCEPTIONS_LINUX)


def _default_includes(platform: str) -> list[str]:
    if platform == "windows":
        return list(DEFAULT_LOW_LATENCY_INCLUDES_WINDOWS)
    return list(DEFAULT_LOW_LATENCY_INCLUDES_LINUX)


def _migrate_legacy_exceptions(settings: Dict[str, Any]) -> bool:
    changed = False

    has_windows = isinstance(settings.get("low_latency_exceptions_windows"), list)
    has_linux = isinstance(settings.get("low_latency_exceptions_linux"), list)
    legacy_values = settings.get("low_latency_exceptions")

    if has_windows and has_linux:
        return False

    migrated_windows: list[str] = []
    migrated_linux: list[str] = []
    if isinstance(legacy_values, list):
        for item in legacy_values:
            if not isinstance(item, str):
                continue
            normalized = item.strip().lower()
            if not normalized:
                continue
            if normalized.endswith(".exe"):
                migrated_windows.append(normalized)
            else:
                migrated_linux.append(normalized)

    if not has_windows:
        settings["low_latency_exceptions_windows"] = (
            _normalize_exceptions(migrated_windows)
            if migrated_windows
            else list(DEFAULT_LOW_LATENCY_EXCEPTIONS_WINDOWS)
        )
        changed = True

    if not has_linux:
        settings["low_latency_exceptions_linux"] = (
            _normalize_exceptions(migrated_linux)
            if migrated_linux
            else list(DEFAULT_LOW_LATENCY_EXCEPTIONS_LINUX)
        )
        changed = True

    return changed


def _settings_file_path() -> str:
    """Return the path to the local settings JSON file."""
    app_data = os.getenv("APPDATA") or os.path.expanduser("~")
    settings_dir = os.path.join(app_data, "MiBudsClient")
    os.makedirs(settings_dir, exist_ok=True)
    return os.path.join(settings_dir, "settings.json")


def _load_settings() -> Dict[str, Any]:
    """Load settings from disk, returning empty defaults on failure."""
    path = _settings_file_path()
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                if _migrate_legacy_exceptions(data):
                    _save_settings(data)
                return data
    except Exception as e:
        print(f"Failed to load settings: {e}")

    return {}


def _save_settings(settings: Dict[str, Any]) -> None:
    """Save settings to disk."""
    path = _settings_file_path()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except Exception as e:
        print(f"Failed to save settings: {e}")


def should_show_update_notification(latest_version: str) -> bool:
    """Return True if update notification should be shown for this version."""
    settings = _load_settings()
    skipped_version = settings.get("skipped_update_version")
    return skipped_version != latest_version


def suppress_update_notification(latest_version: str) -> None:
    """Store selected version so update notification will not show again for it."""
    settings = _load_settings()
    settings["skipped_update_version"] = latest_version
    _save_settings(settings)


def get_low_latency_exceptions(platform: str | None = None) -> list[str]:
    """Return process names excluded from auto low latency for a platform."""
    target_platform = _platform_key(platform)
    settings = _load_settings()
    key = f"low_latency_exceptions_{target_platform}"
    values = settings.get(key)
    if not isinstance(values, list):
        return _default_exceptions(target_platform)

    cleaned = _normalize_exceptions(values)
    if not cleaned:
        return _default_exceptions(target_platform)
    return cleaned


def get_all_low_latency_exceptions() -> dict[str, list[str]]:
    """Return platform-separated exception lists for Windows and Linux."""
    return {
        "windows": get_low_latency_exceptions("windows"),
        "linux": get_low_latency_exceptions("linux"),
    }


def get_low_latency_includes(platform: str | None = None) -> list[str]:
    """Return process names included for auto low latency for a platform."""
    target_platform = _platform_key(platform)
    settings = _load_settings()
    key = f"low_latency_includes_{target_platform}"
    values = settings.get(key)
    if not isinstance(values, list):
        return _default_includes(target_platform)

    cleaned = _normalize_exceptions(values)
    if not cleaned:
        return _default_includes(target_platform)
    return cleaned


def get_all_low_latency_includes() -> dict[str, list[str]]:
    """Return platform-separated include lists for Windows and Linux."""
    return {
        "windows": get_low_latency_includes("windows"),
        "linux": get_low_latency_includes("linux"),
    }


def set_low_latency_exceptions(exceptions: list[str], platform: str | None = None) -> None:
    """Persist process names excluded from auto low latency for a platform."""
    target_platform = _platform_key(platform)
    key = f"low_latency_exceptions_{target_platform}"
    cleaned = _normalize_exceptions(exceptions)
    settings = _load_settings()
    settings[key] = cleaned
    _save_settings(settings)


def set_low_latency_includes(includes: list[str], platform: str | None = None) -> None:
    """Persist process names included for auto low latency for a platform."""
    target_platform = _platform_key(platform)
    key = f"low_latency_includes_{target_platform}"
    cleaned = _normalize_exceptions(includes)
    settings = _load_settings()
    settings[key] = cleaned
    _save_settings(settings)


def get_low_latency_mode() -> str:
    """Return persisted low latency selection mode: off, auto, or on."""
    settings = _load_settings()
    mode = settings.get("low_latency_mode")
    if isinstance(mode, str):
        normalized = mode.strip().lower()
        if normalized == "include":
            return "auto"
        if normalized in LOW_LATENCY_MODES:
            return normalized
    return DEFAULT_LOW_LATENCY_MODE


def set_low_latency_mode(mode: str) -> None:
    """Persist selected low latency mode if valid."""
    normalized = (mode or "").strip().lower()
    if normalized not in LOW_LATENCY_MODES:
        return

    settings = _load_settings()
    settings["low_latency_mode"] = normalized
    _save_settings(settings)


def get_low_latency_hold_until_app_close() -> bool:
    """Return whether low latency should stay enabled until the app closes."""
    settings = _load_settings()
    value = settings.get("low_latency_hold_until_app_close")
    if isinstance(value, bool):
        return value
    return DEFAULT_LOW_LATENCY_HOLD_UNTIL_APP_CLOSE


def set_low_latency_hold_until_app_close(enabled: bool) -> None:
    """Persist the hold-until-app-close preference."""
    settings = _load_settings()
    settings["low_latency_hold_until_app_close"] = bool(enabled)
    _save_settings(settings)


def get_idle_disconnect_enabled() -> bool:
    """Return whether earbuds should disconnect automatically after audio inactivity."""
    settings = _load_settings()
    value = settings.get("idle_disconnect_enabled")
    if isinstance(value, bool):
        return value
    return DEFAULT_IDLE_DISCONNECT_ENABLED


def set_idle_disconnect_enabled(enabled: bool) -> None:
    """Persist the auto-disconnect-on-idle preference."""
    settings = _load_settings()
    settings["idle_disconnect_enabled"] = bool(enabled)
    _save_settings(settings)


def get_idle_disconnect_minutes() -> int:
    """Return the persisted idle timeout in minutes."""
    settings = _load_settings()
    value = settings.get("idle_disconnect_minutes")
    if isinstance(value, int) and value in IDLE_DISCONNECT_MINUTES_OPTIONS:
        return value
    return DEFAULT_IDLE_DISCONNECT_MINUTES


def set_idle_disconnect_minutes(minutes: int) -> None:
    """Persist the idle timeout in minutes if valid."""
    if minutes not in IDLE_DISCONNECT_MINUTES_OPTIONS:
        return
    settings = _load_settings()
    settings["idle_disconnect_minutes"] = int(minutes)
    _save_settings(settings)


def get_eq_custom_profiles() -> list[dict]:
    """Return persisted user-created custom EQ profiles."""
    value = _load_settings().get("eq_custom_profiles")
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def set_eq_custom_profiles(profiles: list[dict]) -> None:
    """Persist user-created custom EQ profiles."""
    settings = _load_settings()
    settings["eq_custom_profiles"] = [item for item in profiles if isinstance(item, dict)]
    _save_settings(settings)


def get_eq_custom_profiles_seeded() -> bool:
    """Return True if starter custom EQ profiles have already been seeded once."""
    return bool(_load_settings().get("eq_custom_profiles_seeded", False))


def set_eq_custom_profiles_seeded(seeded: bool = True) -> None:
    """Mark starter custom EQ profiles as seeded so deletions are respected."""
    settings = _load_settings()
    settings["eq_custom_profiles_seeded"] = bool(seeded)
    _save_settings(settings)


def get_eq_pinned_profiles(scope_key: str) -> list[str] | None:
    """Return shared Home & Tray pinned profile IDs for a scope, or None if unset."""
    pinned_map = _load_settings().get("eq_pinned_profiles")
    if not isinstance(pinned_map, dict):
        return None
    values = pinned_map.get(scope_key)
    if not isinstance(values, list):
        return None
    return list(dict.fromkeys(item for item in values if isinstance(item, str) and item.strip()))


def set_eq_pinned_profiles(scope_key: str, profile_ids: list[str]) -> None:
    """Persist shared Home & Tray pinned profile IDs for a scope."""
    settings = _load_settings()
    pinned_map = settings.get("eq_pinned_profiles")
    if not isinstance(pinned_map, dict):
        pinned_map = {}
    pinned_map[scope_key] = list(dict.fromkeys(
        item for item in profile_ids if isinstance(item, str) and item.strip()
    ))
    settings["eq_pinned_profiles"] = pinned_map
    _save_settings(settings)


def get_eq_software_active_profile() -> str:
    """Return the active profile ID for Software EQ."""
    value = _load_settings().get("eq_software_active_profile")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "sw:flat"


def set_eq_software_active_profile(profile_id: str) -> None:
    """Persist the active profile ID for Software EQ."""
    if not isinstance(profile_id, str) or not profile_id.strip():
        return
    settings = _load_settings()
    settings["eq_software_active_profile"] = profile_id.strip()
    _save_settings(settings)


def get_eq_software_bands() -> list[list[float]] | None:
    """Return persisted Software EQ band curve."""
    value = _load_settings().get("eq_software_bands")
    if isinstance(value, list) and value:
        cleaned: list[list[float]] = []
        for item in value:
            if isinstance(item, list) and len(item) == 2:
                try:
                    cleaned.append([int(item[0]), float(item[1])])
                except (TypeError, ValueError):
                    return None
        if cleaned:
            return cleaned
    return None


def set_eq_software_bands(bands: list[list[float]]) -> None:
    """Persist Software EQ band curve."""
    settings = _load_settings()
    settings["eq_software_bands"] = [[int(freq), float(gain)] for freq, gain in bands]
    _save_settings(settings)


def get_eq_active_hardware_custom_id() -> str | None:
    """Return the custom profile ID last applied to hardware slot 10."""
    value = _load_settings().get("eq_active_hardware_custom_id")
    return value if isinstance(value, str) and value.startswith("custom:") else None


def set_eq_active_hardware_custom_id(profile_id: str | None) -> None:
    """Persist the custom profile ID last applied to hardware slot 10."""
    settings = _load_settings()
    if isinstance(profile_id, str) and profile_id.startswith("custom:"):
        settings["eq_active_hardware_custom_id"] = profile_id
    else:
        settings.pop("eq_active_hardware_custom_id", None)
    _save_settings(settings)


def get_eq_active_software_custom_id() -> str | None:
    """Return the custom profile ID last applied via Software EQ in hybrid mode."""
    value = _load_settings().get("eq_active_software_custom_id")
    return value if isinstance(value, str) and value.startswith("custom:") else None


def set_eq_active_software_custom_id(profile_id: str | None) -> None:
    """Persist the custom profile ID last applied via Software EQ in hybrid mode."""
    settings = _load_settings()
    if isinstance(profile_id, str) and profile_id.startswith("custom:"):
        settings["eq_active_software_custom_id"] = profile_id
    else:
        settings.pop("eq_active_software_custom_id", None)
    _save_settings(settings)


def get_eq_apo_config_dir() -> str | None:
    """Return optional user override for Equalizer APO config directory."""
    value = _load_settings().get("eq_apo_config_dir")
    return value if isinstance(value, str) and value.strip() else None


def set_eq_apo_config_dir(path: str | None) -> None:
    """Persist optional Equalizer APO config directory override."""
    settings = _load_settings()
    if isinstance(path, str) and path.strip():
        settings["eq_apo_config_dir"] = path.strip()
    else:
        settings.pop("eq_apo_config_dir", None)
    _save_settings(settings)
