"""Shared Flet panel layout for desktop tray views."""

from dataclasses import dataclass
from typing import Callable

import flet as ft

from app.ui.constants import (
    CARD_BORDER_RADIUS, ICON_BORDER_RADIUS, COLOR_BG, COLOR_HOME_BORDER, COLOR_HOME_CONTROL, COLOR_HOME_MUTED,
    COLOR_HOME_SELECTED, COLOR_HOME_SURFACE, COLOR_TEXT_PRIMARY,
)


@dataclass(frozen=True)
class TrayPanelTheme:
    background: str = COLOR_BG
    surface: str = COLOR_HOME_SURFACE
    border: str = COLOR_HOME_BORDER
    control: str = COLOR_HOME_CONTROL
    accent: str = COLOR_HOME_SELECTED
    text: str = COLOR_TEXT_PRIMARY
    muted: str = COLOR_HOME_MUTED
    radius: int = CARD_BORDER_RADIUS


class TrayPanel(ft.Container):
    """Scrollable panel shell; labels and controls belong to the caller."""

    def __init__(self, title: str, controls=(), *, subtitle: str = "",
                 leading: ft.Control | None = None, theme: TrayPanelTheme | None = None,
                 compact: bool = False):
        self.compact = compact
        self.panel_theme = theme or TrayPanelTheme()
        colors = self.panel_theme
        self.title_text = ft.Text(title, size=14 if compact else 17, weight=ft.FontWeight.W_600,
                                  color=colors.text)
        self.subtitle_text = ft.Text(subtitle, size=12, color=colors.muted,
                                     visible=bool(subtitle))
        heading = ft.Column([self.title_text, self.subtitle_text], spacing=4, expand=True)
        self.heading = heading
        self.header = ft.Row(([leading] if leading is not None else []) + [heading], spacing=8 if compact else 12)
        self.body = ft.Column(list(controls), spacing=6 if compact else 12, expand=True,
                              scroll=ft.ScrollMode.AUTO)
        self.footer = ft.Container(visible=False)
        super().__init__(
            content=ft.Column([
                self.header,
                ft.Divider(color=colors.border, height=1),
                self.body,
                self.footer,
            ], spacing=4 if compact else 16, expand=True),
            padding=8 if compact else 16, border_radius=colors.radius,
            border=ft.Border.all(1, colors.border), bgcolor=colors.surface, expand=True,
        )

    def status(self, label: str, value: str, *, icon=None) -> ft.Row:
        """Create a status row. Keep the returned value Text to update it later."""
        colors = self.panel_theme
        return ft.Row(
            ([ft.Icon(icon, size=18, color=colors.muted)] if icon else []) + [
                ft.Text(label, color=colors.muted, size=13, expand=True),
                ft.Text(value, color=colors.text, size=13),
            ], spacing=8,
        )

    def make_button(self, label: str, on_click: Callable, *, icon=None,
               primary: bool = False, disabled: bool = False) -> ft.Button:
        # Container inherits ActionControl.action, a field initialized to None.
        # Keep the button factory separate from that native Flet property.
        colors = self.panel_theme
        return ft.Button(
            content=label, icon=icon, on_click=on_click, disabled=disabled,
            height=30 if self.compact else None,
            style=ft.ButtonStyle(
                padding=ft.Padding.symmetric(horizontal=8, vertical=2) if self.compact else None,
                text_style=ft.TextStyle(size=12) if self.compact else None,
                visual_density=ft.VisualDensity.COMPACT if self.compact else None,
                bgcolor=colors.accent if primary else colors.control,
                color=colors.text, shape=ft.RoundedRectangleBorder(radius=ICON_BORDER_RADIUS),
            ),
        )

    def toggle(self, label: str, on_change: Callable, *, value: bool = False,
               disabled: bool = False) -> ft.Switch:
        return ft.Switch(label=label, value=value, on_change=on_change,
                         disabled=disabled, active_color=self.panel_theme.accent)
