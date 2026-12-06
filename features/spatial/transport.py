"""Serialized spatial audio config transport over the shared RCSP channel."""
import math
import threading
import time
from dataclasses import replace

from app.i18n import error_message, message as m
from infrastructure.bluetooth.packets.config_transport import parse_config_records

from .protocol import (
    CONFIG_BLUETOOTH_INFO,
    CONFIG_DOLBY_SPATIAL_MODE,
    CONFIG_NOTIFY_SOUND,
    CONFIG_SCENE_RENDERING,
    CONFIG_SPATIAL_READ,
    CONFIG_SPATIAL_WRITE,
    CONFIG_VIRTUAL_SURROUND,
    PREFERENCE_LOW_LATENCY,
    SPATIAL_READ_CONFIGS,
    SpatialAptx96kBlockedError,
    SpatialRejectedError,
    SpatialState,
    SpatialTimeoutError,
    SpatialUnconfirmedError,
    build_audio_mode_write,
    build_bool_config_write,
    build_config_read,
    build_scene_write,
    build_spatial_write,
    parse_audio_mode,
    parse_audio_mode_record,
    parse_bluetooth_info_96k_record,
    parse_bool_config,
    parse_bool_record,
    parse_scene_record,
    parse_scene_state,
    parse_spatial_record,
    parse_spatial_state,
)

_CONFIG_ERROR_KEYS = {
    CONFIG_SPATIAL_READ: "spatial",
    CONFIG_DOLBY_SPATIAL_MODE: "audio_mode",
    CONFIG_SCENE_RENDERING: "scene",
    CONFIG_NOTIFY_SOUND: "notify_sound",
    CONFIG_VIRTUAL_SURROUND: "legacy_virtual_surround",
    CONFIG_BLUETOOTH_INFO: "aptx_96k",
}


