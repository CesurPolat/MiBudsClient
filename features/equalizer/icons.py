"""Shared Flet icon maps for hardware, software, and custom EQ profiles."""

import flet as ft


HW_PROFILE_ICONS = {
    0: ft.Icons.TUNE,
    1: ft.Icons.MIC,
    2: ft.Icons.ELECTRIC_BOLT,
    3: ft.Icons.PIANO,
    4: ft.Icons.MUSIC_NOTE,
    5: ft.Icons.SPEAKER,
    6: ft.Icons.GRAPHIC_EQ,
    7: ft.Icons.VOLUME_UP,
    10: ft.Icons.SLIDERS if hasattr(ft.Icons, "SLIDERS") else ft.Icons.TUNE,
    11: ft.Icons.PIANO,
    12: ft.Icons.HEADPHONES,
    13: ft.Icons.VOLUME_DOWN,
    14: ft.Icons.WAVES,
    15: ft.Icons.WORKSPACE_PREMIUM,
    16: ft.Icons.SETTINGS_INPUT_COMPONENT,
    17: ft.Icons.PARK,
    18: ft.Icons.WATER,
    21: ft.Icons.BALANCE,
}

EQ_ICON_KEY_MAP = {
    "tune": ft.Icons.TUNE,
    "speaker": ft.Icons.SPEAKER,
    "mic": ft.Icons.MIC,
    "graphic_eq": ft.Icons.GRAPHIC_EQ,
    "balance": ft.Icons.BALANCE,
    "equalizer": ft.Icons.EQUALIZER,
    "custom": ft.Icons.EQUALIZER,
    "music_note": ft.Icons.MUSIC_NOTE,
    "headphones": ft.Icons.HEADPHONES,
    "sports_esports": ft.Icons.SPORTS_ESPORTS,
    "movie": ft.Icons.MOVIE,
    "electric_bolt": ft.Icons.ELECTRIC_BOLT,
    "piano": ft.Icons.PIANO,
    "waves": ft.Icons.WAVES,
    "star": ft.Icons.STAR,
}


def resolve_eq_icon(icon_key: str):
    """Resolve an icon key ('hw:<code>' or named key) to a Flet Icon."""
    if isinstance(icon_key, str) and icon_key.startswith("hw:"):
        try:
            return HW_PROFILE_ICONS.get(int(icon_key[3:]), ft.Icons.GRAPHIC_EQ)
        except ValueError:
            return ft.Icons.GRAPHIC_EQ
    return EQ_ICON_KEY_MAP.get(icon_key, ft.Icons.GRAPHIC_EQ)
