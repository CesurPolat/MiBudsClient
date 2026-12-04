"""Disconnect earbuds automatically after sustained audio inactivity."""

import threading
import time
from typing import Callable

from app.i18n import message as m, t
from app.preferences import (
    get_idle_disconnect_enabled,
    get_idle_disconnect_minutes,
    set_idle_disconnect_enabled,
    set_idle_disconnect_minutes,
)
from infrastructure.desktop.audio_idle import (
    disconnect_bluetooth_audio,
    is_device_audio_active,
)

POLL_INTERVAL_SECONDS = 2.0
# Ignore brief notification sounds (< 4s continuous audio).
SUSTAINED_AUDIO_SECONDS = 4.0


class IdleDisconnectMonitor:
    """Watch audio activity on the connected earbuds and disconnect after inactivity."""

    def __init__(
        self,
        *,
        get_controller: Callable,
        get_tray: Callable | None = None,
        audio_active_check: Callable[[str | None, str | None], bool] = is_device_audio_active,
        disconnect_audio: Callable[[str | None, str | None], bool] = disconnect_bluetooth_audio,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self._get_controller = get_controller
        self._get_tray = get_tray
        self._audio_active_check = audio_active_check
        self._disconnect_audio = disconnect_audio
        self._monotonic = monotonic

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._enabled = get_idle_disconnect_enabled()
        self._minutes = get_idle_disconnect_minutes()
        self._idle_since: float | None = None
        self._active_since: float | None = None

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def minutes(self) -> int:
        with self._lock:
            return self._minutes

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        set_idle_disconnect_enabled(enabled)
        with self._lock:
            self._enabled = enabled
            self._idle_since = None
            self._active_since = None

    def set_minutes(self, minutes: int) -> None:
        set_idle_disconnect_minutes(minutes)
        with self._lock:
            self._minutes = get_idle_disconnect_minutes()
            self._idle_since = None
            self._active_since = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run, name="idle-disconnect", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _run(self) -> None:
        while not self._stop_event.wait(POLL_INTERVAL_SECONDS):
            try:
                self._tick()
            except Exception as exc:
                print(f"[IdleDisconnect] Check error: {exc}")

    def _tick(self) -> None:
        with self._lock:
            enabled = self._enabled
            minutes = self._minutes

        controller = self._get_controller()
        if not enabled or controller is None or not controller.connected:
            with self._lock:
                self._idle_since = None
                self._active_since = None
            return

        address = getattr(controller, "device_address", None)
        name = getattr(controller, "device_name", None)
        now = self._monotonic()

        active = self._audio_active_check(address, name)
        should_disconnect = False

        with self._lock:
            if not self._enabled:
                self._idle_since = None
                self._active_since = None
                return

            if self._idle_since is None:
                self._idle_since = now

            if active:
                if self._active_since is None:
                    self._active_since = now
                elif now - self._active_since >= SUSTAINED_AUDIO_SECONDS:
                    self._idle_since = now
            else:
                self._active_since = None

            if now - self._idle_since >= minutes * 60:
                should_disconnect = True
                self._idle_since = None
                self._active_since = None

        if should_disconnect:
            self._trigger_disconnect(controller, address, name, minutes)

    def _trigger_disconnect(self, controller, address: str | None, name: str | None, minutes: int) -> None:
        print(f"[IdleDisconnect] No sustained audio for {minutes}m; disconnecting {name or address or 'earbuds'}.")
        reason = m("battery.idle_disconnected", minutes=minutes)
        try:
            controller.disconnect_for_idle(reason)
        except Exception as exc:
            print(f"[IdleDisconnect] Controller disconnect failed: {exc}")

        os_ok = self._disconnect_audio(address, name)
        print(f"[IdleDisconnect] OS Bluetooth audio disconnect result: {os_ok}")

        tray = self._get_tray() if self._get_tray is not None else None
        if tray is not None:
            try:
                tray.notify(t("battery.idle_disconnect_title"), t("battery.idle_disconnected", minutes=minutes))
            except Exception:
                pass
