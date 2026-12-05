"""Background noise transactions, delivered through the existing UI pubsub."""
import threading
from app.i18n import message as m, error_message
from app.events.topics import Publisher, PubSubTopic


class NoiseSettingsController:
    def __init__(self, controller, panel, publish: Publisher):
        self.controller, self.panel, self.publish = controller, panel, publish
        controller.noise_callback = lambda session, state: publish(
            PubSubTopic.NOISE_NOTIFICATION, session=session, state=state)

    def action(self, operation, **kwargs):
        session = self.controller.eq_session
        token = self.panel.begin(operation, session, **kwargs)
        if token is None:
            return

        def work():
            state, error = None, None
            try:
                if operation == "read":
                    state = self.controller.request_noise_settings(session=session)
                elif operation == "write":
                    state = self.controller.set_noise_settings(session=session, **kwargs)
                elif operation == "adaptive":
                    state = self.controller.set_adaptive_noise(session=session, **kwargs)
                else:
                    raise ValueError("Unknown noise operation")
            except (OSError, ValueError) as exc:
                error = m("noise.failed", details=error_message(exc))
                state = getattr(exc, "last_state", None)
                if state is None and hasattr(self.controller, "current_noise_state"):
                    state = self.controller.current_noise_state(session)
            if session == self.controller.eq_session:
                self.publish(PubSubTopic.NOISE_SETTINGS, token=token,
                              state=state, error=error)

        threading.Thread(target=work, daemon=True).start()
