"""Background spatial audio transactions delivered through the UI pubsub."""
import threading

from app.events.topics import Publisher, PubSubTopic
from app.i18n import error_message, message as m

from .protocol import SpatialAptx96kBlockedError


class SpatialSettingsController:
    def __init__(self, controller, panel, publish: Publisher):
        self.controller, self.panel, self.publish = controller, panel, publish
        controller.spatial_callback = lambda session, state: publish(
            PubSubTopic.SPATIAL_NOTIFICATION, session=session, state=state,
        )

    def action(self, operation, **kwargs):
        session = self.controller.eq_session
        token = self.panel.begin(operation, session, **kwargs)
        if token is None:
            return

        def work():
            state, error = None, None
            try:
                if operation == "read":
                    state = self.controller.request_spatial_settings(session=session)
                elif operation == "spatial":
                    state = self.controller.set_spatial_config(session=session, **kwargs)
                elif operation == "audio_mode":
                    state = self.controller.set_spatial_audio_mode(session=session, **kwargs)
                elif operation == "scene":
                    state = self.controller.set_spatial_scene(session=session, **kwargs)
                elif operation == "notify_sound":
                    state = self.controller.set_spatial_notify_sound(session=session, **kwargs)
                elif operation == "legacy_virtual":
                    state = self.controller.set_legacy_virtual_surround(session=session, **kwargs)
                else:
                    raise ValueError("Unknown spatial operation")
            except SpatialAptx96kBlockedError as exc:
                error = error_message(exc)
                state = self.controller.current_spatial_state(session)
            except (OSError, ValueError) as exc:
                error = m("spatial.failed", details=error_message(exc))
                state = getattr(exc, "last_state", None)
                if state is None and hasattr(self.controller, "current_spatial_state"):
                    state = self.controller.current_spatial_state(session)
            if session == self.controller.eq_session:
                self.publish(
                    PubSubTopic.SPATIAL_SETTINGS,
                    token=token,
                    state=state,
                    error=error,
                )

        threading.Thread(target=work, daemon=True).start()
