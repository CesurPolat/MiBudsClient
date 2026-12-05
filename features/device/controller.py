"""Coordinate device callbacks, battery requests, and reconnects for the UI."""

from app.i18n import message as m
from app.events.topics import Publisher, PubSubTopic
from app.preferences import get_selected_bluetooth_address
from infrastructure.desktop.audio_idle import reconnect_bluetooth_audio

import threading
from typing import Callable

from ..battery.updates import BatteryUpdates


class DeviceConnection:
    """Publish device updates and run connection work outside UI callbacks."""

    def __init__(self, publish: Publisher, get_controller: Callable):
        self._publish = publish
        self._get_controller = get_controller
        self._battery_updates = BatteryUpdates(publish)
        self._reconnect_lock = threading.Lock()
        self._reconnect_in_progress = False
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def select_device(self, address: str) -> None:
        controller = self._get_controller()
        if controller is not None and not self._stopped.is_set():
            threading.Thread(target=controller.select_device, args=(address,), daemon=True).start()

    def update_status(self, text: str, color: str = "white") -> None:
        if self._stopped.is_set():
            return
        self._publish(PubSubTopic.STATUS, text=text, color=color)

    def update_battery(self, left: int, right: int, case: int, *, session=None) -> None:
        if self._stopped.is_set():
            return
        if session is None:
            controller = self._get_controller()
            if controller is not None:
                session = controller.eq_session
        self._battery_updates.update(left, right, case, session=session)

    def request_battery(self) -> None:
        """Request fresh battery readings from the earbuds on a background thread."""
        controller = self._get_controller()
        if self._stopped.is_set() or controller is None or not controller.connected:
            return

        def worker() -> None:
            if self._stopped.is_set():
                return
            self.update_status(m("battery.refreshing"), "orange")
            success, reason = controller.request_battery(user_initiated=True)
            if not success and reason:
                self.update_status(reason, "red")

        threading.Thread(target=worker, daemon=True).start()

    def request_battery_delayed(self) -> None:
        """Request battery data after the existing one-second startup delay."""
        threading.Thread(target=self._request_battery_delayed, daemon=True).start()

    def _request_battery_delayed(self) -> None:
        if self._stopped.wait(1):
            return
        controller = self._get_controller()
        if controller is not None and controller.connected:
            controller.request_battery(user_initiated=False)

    def reconnect_on_show(self) -> None:
        """Reconnect when the window is shown, allowing only one worker at a time."""
        controller = self._get_controller()
        if self._stopped.is_set() or controller is None or controller.connected:
            return
        with self._reconnect_lock:
            if self._reconnect_in_progress:
                return
            self._reconnect_in_progress = True

        def reconnect_worker() -> None:
            try:
                if self._stopped.is_set():
                    return
                was_idle = bool(getattr(controller, "idle_disconnected", False))
                controller.resume_reconnect_attempts()
                self.update_status(m("connection.reconnecting"), "orange")
                if was_idle:
                    address = getattr(controller, "device_address", None) or get_selected_bluetooth_address()
                    name = getattr(controller, "device_name", None)
                    if reconnect_bluetooth_audio(address, name):
                        if self._stopped.wait(1.5):
                            return
                controller.reconnect(force_rediscovery=True)
            finally:
                self._reset_reconnect()

        try:
            threading.Thread(target=reconnect_worker, daemon=True).start()
        except Exception:
            self._reset_reconnect()
            raise

    def _reset_reconnect(self) -> None:
        with self._reconnect_lock:
            self._reconnect_in_progress = False
