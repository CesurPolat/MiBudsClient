"""Write once, then await device confirmation within one time budget."""
import math
import threading
import time
from dataclasses import replace

from app.i18n import error_message, message as m
from .protocol import (
    NoiseRejectedError,
    NoiseTimeoutError,
    NoiseUnconfirmedError,
    build_adaptive_write,
    build_config_read,
    build_noise_level,
    build_noise_mode,
    build_noise_read,
    parse_adaptive_state,
    parse_noise_state,
    wear_requirement,
)
from infrastructure.bluetooth.packets.config_transport import parse_config_records


class NoiseTransport:
    def __init__(self, channel):
        self.channel = channel
        self._updates = threading.Condition()
        self._revision = 0
        self._notification = None
        self._state_session = None
        self._aux_session = None
        self._wear = self._adaptive = None
        self._wear_error = self._adaptive_error = None
        self._last_state = None

    def reset(self):
        """Called after the shared channel generation changes on disconnect."""
        with self._updates:
            self._notification = None
            self._state_session = None
            self._aux_session = None
            self._wear = self._adaptive = None
            self._wear_error = self._adaptive_error = None
            self._last_state = None
            self._revision += 1
            self._updates.notify_all()

    def notify(self, session, state):
        """Receive parsed F4 state from the existing socket listener."""
        with self._updates:
            if session != self.channel.generation:
                return
            self._state_session = session
            enriched = self.enrich(session, state)
            self._notification = (session, enriched)
            self._last_state = enriched
            self._revision += 1
            self._updates.notify_all()

    def enrich(self, session, state):
        if self._aux_session != session:
            return state
        return replace(
            state,
            wear=self._wear,
            adaptive=self._adaptive,
            adaptive_error=self._adaptive_error,
            wear_error=self._wear_error,
        )

    def current_state(self, session):
        with self._updates:
            if self._last_state is not None and self._state_session == session:
                return self.enrich(session, self._last_state)
            return None

    def notify_aux(self, session, records):
        with self._updates:
            if session != self.channel.generation:
                return
            self._aux_session = session
            if 12 in records and len(records[12]) == 1:
                self._wear = records[12][0]
                self._wear_error = None
            if records.get(37) in (b"\x00", b"\x01"):
                self._adaptive = records[37] == b"\x01"
                self._adaptive_error = None
            if self._notification is not None and self._notification[0] == session:
                self._notification = (session, self.enrich(session, self._notification[1]))
            if self._last_state is not None and self._state_session == session:
                self._last_state = self.enrich(session, self._last_state)
            self._revision += 1
            self._updates.notify_all()

    def _record_aux_error(self, session, config, error):
        with self._updates:
            if session != self.channel.generation:
                return
            self._aux_session = session
            if config == 37:
                self._adaptive_error = error
            elif config == 12:
                self._wear_error = error
            if self._last_state is not None and self._state_session == session:
                self._last_state = self.enrich(session, self._last_state)
            self._revision += 1
            self._updates.notify_all()

    def read_aux(self, capabilities, session, timeout=0.4):
        configs = (12, 37) if capabilities.adaptive_transport == "switch" else (12,)
        for config in configs:
            try:
                data = self.channel.exchange(
                    0xF3, lambda ss, cfg=config: build_config_read(ss, cfg),
                    timeout, session, config, namespace="noise",
                )
                self.notify_aux(session, parse_config_records(data))
            except (OSError, ValueError) as exc:
                self._check_session(session)
                self._record_aux_error(session, config, error_message(exc))

    def _exchange_write(self, opcode, builder, timeout, session, config_id):
        try:
            return self.channel.exchange(opcode, builder, timeout, session, config_id, namespace="noise")
        except TimeoutError as exc:
            raise NoiseTimeoutError(exc.args[0] if exc.args else m("noise.timeout")) from exc
        except ConnectionError as exc:
            self._check_session(session)
            raise NoiseRejectedError(exc.args[0] if exc.args else m("noise.rejected", code="??")) from exc

    def set_adaptive(self, capabilities, session, enabled, timeout=2.0):
        if capabilities.adaptive_transport != "switch" or type(enabled) is not bool:
            raise ValueError("Separate adaptive noise control is unavailable")
        with self.channel.transaction():
            self._check_session(session)
            revision = self.channel.revision
            deadline = time.monotonic() + timeout
            try:
                self._exchange_write(
                    0xF2, lambda ss: build_adaptive_write(ss, enabled),
                    timeout, session, 37,
                )
            except (NoiseRejectedError, NoiseTimeoutError) as exc:
                self._record_aux_error(session, 37, error_message(exc))
                raise
            confirmed, actual = self.channel.confirm(
                37, parse_adaptive_state,
                lambda remaining: parse_adaptive_state(self.channel.exchange(
                    0xF3, lambda ss: build_config_read(ss, 37),
                    remaining, session, 37, namespace="noise",
                )),
                lambda value: value == enabled,
                max(0, deadline - time.monotonic()), session, revision, namespace="noise",
            )
            with self._updates:
                self._aux_session = session
                if actual is not None:
                    self._adaptive = actual
                if confirmed:
                    self._adaptive_error = None
                else:
                    self._adaptive_error = m("noise.unconfirmed")
                if self._last_state is not None and self._state_session == session:
                    self._last_state = self.enrich(session, self._last_state)
            if not confirmed:
                raise NoiseUnconfirmedError(
                    m("noise.unconfirmed"), last_state=self.current_state(session),
                )
            remaining = deadline - time.monotonic()
            cached = self.current_state(session)
            if remaining >= 0.1 or cached is None:
                try:
                    return self.read(session, max(0.1, remaining))
                except (TimeoutError, OSError):
                    self._check_session(session)
                    if cached is not None:
                        return cached
                    raise
            return cached

    def _check_session(self, session):
        if session != self.channel.generation:
            raise ConnectionError(m("noise.connection_changed"))

    @staticmethod
    def _matches(state, mode, level):
        return state.mode == mode and (level is None or state.level == level)

    def _wait_for_confirmation(self, session, mode, level, deadline, revision):
        # Application pacing values, not measured firmware timing guarantees.
        read_interval = 0.2
        response_window = 0.4
        next_read = time.monotonic()
        while True:
            with self._updates:
                self._check_session(session)
                now = time.monotonic()
                remaining = deadline - now
                if remaining <= 0:
                    raise NoiseUnconfirmedError(
                        m("noise.unconfirmed"), last_state=self.current_state(session),
                    )
                if self._revision != revision:
                    revision = self._revision
                    notification = self._notification
                    if notification is not None and notification[0] == session:
                        actual = notification[1]
                        if self._matches(actual, mode, level):
                            return actual

                if now < next_read:
                    self._updates.wait(min(next_read - now, remaining))
                    continue

            next_read = time.monotonic() + read_interval
            read_timeout = min(response_window, deadline - time.monotonic())
            if read_timeout <= 0:
                continue
            try:
                actual = self.read(session, read_timeout)
            except TimeoutError:
                # A missing response is retryable within the shared deadline.
                # Rejections, disconnects and malformed responses still fail.
                continue
            self._check_session(session)
            if time.monotonic() <= deadline and self._matches(actual, mode, level):
                return actual

    def read(self, session, timeout=2.0):
        raw_state = parse_noise_state(self.channel.exchange(
            0xF3, build_noise_read, timeout, session, 11, namespace="noise",
        ))
        self._check_session(session)
        with self._updates:
            self._state_session = session
            state = self.enrich(session, raw_state)
            self._last_state = state
        return state

    def apply(self, capabilities, session, mode, level=None, timeout=2.0):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Noise timeout must be finite and positive")
        if type(mode) is not int or mode not in capabilities.modes:
            raise ValueError("Unsupported noise mode")
        reason = wear_requirement(capabilities, self._wear if self._aux_session == session else None, mode)
        if reason:
            raise ValueError(m(reason))
        builder = lambda ss: build_noise_mode(ss, mode)
        opcode = 0x08
        if level is not None:
            # Validate before any transport activity.
            build_noise_level(0, mode, level, capabilities.levels(mode))
            builder = lambda ss: build_noise_level(ss, mode, level, capabilities.levels(mode))
            opcode = 0xF2
        with self.channel.transaction():
            self._check_session(session)
            deadline = time.monotonic() + timeout
            with self._updates:
                # Ignore any notification cached before this write began.
                revision = self._revision
            # ACK rawData is not CommonConfig and is never reported as state.
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise NoiseTimeoutError(m("noise.timeout"))
            self._exchange_write(opcode, builder, remaining, session, None)
            return self._wait_for_confirmation(session, mode, level, deadline, revision)
