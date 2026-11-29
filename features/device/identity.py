"""Connect the device information panel to background identity requests."""

import threading

from app.i18n import error_message, message as m
from app.events.topics import PubSubTopic
from features.diagnostics.error_reports import publish_exception

from .info import DeviceInfoSection


def create_device_info_section(controller, *, publish, update_status, on_update):
    def query_identity():
        try:
            success, message = controller.request_device_identity()
        except Exception as exc:
            publish_exception(publish, exc, "device_identity")
            success, message = False, m("identity.failed", details=error_message(exc))
        publish(PubSubTopic.DEVICE_IDENTITY, text=message)
        update_status(message, "green" if success else "red")

    def on_check_device_identity(_):
        if section.identity_item.disabled:
            return
        section.set_lookup_result(m("identity.reading"), pending=True)
        on_update()
        threading.Thread(target=query_identity, daemon=True).start()

    section = DeviceInfoSection(on_check_device_identity)
    return section
