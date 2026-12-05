"""Apply latency and game-monitor topics on the UI loop."""

import threading

from app.i18n import t
from app.events.topics import (
    AutoHoldReleasedMessage,
    FullscreenStateMessage,
    LatencyMessage,
    PubSubTopic,
)


class LatencyEvents:
    def __init__(self, *, latency, settings, publish, update_page, request_content_fit=None):
        self._latency = latency
        self._settings = settings
        self._publish = publish
        self._update_page = update_page
        self._request_content_fit = request_content_fit
        self._display_lock = threading.Lock()

    def topic_handlers(self):
        return {
            PubSubTopic.LATENCY: self.on_latency,
            PubSubTopic.AUTO_HOLD_RELEASED: self.on_hold_released,
            PubSubTopic.FULLSCREEN_STATE: self.on_fullscreen_state,
        }

    def on_latency(self, message: LatencyMessage) -> None:
        self.refresh()

    def refresh(self, *, commit: bool = True):
        # Messages can arrive out of order. Render the controller's current state.
        with self._display_lock:
            state = self._latency.get_display_state()
            mode, enabled = state["mode"], state["enabled"]
            self._settings.set_latency_mode(mode)
            self._settings.latency_item.set_device_state(enabled, state.get("activation_app", ""))
            if state["error"]:
                text, color = state["error"], "red"
            elif enabled is None:
                text, color = t("latency.unknown"), "white"
            elif enabled:
                text, color = t("latency.low_set"), "blue"
            else:
                text, color = t("latency.standard_set"), "white"
            if not commit:
                return text, color
            self._publish(PubSubTopic.STATUS, text=text, color=color)
            self._update_page()
            if self._request_content_fit is not None:
                self._request_content_fit()
            return text, color

    def on_hold_released(self, message: AutoHoldReleasedMessage) -> None:
        self._latency.on_hold_released(str(message.get("app_id", "")))

    def on_fullscreen_state(self, message: FullscreenStateMessage) -> None:
        is_fullscreen = bool(message.get("is_fullscreen", False))
        app_id = str(message.get("app_id", "")).strip().lower()
        self._latency.on_monitor_state(is_fullscreen, app_id)
