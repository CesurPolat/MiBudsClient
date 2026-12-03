"""Common UI components."""

from app.i18n import t, render

import flet as ft

from app.resources import get_resource_path

from ..constants import (
    COLOR_DISABLED,
    COLOR_HOME_BORDER,
    COLOR_HOME_SELECTED_BORDER,
    COLOR_TEXT_PRIMARY,
    DEVICE_IMAGE_SIZE,
)


def settings_input_border(radius: int) -> dict[ft.ControlState, ft.OutlineInputBorder]:
    return {
        ft.ControlState.DEFAULT: ft.OutlineInputBorder(
            border_radius=radius,
            side=ft.BorderSide(color=COLOR_HOME_BORDER),
        ),
        ft.ControlState.FOCUSED: ft.OutlineInputBorder(
            border_radius=radius,
            side=ft.BorderSide(width=2, color=COLOR_HOME_SELECTED_BORDER),
        ),
    }


class StatusBar(ft.Text):
    """Status text display at the bottom of the app."""

    def __init__(self, initial_text: str | None = None):
        super().__init__(
            value=render(initial_text) if initial_text is not None else t("status.starting"),
            color=COLOR_DISABLED,
            size=12
        )

    def update_status(self, text: str, color: str = COLOR_TEXT_PRIMARY) -> None:
        """Update the status text and color."""
        self.value = t("status.message", text=text)
        self.color = color


class DeviceImage(ft.Container):
    """Device image with fallback icon."""

    def __init__(self, src: str | None = None, *, size: int = DEVICE_IMAGE_SIZE):
        self._placeholder_size = min(58, size)
        self._image_control = ft.Image(
            src=get_resource_path(src) if src else "",
            width=size,
            height=size,
            fit="contain",
            error_content=ft.Icon(ft.Icons.HEADSET, size=self._placeholder_size, color="white10"),
        )
        super().__init__(
            content=ft.Container(
                content=self._image_control if src else self._placeholder(self._placeholder_size),
                alignment=ft.Alignment.CENTER,
                border_radius=(size + 4) // 2,
            ),
            width=size + 12,
            height=size + 12,
            alignment=ft.Alignment.CENTER,
            padding=ft.Padding.all(4),
            border_radius=(size + 12) // 2,
            bgcolor=None,
        )

    def set_catalog_image(self, path: str) -> None:
        self._image_control.src = get_resource_path(path) if path else ""
        self.content.content = self._image_control if path else self._placeholder(self._placeholder_size)

    @staticmethod
    def _placeholder(size: int = 58) -> ft.Icon:
        return ft.Icon(ft.Icons.HEADSET, size=size, color="white10")


class AppTitle(ft.Text):
    """Application title text."""

    def __init__(self, title: str):
        super().__init__(
            value=title,
            size=24,
            weight="bold",
            color=COLOR_TEXT_PRIMARY
        )


class Spacer(ft.Container):
    """Vertical spacing container."""

    def __init__(self, height: int = 20, expand: bool = False):
        super().__init__(height=height, expand=expand)


class Footer(ft.Row):
    """Screen navigation on the left; version and GitHub link on the right."""

    def __init__(self, version: str, github_url: str, settings_button=None):
        super().__init__(
            controls=[
                ft.Container(content=settings_button, expand=True,
                             alignment=ft.Alignment.CENTER_LEFT),
                ft.Row(controls=[
                    ft.Text(version, color=COLOR_DISABLED, size=10),
                    ft.Text("|", color=COLOR_DISABLED, size=10),
                    ft.TextButton(
                        content=ft.Row([
                            ft.Image(src=get_resource_path("assets/images/github.svg"),
                                     width=14, height=14, fit="contain"),
                            ft.Text(
                                github_url.replace("https://", ""),
                                color=COLOR_DISABLED,
                                size=10,
                                italic=True,
                            ),
                        ], spacing=4, tight=True,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        url=github_url,
                        style=ft.ButtonStyle(padding=0)
                    ),
                ], spacing=6, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8
        )
