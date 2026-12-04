"""Connection feedback styled to match the home control panel."""

from app.i18n import Message, t, render

import flet as ft
from app.ui.constants import HOME_CONTROLS_HEIGHT

class ConnectionPanel(ft.Column):
    def __init__(self):
        self._failure_reason = ""
        self.device_selector = ft.Dropdown(label=t("connection.choose_device"), visible=False,
                                            text_size=12, dense=True)
        self.connection_label = ft.Text(t("connection.connecting"), size=18, color="white", weight="w500",
                                        text_align=ft.TextAlign.CENTER)
        self.connection_progress = ft.ProgressRing(width=28, height=28, stroke_width=3, color="white")
        self.connection_reason = ft.Text(
            size=12, color="white70", visible=False, selectable=True,
            text_align=ft.TextAlign.CENTER,
        )
        self.report_status = ft.Text(size=11, color="white70", visible=False, selectable=True,
                                     text_align=ft.TextAlign.CENTER)
        self.retry_button = ft.TextButton(
            content=ft.Text(t("connection.retry")), icon=ft.Icons.REFRESH, visible=False,
            style=ft.ButtonStyle(color="white"),
        )
        self._progress_slot = ft.Container(
            content=self.connection_progress, height=28, alignment=ft.Alignment.CENTER)
        self._reason_slot = ft.Container(
            content=ft.Column([self.connection_reason, self.report_status], scroll=ft.ScrollMode.AUTO,
                              alignment=ft.MainAxisAlignment.CENTER,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            height=64, alignment=ft.Alignment.CENTER,
            padding=ft.Padding.symmetric(horizontal=16), visible=False)
        self._retry_slot = ft.Container(
            content=self.retry_button, height=36, alignment=ft.Alignment.CENTER, visible=False)
        super().__init__(controls=[
            self.device_selector,
            ft.Container(content=ft.Container(content=ft.Icon(ft.Icons.BLUETOOTH, size=28, color="white"),
                         width=52, height=52, border_radius=16, bgcolor="#23364C",
                         alignment=ft.Alignment.CENTER), height=52, alignment=ft.Alignment.CENTER),
            self._progress_slot,
            ft.Container(content=self.connection_label, alignment=ft.Alignment.CENTER),
            self._reason_slot,
            self._retry_slot,
        ], spacing=12, height=HOME_CONTROLS_HEIGHT - 12,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    def update_connection_state(self, state: str, reason: str = "") -> None:
        connecting = state in {"connecting", "retrying", "loading"}
        failed = state == "failed"
        can_retry = state in {"failed", "disconnected"}
        if failed and reason:
            self._failure_reason = reason
        elif state in {"connected", "loading"}:
            self._failure_reason = ""
        # Automatic retries must not replace the actionable failure with a
        # countdown or briefly hide it while the next connection is attempted.
        display_reason = self._failure_reason if state in {"connecting", "retrying"} and self._failure_reason else reason
        no_device = getattr(display_reason, "key", None) == "connection.no_device"
        self.connection_label.value = {
            "connecting": t("connection.connecting"),
            "retrying": t("connection.connecting"),
            "loading": t("eq.reading"),
            "connected": t("connection.connected"),
            "failed": t("connection.failed"),
        }.get(state, t("connection.waiting"))
        if no_device:
            self.connection_label.value = render(display_reason)
            self.report_status.visible = False
        self.connection_label.color = "white"
        self.connection_progress.visible = self._progress_slot.visible = connecting and not no_device
        short_reason = display_reason
        if isinstance(display_reason, Message) and display_reason.key == "connection.technical":
            short_reason = display_reason.params.get("reason", display_reason)
        self.connection_reason.value = render(short_reason)
        self.connection_reason.tooltip = render(display_reason) if display_reason else None
        self.connection_reason.visible = bool(display_reason) and not no_device
        self._reason_slot.visible = self.connection_reason.visible or self.report_status.visible
        self.retry_button.visible = can_retry
        self._retry_slot.visible = can_retry
        self.retry_button.disabled = connecting

    def update_report_status(self, state):
        if (state not in {"queued", "sent", "failed"}
                or getattr(self._failure_reason, "key", None) == "connection.no_device"):
            return
        self.report_status.value = t("report." + state)
        self.report_status.visible = True
        self._reason_slot.visible = True
