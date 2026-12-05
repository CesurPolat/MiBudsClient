"""Publish battery refreshes and play the app's own case-transition melodies."""

from app.events.topics import BatteryMessage, Publisher, PubSubTopic
from infrastructure.notifications.sound import play_tones

from .stream import battery_state


class BatteryUpdates:
    """Adapt the Bluetooth callback into UI messages without touching controls."""

    def __init__(self, publish: Publisher):
        self._publish = publish
        self._previous_charging_state = {"left": None, "right": None}
        self._last_session = None

    @staticmethod
    def get_charging_state(raw_value):
        state = battery_state(raw_value)
        return state[1] if state is not None else None

    @staticmethod
    def play_charge_transition_sound(started):
        start_pattern = [(880, 80), (1175, 90), (1568, 120)]
        stop_pattern = [(1568, 80), (1175, 90), (880, 120)]
        play_tones(start_pattern if started else stop_pattern)

    def update(self, left, right, case, *, session=None):
        if session is not None and session != self._last_session:
            self._previous_charging_state = {"left": None, "right": None}
            self._last_session = session
        for side, raw_value in (("left", left), ("right", right)):
            previous = self._previous_charging_state[side]
            current = self.get_charging_state(raw_value)
            if previous is not None and current is not None and previous != current:
                self.play_charge_transition_sound(started=current)
            self._previous_charging_state[side] = current

        payload: BatteryMessage = {
            "left": left,
            "right": right,
            "case": case,
            "transient": False,
        }
        if session is not None:
            payload["session"] = session
        self._publish(PubSubTopic.BATTERY, **payload)
