"""Apply battery samples to the home screen, tray, and notifications."""

from app.events.topics import BatteryMessage, PubSubTopic

from .stream import BATTERY_UNKNOWN


class BatteryEvents:
    def __init__(
        self,
        *,
        sync_tray=None,
        update_tray,
        notify_battery,
        update_battery,
        update_page,
        record_battery=None,
        get_session=None,
    ):
        self._sync_tray = sync_tray
        self._update_tray = update_tray
        self._notify_battery = notify_battery
        self._update_battery = update_battery
        self._update_page = update_page
        self._record_battery = record_battery
        self._get_session = get_session

    def topic_handlers(self):
        return {PubSubTopic.BATTERY: self.on_battery}

    def on_battery(self, message: BatteryMessage) -> None:
        if (self._get_session is not None
                and "session" in message
                and message["session"] is not None
                and message["session"] != self._get_session()):
            return
        left = message.get("left", BATTERY_UNKNOWN)
        right = message.get("right", BATTERY_UNKNOWN)
        case = message.get("case", BATTERY_UNKNOWN)
        transient = message.get("transient", False)
        self._update_tray(left, right, case, transient=transient)
        self._notify_battery(left, right, case, transient=transient)
        self._update_battery(left, right, case, transient=transient)
        if self._record_battery is not None:
            self._record_battery(left, right, case, transient=transient)
        self._update_page()