class SpatialTransport:
    def __init__(self, channel):
        self.channel = channel
        self._lock = threading.RLock()
        self._session = None
        self._state = SpatialState()

    def reset(self):
        """Clear cached state when the shared Bluetooth generation resets."""
        with self._lock:
            self._session = None
            self._state = SpatialState()

    def _check_session(self, session):
        if session != self.channel.generation:
            raise ConnectionError(m("spatial.connection_changed"))

    def current_state(self, session) -> SpatialState | None:
        with self._lock:
            if self._session == session:
                return self._state
            return None

    def _ensure_session_locked(self, session):
        if self._session != session:
            self._session = session
            self._state = SpatialState()

    def _apply_records_locked(self, session, records) -> bool:
        self._ensure_session_locked(session)
        state = self._state
        errors = dict(state.errors)
        changed = False

        if CONFIG_SPATIAL_READ in records:
            try:
                spatial, pref, head, surround, raw = parse_spatial_record(records[CONFIG_SPATIAL_READ])
            except ValueError:
                pass
            else:
                errors.pop("spatial", None)
                state = replace(
                    state,
                    spatial_enabled=spatial,
                    preference=pref,
                    head_tracking=head,
                    virtual_surround=surround,
                    raw_spatial_byte=raw,
                )
                changed = True

        if CONFIG_DOLBY_SPATIAL_MODE in records:
            try:
                mode = parse_audio_mode_record(records[CONFIG_DOLBY_SPATIAL_MODE])
            except ValueError:
                pass
            else:
                errors.pop("audio_mode", None)
                state = replace(state, audio_mode=mode)
                changed = True

        if CONFIG_SCENE_RENDERING in records:
            try:
                enabled, scene = parse_scene_record(records[CONFIG_SCENE_RENDERING])
            except ValueError:
                pass
            else:
                errors.pop("scene", None)
                state = replace(state, scene_enabled=enabled, scene=scene)
                changed = True

        if CONFIG_NOTIFY_SOUND in records:
            try:
                notify = parse_bool_record(records[CONFIG_NOTIFY_SOUND])
            except ValueError:
                pass
            else:
                errors.pop("notify_sound", None)
                state = replace(state, notify_sound=notify)
                changed = True

        if CONFIG_VIRTUAL_SURROUND in records:
            try:
                legacy = parse_bool_record(records[CONFIG_VIRTUAL_SURROUND])
            except ValueError:
                pass
            else:
                errors.pop("legacy_virtual_surround", None)
                state = replace(state, legacy_virtual_surround=legacy)
                changed = True

        if CONFIG_BLUETOOTH_INFO in records:
            aptx_96k = parse_bluetooth_info_96k_record(records[CONFIG_BLUETOOTH_INFO])
            if aptx_96k is not None:
                errors.pop("aptx_96k", None)
                state = replace(state, aptx_96k=aptx_96k)
                changed = True

        if changed:
            self._state = replace(state, errors=errors)
        return changed

    def _set_field_error(self, session, key: str, error):
        with self._lock:
            if session != self.channel.generation:
                return
            self._ensure_session_locked(session)
            errors = dict(self._state.errors)
            if error is None:
                errors.pop(key, None)
            else:
                errors[key] = error
            self._state = replace(self._state, errors=errors)

    def notify(self, session, records) -> SpatialState | None:
        """Consume F4 CommonConfig records (never 001D write ID)."""
        if not any(cfg in records for cfg in SPATIAL_READ_CONFIGS):
            return None
        with self._lock:
            if session != self.channel.generation:
                return None
            if self._apply_records_locked(session, records):
                return self._state
            return None

    def _read_config(self, session, config_id: int, timeout: float):
        data = self.channel.exchange(
            0xF3,
            lambda ss: build_config_read(ss, config_id),
            timeout,
            session,
            config_id,
            namespace="spatial",
        )
        records = parse_config_records(data)
        with self._lock:
            self._check_session(session)
            self._apply_records_locked(session, records)
        return records

    def read_all(self, capabilities, session, timeout=0.6) -> SpatialState:
        """Read each supported spatial config independently without failing all fields."""
        self._check_session(session)
        with self._lock:
            self._ensure_session_locked(session)
        for config_id in capabilities.read_configs():
            try:
                self._read_config(session, config_id, timeout)
            except (OSError, ValueError) as exc:
                self._check_session(session)
                self._set_field_error(session, _CONFIG_ERROR_KEYS[config_id], error_message(exc))
        return self.current_state(session) or SpatialState()

    def _exchange_write(self, builder, timeout: float, session, config_id: int):
        try:
            return self.channel.exchange(0xF2, builder, timeout, session, config_id, namespace="spatial")
        except TimeoutError as exc:
            raise SpatialTimeoutError(exc.args[0] if exc.args else m("spatial.timeout")) from exc
        except ConnectionError as exc:
            self._check_session(session)
            raise SpatialRejectedError(exc.args[0] if exc.args else m("spatial.rejected", code="??")) from exc

    def _validate_timeout(self, timeout: float):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Spatial timeout must be finite and positive")

    def set_spatial(
        self,
        capabilities,
        session,
        *,
        spatial_enabled: bool | None = None,
        preference: int | None = None,
        head_tracking: bool | None = None,
        virtual_surround: bool | None = None,
        timeout: float = 2.0,
    ) -> SpatialState:
        """Serialized read-modify-write on 001D confirmed via 001E."""
        self._validate_timeout(timeout)
        if not capabilities.spatial:
            raise ValueError("Spatial audio control is unavailable")
        if preference is not None and not capabilities.preference:
            raise ValueError("Spatial preference control is unavailable")
        if head_tracking is not None and not capabilities.head_tracking:
            raise ValueError("Head tracking control is unavailable")
        if virtual_surround is not None and not capabilities.virtual_surround:
            raise ValueError("Spatial virtual surround control is unavailable")

        with self.channel.transaction():
            self._check_session(session)
            deadline = time.monotonic() + timeout

            # Guard aptX Adaptive 96 kHz before enabling spatial audio.
            if spatial_enabled is True and capabilities.check_aptx_96k:
                cur = self.current_state(session)
                aptx_96k = cur.aptx_96k if cur else None
                if aptx_96k is None:
                    try:
                        self._read_config(session, CONFIG_BLUETOOTH_INFO, min(0.4, max(0.1, deadline - time.monotonic())))
                    except (OSError, ValueError):
                        self._check_session(session)
                    cur = self.current_state(session)
                    aptx_96k = cur.aptx_96k if cur else None
                if aptx_96k is True:
                    raise SpatialAptx96kBlockedError(m("spatial.aptx_96k_blocked"))

            # Ensure fresh 001E snapshot before bitfield read-modify-write.
            cur = self.current_state(session)
            if cur is None or cur.raw_spatial_byte is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SpatialTimeoutError(m("spatial.timeout"))
                self._read_config(session, CONFIG_SPATIAL_READ, min(0.6, remaining))
                cur = self.current_state(session) or SpatialState()

            target_enabled = cur.spatial_enabled if spatial_enabled is None else bool(spatial_enabled)
            target_pref = (
                (cur.preference if cur.preference is not None else PREFERENCE_LOW_LATENCY)
                if preference is None else int(preference)
            )
            target_head = (bool(cur.head_tracking) if head_tracking is None else bool(head_tracking))
            target_surround = (bool(cur.virtual_surround) if virtual_surround is None else bool(virtual_surround))
            if target_enabled is None:
                target_enabled = False

            revision = self.channel.revision
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SpatialTimeoutError(m("spatial.timeout"))
            try:
                self._exchange_write(
                    lambda ss: build_spatial_write(ss, target_enabled, target_pref, target_head, target_surround),
                    remaining,
                    session,
                    CONFIG_SPATIAL_WRITE,
                )
            except (SpatialRejectedError, SpatialTimeoutError) as exc:
                self._set_field_error(session, "spatial", error_message(exc))
                raise

            confirmed, actual = self.channel.confirm(
                CONFIG_SPATIAL_READ,
                parse_spatial_state,
                lambda rem: parse_spatial_state(self.channel.exchange(
                    0xF3,
                    lambda ss: build_config_read(ss, CONFIG_SPATIAL_READ),
                    rem,
                    session,
                    CONFIG_SPATIAL_READ,
                    namespace="spatial",
                )),
                lambda val: (
                    val[0] == target_enabled
                    and (preference is None or val[1] == target_pref)
                    and (head_tracking is None or val[2] == target_head)
                    and (virtual_surround is None or val[3] == target_surround)
                ),
                max(0, deadline - time.monotonic()),
                session,
                revision,
                namespace="spatial",
            )
            with self._lock:
                self._ensure_session_locked(session)
                errors = dict(self._state.errors)
                if actual is not None:
                    self._state = replace(
                        self._state,
                        spatial_enabled=actual[0],
                        preference=actual[1],
                        head_tracking=actual[2],
                        virtual_surround=actual[3],
                        raw_spatial_byte=actual[4],
                    )
                if confirmed:
                    errors.pop("spatial", None)
                else:
                    errors["spatial"] = m("spatial.unconfirmed")
                self._state = replace(self._state, errors=errors)
            if not confirmed:
                raise SpatialUnconfirmedError(
                    m("spatial.unconfirmed"), last_state=self.current_state(session),
                )
            return self.current_state(session) or SpatialState()

    def set_audio_mode(self, capabilities, session, mode: int, timeout: float = 2.0) -> SpatialState:
        self._validate_timeout(timeout)
        if not capabilities.has_audio_mode_selector or type(mode) is not int or mode not in capabilities.audio_modes:
            raise ValueError("Unsupported spatial audio mode")
        with self.channel.transaction():
            self._check_session(session)
            revision = self.channel.revision
            deadline = time.monotonic() + timeout
            try:
                self._exchange_write(
                    lambda ss: build_audio_mode_write(ss, mode, capabilities.audio_modes),
                    timeout,
                    session,
                    CONFIG_DOLBY_SPATIAL_MODE,
                )
            except (SpatialRejectedError, SpatialTimeoutError) as exc:
                self._set_field_error(session, "audio_mode", error_message(exc))
                raise
            confirmed, actual = self.channel.confirm(
                CONFIG_DOLBY_SPATIAL_MODE,
                parse_audio_mode,
                lambda rem: parse_audio_mode(self.channel.exchange(
                    0xF3,
                    lambda ss: build_config_read(ss, CONFIG_DOLBY_SPATIAL_MODE),
                    rem,
                    session,
                    CONFIG_DOLBY_SPATIAL_MODE,
                    namespace="spatial",
                )),
                lambda val: val == mode,
                max(0, deadline - time.monotonic()),
                session,
                revision,
                namespace="spatial",
            )
            with self._lock:
                self._ensure_session_locked(session)
                errors = dict(self._state.errors)
                if actual is not None:
                    self._state = replace(self._state, audio_mode=actual)
                if confirmed:
                    errors.pop("audio_mode", None)
                else:
                    errors["audio_mode"] = m("spatial.unconfirmed")
                self._state = replace(self._state, errors=errors)
            if not confirmed:
                raise SpatialUnconfirmedError(
                    m("spatial.unconfirmed"), last_state=self.current_state(session),
                )
            return self.current_state(session) or SpatialState()

    def set_scene(self, capabilities, session, enabled: bool, scene: int | None = None, timeout: float = 2.0) -> SpatialState:
        self._validate_timeout(timeout)
        if not capabilities.has_scenes:
            raise ValueError("Spatial scene rendering is unavailable")
        # Validate payload before touching the transport.
        build_scene_write(0, enabled, scene, capabilities.scenes)
        with self.channel.transaction():
            self._check_session(session)
            revision = self.channel.revision
            deadline = time.monotonic() + timeout
            try:
                self._exchange_write(
                    lambda ss: build_scene_write(ss, enabled, scene, capabilities.scenes),
                    timeout,
                    session,
                    CONFIG_SCENE_RENDERING,
                )
            except (SpatialRejectedError, SpatialTimeoutError) as exc:
                self._set_field_error(session, "scene", error_message(exc))
                raise
            confirmed, actual = self.channel.confirm(
                CONFIG_SCENE_RENDERING,
                parse_scene_state,
                lambda rem: parse_scene_state(self.channel.exchange(
                    0xF3,
                    lambda ss: build_config_read(ss, CONFIG_SCENE_RENDERING),
                    rem,
                    session,
                    CONFIG_SCENE_RENDERING,
                    namespace="spatial",
                )),
                lambda val: val[0] == enabled and (not enabled or val[1] == scene),
                max(0, deadline - time.monotonic()),
                session,
                revision,
                namespace="spatial",
            )
            with self._lock:
                self._ensure_session_locked(session)
                errors = dict(self._state.errors)
                if actual is not None:
                    self._state = replace(self._state, scene_enabled=actual[0], scene=actual[1])
                if confirmed:
                    errors.pop("scene", None)
                else:
                    errors["scene"] = m("spatial.unconfirmed")
                self._state = replace(self._state, errors=errors)
            if not confirmed:
                raise SpatialUnconfirmedError(
                    m("spatial.unconfirmed"), last_state=self.current_state(session),
                )
            return self.current_state(session) or SpatialState()

    def _set_bool_config(self, session, config_id: int, field_name: str, enabled: bool, timeout: float) -> SpatialState:
        self._validate_timeout(timeout)
        if type(enabled) is not bool:
            raise ValueError("Switch state must be boolean")
        with self.channel.transaction():
            self._check_session(session)
            revision = self.channel.revision
            deadline = time.monotonic() + timeout
            try:
                self._exchange_write(
                    lambda ss: build_bool_config_write(ss, config_id, enabled),
                    timeout,
                    session,
                    config_id,
                )
            except (SpatialRejectedError, SpatialTimeoutError) as exc:
                self._set_field_error(session, field_name, error_message(exc))
                raise
            confirmed, actual = self.channel.confirm(
                config_id,
                lambda data: parse_bool_config(data, config_id),
                lambda rem: parse_bool_config(self.channel.exchange(
                    0xF3,
                    lambda ss: build_config_read(ss, config_id),
                    rem,
                    session,
                    config_id,
                    namespace="spatial",
                ), config_id),
                lambda val: val == enabled,
                max(0, deadline - time.monotonic()),
                session,
                revision,
                namespace="spatial",
            )
            with self._lock:
                self._ensure_session_locked(session)
                errors = dict(self._state.errors)
                if actual is not None:
                    self._state = replace(self._state, **{field_name: actual})
                if confirmed:
                    errors.pop(field_name, None)
                else:
                    errors[field_name] = m("spatial.unconfirmed")
                self._state = replace(self._state, errors=errors)
            if not confirmed:
                raise SpatialUnconfirmedError(
                    m("spatial.unconfirmed"), last_state=self.current_state(session),
                )
            return self.current_state(session) or SpatialState()

    def set_notify_sound(self, capabilities, session, enabled: bool, timeout: float = 2.0) -> SpatialState:
        if not capabilities.notify_sound:
            raise ValueError("Spatial notify sound control is unavailable")
        return self._set_bool_config(session, CONFIG_NOTIFY_SOUND, "notify_sound", enabled, timeout)

    def set_legacy_virtual_surround(self, capabilities, session, enabled: bool, timeout: float = 2.0) -> SpatialState:
        if not capabilities.legacy_virtual_surround:
            raise ValueError("Legacy virtual surround control is unavailable")
        return self._set_bool_config(session, CONFIG_VIRTUAL_SURROUND, "legacy_virtual_surround", enabled, timeout)
