"""Execute Hardware and Software EQ work outside Flet and reject stale completions."""

import queue
import threading

from app.events.topics import PubSubTopic
from app.i18n import error_message, message as m
from features.diagnostics.error_reports import publish_exception
from .protocol import EqResult


class EqSettingsController:
    def __init__(self, controller, panel, publish, *, software_eq=None):
        self._controller = controller
        self._panel = panel
        self._publish = publish
        self._software_eq = software_eq
        self._sw_queue: queue.Queue = queue.Queue()
        self._sw_worker_started = False
        self._sw_worker_lock = threading.Lock()

    def _ensure_sw_worker(self) -> None:
        with self._sw_worker_lock:
            if self._sw_worker_started:
                return
            self._sw_worker_started = True
            threading.Thread(target=self._run_sw_queue, daemon=True).start()

    def _run_sw_queue(self) -> None:
        while True:
            job = self._sw_queue.get()
            try:
                job()
            finally:
                self._sw_queue.task_done()

    def action(self, operation, **kwargs):
        if operation.startswith("sw_"):
            self._software_action(operation, **kwargs)
            return
        session = self._controller.eq_session
        token = self._panel.begin(operation)
        if token is None:
            return

        def work():
            try:
                if operation == "read":
                    result = self._controller.request_eq_settings(session=session)
                else:
                    result = self._controller.apply_eq(
                        operation,
                        profile=kwargs.get("profile"),
                        bands=kwargs.get("bands", ()),
                        session=session,
                    )
                profiles = self._controller.eq_profiles
                if self._controller.eq_session != session:
                    return
            except Exception as exc:
                publish_exception(self._publish, exc, "equalizer")
                result = EqResult(False, message=m("eq.failed", details=error_message(exc)))
                profiles = ()
            self._publish(
                PubSubTopic.EQ_SETTINGS,
                token=token,
                result=result,
                profiles=profiles,
                operation=operation,
                custom_profile_id=kwargs.get("custom_profile_id"),
            )

        threading.Thread(target=work, daemon=True).start()

    def _software_action(self, operation, **kwargs):
        if self._software_eq is None:
            return
        token = self._panel.begin_software(operation)
        if token is None:
            return

        def work():
            try:
                if operation == "sw_setup":
                    ok, msg = self._software_eq.setup()
                elif operation == "sw_bypass":
                    self._software_eq.bypass()
                    ok, msg = True, ""
                elif operation == "sw_apply":
                    bands = kwargs.get("bands", ())
                    device_name = kwargs.get("device_name")
                    device_address = kwargs.get("device_address")
                    ok, msg = self._software_eq.apply_bands(
                        bands,
                        device_name=device_name,
                        device_address=device_address,
                    )
                else:
                    ok, msg = False, m("eq.invalid")
                status = self._software_eq.status()
                result = EqResult(ok, message=msg)
            except Exception as exc:
                publish_exception(self._publish, exc, "equalizer_software")
                status = self._software_eq.status()
                result = EqResult(False, message=error_message(exc))
            self._publish(
                PubSubTopic.EQ_SETTINGS,
                token=token,
                result=result,
                profiles=(),
                operation=operation,
                software_status=status,
                profile_id=kwargs.get("profile_id"),
            )

        self._ensure_sw_worker()
        self._sw_queue.put(work)
