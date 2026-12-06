"""Spatial audio protocol, transport, controller, and view tests."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from features.device.catalog.capabilities import DeviceCapabilities, resolve_capabilities
from features.spatial.controller import SpatialSettingsController
from features.spatial.protocol import (
    AUDIO_MODE_DOLBY,
    AUDIO_MODE_XIAOMI,
    CONFIG_BLUETOOTH_INFO,
    CONFIG_DOLBY_SPATIAL_MODE,
    CONFIG_NOTIFY_SOUND,
    CONFIG_SCENE_RENDERING,
    CONFIG_SPATIAL_READ,
    CONFIG_SPATIAL_WRITE,
    CONFIG_VIRTUAL_SURROUND,
    L71_MODEL,
    PREFERENCE_HIGH_QUALITY,
    PREFERENCE_LOW_LATENCY,
    SCENE_UNKNOWN,
    SpatialAptx96kBlockedError,
    SpatialCapabilities,
    SpatialRejectedError,
    SpatialState,
    SpatialTimeoutError,
    SpatialUnconfirmedError,
    build_audio_mode_write,
    build_bool_config_write,
    build_config_read,
    build_scene_write,
    build_spatial_write,
    decode_spatial_byte,
    encode_spatial_byte,
    parse_audio_mode,
    parse_bluetooth_info_96k,
    parse_bluetooth_info_96k_record,
    parse_bool_config,
    parse_scene_record,
    parse_scene_state,
    parse_spatial_record,
    parse_spatial_state,
    spatial_backend_enabled,
    spatial_capabilities,
)
from features.spatial.transport import SpatialTransport
from features.spatial.view import SpatialSettings


def _cfg_record(config_id: int, value: bytes) -> bytes:
    """Build a single CommonConfig TLV record: [len, hi, lo, value...]."""
    return bytes((2 + len(value), (config_id >> 8) & 0xFF, config_id & 0xFF)) + value


class SpatialProtocolTests(unittest.TestCase):
    def test_encode_and_decode_spatial_byte_round_trip(self):
        for enabled in (False, True):
            for pref in (PREFERENCE_HIGH_QUALITY, PREFERENCE_LOW_LATENCY, 2, 3):
                for head in (False, True):
                    for surround in (False, True):
                        raw = encode_spatial_byte(enabled, pref, head, surround)
                        self.assertEqual(
                            decode_spatial_byte(raw),
                            (enabled, pref, head, surround),
                        )
        with self.assertRaises(ValueError):
            encode_spatial_byte(True, preference=4)
        with self.assertRaises(ValueError):
            decode_spatial_byte(256)

    def test_frame_builders_and_parsers(self):
        read_frame = build_config_read(5, CONFIG_SPATIAL_READ)
        self.assertEqual(read_frame[4], 0xF3)
        self.assertEqual(read_frame[7], 5)
        self.assertEqual(read_frame[8:10], bytes((0, CONFIG_SPATIAL_READ)))

        write_frame = build_spatial_write(9, True, PREFERENCE_HIGH_QUALITY, True, True)
        self.assertEqual(write_frame[4], 0xF2)
        self.assertEqual(write_frame[7], 9)
        expected_byte = encode_spatial_byte(True, PREFERENCE_HIGH_QUALITY, True, True)
        self.assertEqual(write_frame[8:12], bytes((3, 0, CONFIG_SPATIAL_WRITE, expected_byte)))

        spatial_data = _cfg_record(CONFIG_SPATIAL_READ, bytes((expected_byte,)))
        self.assertEqual(
            parse_spatial_state(spatial_data),
            (True, PREFERENCE_HIGH_QUALITY, True, True, expected_byte),
        )
        with self.assertRaises(ValueError):
            parse_spatial_record(b"")
        with self.assertRaises(ValueError):
            parse_spatial_state(_cfg_record(CONFIG_NOTIFY_SOUND, b"\x01"))

    def test_audio_mode_scene_and_bool_codecs(self):
        mode_frame = build_audio_mode_write(1, AUDIO_MODE_DOLBY, (AUDIO_MODE_XIAOMI, AUDIO_MODE_DOLBY))
        self.assertEqual(mode_frame[8:12], bytes((3, 0, CONFIG_DOLBY_SPATIAL_MODE, AUDIO_MODE_DOLBY)))
        self.assertEqual(
            parse_audio_mode(_cfg_record(CONFIG_DOLBY_SPATIAL_MODE, b"\x01")),
            AUDIO_MODE_DOLBY,
        )
        with self.assertRaises(ValueError):
            build_audio_mode_write(1, 9, (0, 1))

        scene_on = build_scene_write(2, True, 3, (1, 2, 3))
        self.assertEqual(scene_on[8:13], bytes((4, 0, CONFIG_SCENE_RENDERING, 1, 3)))
        scene_off = build_scene_write(3, False, None, (1, 2, 3))
        self.assertEqual(scene_off[8:12], bytes((3, 0, CONFIG_SCENE_RENDERING, 0)))
        self.assertEqual(parse_scene_state(_cfg_record(CONFIG_SCENE_RENDERING, b"\x01\x03")), (True, 3))
        self.assertEqual(parse_scene_record(b"\x00"), (False, SCENE_UNKNOWN))
        with self.assertRaises(ValueError):
            build_scene_write(2, True, 99, (1, 2, 3))

        bool_frame = build_bool_config_write(4, CONFIG_NOTIFY_SOUND, True)
        self.assertEqual(bool_frame[8:12], bytes((3, 0, CONFIG_NOTIFY_SOUND, 1)))
        self.assertTrue(parse_bool_config(_cfg_record(CONFIG_NOTIFY_SOUND, b"\x01"), CONFIG_NOTIFY_SOUND))
        self.assertFalse(parse_bool_config(_cfg_record(CONFIG_NOTIFY_SOUND, b"\x00"), CONFIG_NOTIFY_SOUND))
        with self.assertRaises(ValueError):
            parse_bool_config(_cfg_record(CONFIG_NOTIFY_SOUND, b"\x02"), CONFIG_NOTIFY_SOUND)

    def test_bluetooth_info_aptx_96k_parser(self):
        # Codec != 7 -> False
        self.assertFalse(parse_bluetooth_info_96k_record(bytes((0, 0, 2, 0, 0, 0, 0, 0, 0, 0xA0))))
        # Codec == 7 with both 0x80 and 0x20 set at byte 9 -> True
        payload_96k = bytes((0, 0, 7, 0, 0, 0, 0, 0, 0, 0xA0))
        self.assertTrue(parse_bluetooth_info_96k_record(payload_96k))
        self.assertTrue(parse_bluetooth_info_96k(_cfg_record(CONFIG_BLUETOOTH_INFO, payload_96k)))
        # Codec == 7 without 96k bits -> False
        self.assertFalse(parse_bluetooth_info_96k_record(bytes((0, 0, 7, 0, 0, 0, 0, 0, 0, 0x80))))
        # Truncated records -> None
        self.assertIsNone(parse_bluetooth_info_96k_record(b"\x00\x00"))
        self.assertIsNone(parse_bluetooth_info_96k_record(bytes((0, 0, 7, 0, 0))))

    def test_capabilities_resolution_l71_firmware_gate_and_aptx_flag(self):
        # L71 requires firmware >= 2.5.6.4 for notify_sound (2007)
        l71_old = DeviceCapabilities(
            model=L71_MODEL, functions=frozenset((2002, 2007)), firmware_version="2.5.6.3",
        )
        l71_new = DeviceCapabilities(
            model=L71_MODEL, functions=frozenset((2002, 2007)), firmware_version="2.5.6.4",
        )
        self.assertFalse(spatial_capabilities(l71_old).notify_sound)
        self.assertTrue(spatial_capabilities(l71_new).notify_sound)

        # N75 / extra_data flag enables aptX 96k check
        n75 = DeviceCapabilities(model="miwear.headphone.n75g", functions=frozenset((2002,)))
        self.assertTrue(spatial_capabilities(n75).check_aptx_96k)
        flagged = DeviceCapabilities(
            model="miwear.headphone.other",
            functions=frozenset((2002, 2003, 2004, 2005, 2009, 2020)),
            options={
                2002: {"isNotSupportAptxAdaptive96k": True},
                2009: {"sound_render": {"scenes": [1, 2, 255, 3]}},
                2020: {"mode": [0, 1]},
            },
        )
        sc = spatial_capabilities(flagged)
        self.assertTrue(sc.supported and spatial_backend_enabled(flagged))
        self.assertTrue(sc.check_aptx_96k)
        self.assertEqual(sc.scenes, (1, 2, 3))
        self.assertEqual(sc.audio_modes, (0, 1))
        self.assertEqual(
            sc.read_configs(),
            (
                CONFIG_SPATIAL_READ,
                CONFIG_DOLBY_SPATIAL_MODE,
                CONFIG_SCENE_RENDERING,
                CONFIG_BLUETOOTH_INFO,
            ),
        )

        # Model with no spatial functions
        play_caps = resolve_capabilities("Redmi Buds 6 Play")
        self.assertFalse(spatial_capabilities(play_caps).supported)


class SpatialTransportTests(unittest.TestCase):
    def setUp(self):
        self.channel = Mock(generation=5, revision=1)
        self.channel.transaction.return_value.__enter__ = Mock()
        self.channel.transaction.return_value.__exit__ = Mock(return_value=False)
        self.transport = SpatialTransport(self.channel)
        self.caps = SpatialCapabilities(
            spatial=True,
            preference=True,
            head_tracking=True,
            virtual_surround=True,
            audio_modes=(AUDIO_MODE_XIAOMI, AUDIO_MODE_DOLBY),
            scenes=(1, 2, 3),
            notify_sound=True,
            check_aptx_96k=True,
        )

    def test_read_all_isolates_per_config_errors(self):
        spatial_byte = encode_spatial_byte(True, PREFERENCE_LOW_LATENCY, False, True)
        self.channel.exchange.side_effect = [
            _cfg_record(CONFIG_SPATIAL_READ, bytes((spatial_byte,))),
            TimeoutError("audio mode timed out"),
            _cfg_record(CONFIG_SCENE_RENDERING, b"\x01\x02"),
            _cfg_record(CONFIG_NOTIFY_SOUND, b"\x01"),
            _cfg_record(CONFIG_BLUETOOTH_INFO, bytes((0, 0, 2, 0, 0, 0, 0, 0, 0, 0))),
        ]
        state = self.transport.read_all(self.caps, session=5)
        self.assertTrue(state.spatial_enabled)
        self.assertTrue(state.virtual_surround)
        self.assertEqual((state.scene_enabled, state.scene), (True, 2))
        self.assertTrue(state.notify_sound)
        self.assertFalse(state.aptx_96k)
        self.assertIn("audio_mode", state.errors)
        self.assertNotIn("spatial", state.errors)

    def test_set_spatial_blocks_when_aptx_96k_active(self):
        # Seed aptx_96k=True via notification
        self.transport.notify(5, {CONFIG_BLUETOOTH_INFO: bytes((0, 0, 7, 0, 0, 0, 0, 0, 0, 0xA0))})
        with self.assertRaises(SpatialAptx96kBlockedError):
            self.transport.set_spatial(self.caps, session=5, spatial_enabled=True)
        self.channel.exchange.assert_not_called()

    def test_set_spatial_read_modify_write_and_confirm(self):
        initial_byte = encode_spatial_byte(False, PREFERENCE_HIGH_QUALITY, False, False)
        updated_byte = encode_spatial_byte(True, PREFERENCE_HIGH_QUALITY, True, False)
        self.transport.notify(5, {
            CONFIG_SPATIAL_READ: bytes((initial_byte,)),
            CONFIG_BLUETOOTH_INFO: bytes((0, 0, 2, 0, 0, 0, 0, 0, 0, 0)),
        })
        self.channel.exchange.return_value = b""
        self.channel.confirm.return_value = (
            True, (True, PREFERENCE_HIGH_QUALITY, True, False, updated_byte),
        )
        state = self.transport.set_spatial(
            self.caps, session=5, spatial_enabled=True, head_tracking=True,
        )
        self.assertTrue(state.spatial_enabled)
        self.assertEqual(state.preference, PREFERENCE_HIGH_QUALITY)
        self.assertTrue(state.head_tracking)
        self.assertFalse(state.virtual_surround)

    def test_set_spatial_unconfirmed_raises_with_last_state(self):
        initial_byte = encode_spatial_byte(False, PREFERENCE_LOW_LATENCY, False, False)
        self.transport.notify(5, {
            CONFIG_SPATIAL_READ: bytes((initial_byte,)),
            CONFIG_BLUETOOTH_INFO: bytes((0, 0, 2, 0, 0, 0, 0, 0, 0, 0)),
        })
        self.channel.exchange.return_value = b""
        self.channel.confirm.return_value = (
            False, (False, PREFERENCE_LOW_LATENCY, False, False, initial_byte),
        )
        with self.assertRaises(SpatialUnconfirmedError) as ctx:
            self.transport.set_spatial(self.caps, session=5, spatial_enabled=True)
        self.assertIsNotNone(ctx.exception.last_state)
        self.assertFalse(ctx.exception.last_state.spatial_enabled)
        self.assertIn("spatial", ctx.exception.last_state.errors)

    def test_write_rejection_and_timeout_map_to_spatial_errors(self):
        self.channel.exchange.side_effect = ConnectionError("rejected 01")
        with self.assertRaises(SpatialRejectedError):
            self.transport.set_audio_mode(self.caps, session=5, mode=AUDIO_MODE_DOLBY)
        self.channel.exchange.side_effect = TimeoutError("timed out")
        with self.assertRaises(SpatialTimeoutError):
            self.transport.set_scene(self.caps, session=5, enabled=True, scene=2)

    def test_notify_ignores_write_id_and_stale_session_and_reset_clears(self):
        # 001D write config must be ignored
        self.assertIsNone(self.transport.notify(5, {CONFIG_SPATIAL_WRITE: b"\x01"}))
        # Stale session must be ignored
        self.assertIsNone(self.transport.notify(4, {CONFIG_NOTIFY_SOUND: b"\x01"}))
        # Current session updates state
        state = self.transport.notify(5, {CONFIG_NOTIFY_SOUND: b"\x01"})
        self.assertTrue(state.notify_sound)
        self.transport.reset()
        self.assertIsNone(self.transport.current_state(5))


class SpatialControllerAndViewTests(unittest.TestCase):
    def test_controller_routes_operations_and_ignores_stale_session(self):
        publish = Mock()
        controller = Mock(eq_session=10)
        state = SpatialState(spatial_enabled=True)
        controller.request_spatial_settings.return_value = state
        panel = Mock()
        panel.begin.return_value = 1

        sc = SpatialSettingsController(controller, panel, publish)
        with patch("features.spatial.controller.threading.Thread") as thread_cls:
            sc.action("read")
            worker = thread_cls.call_args.kwargs["target"]
            worker()
        publish.assert_called_once_with(
            "spatial_settings", token=1, state=state, error=None,
        )

        # Stale session suppresses publish
        publish.reset_mock()
        with patch("features.spatial.controller.threading.Thread") as thread_cls:
            sc.action("read")
            controller.eq_session = 11
            thread_cls.call_args.kwargs["target"]()
        publish.assert_not_called()

    def test_view_applies_state_and_dispatches_actions(self):
        action = Mock()
        view = SpatialSettings(on_action=action, on_update=Mock())
        caps = DeviceCapabilities(
            model="miwear.headphone.test",
            functions=frozenset((2002, 2003, 2004, 2005, 2007, 2009, 2020)),
            options={
                2009: {"sound_render": {"scenes": [1, 2, 3]}},
                2020: {"mode": [0, 1]},
            },
        )
        view.capabilities = spatial_capabilities(caps)
        view.set_connection(True, True)
        token = view.begin("read", session=1)
        self.assertIsNotNone(token)
        state = SpatialState(
            spatial_enabled=True,
            preference=PREFERENCE_LOW_LATENCY,
            head_tracking=True,
            virtual_surround=False,
            audio_mode=AUDIO_MODE_XIAOMI,
            scene_enabled=True,
            scene=2,
            notify_sound=True,
        )
        view.complete(token, state, None)
        self.assertEqual(view._state, state)
        self.assertFalse(view._busy)
        # Disconnecting clears state
        view.set_connection(False, False)
        self.assertIsNone(view._state)


if __name__ == "__main__":
    unittest.main()
