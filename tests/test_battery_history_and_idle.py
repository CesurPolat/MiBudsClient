"""Battery history persistence, chart compaction, idle auto-disconnect, and session checks."""

import os
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from features.battery.chart import _compact_segment, _format_hover_time, _format_tick
from features.battery.events import BatteryEvents
from features.battery.history import (
    BatteryHistoryStore,
    BatterySample,
    MAX_SAMPLES_PER_DEVICE,
    RETENTION_SECONDS,
    normalize_device_key,
)
from features.battery.idle_disconnect import IdleDisconnectMonitor, SUSTAINED_AUDIO_SECONDS
from features.battery.stream import BATTERY_UNKNOWN
from features.device.catalog_sync import CatalogSync


class BatteryHistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "battery_history.json")

    def test_sample_round_trip_and_sanitization(self):
        sample = BatterySample(ts=1700000000.123, left=80, right=188, case=255, gap=True)
        restored = BatterySample.from_dict(sample.to_dict())
        self.assertEqual(restored, BatterySample(ts=1700000000.12, left=80, right=188, case=255, gap=True))
        # All-unknown or invalid timestamps are dropped
        self.assertIsNone(BatterySample.from_dict({"ts": 100, "l": 255, "r": 255, "c": 255}))
        self.assertIsNone(BatterySample.from_dict({"ts": 0, "l": 50, "r": 50, "c": 50}))
        self.assertIsNone(BatterySample.from_dict("not a dict"))
        # Out-of-range byte is sanitized to BATTERY_UNKNOWN while valid ones remain
        partial = BatterySample.from_dict({"ts": 100, "l": 105, "r": 50, "c": 255})
        self.assertEqual((partial.left, partial.right, partial.case), (BATTERY_UNKNOWN, 50, BATTERY_UNKNOWN))

    def test_record_deduplicates_marks_gap_and_persists(self):
        now = time.time()
        store = BatteryHistoryStore(path=self.path)
        self.assertFalse(store.record("aa:bb:cc", 255, 255, 255, ts=now))
        self.assertTrue(store.record("aa:bb:cc", 80, 75, 90, ts=now - 120))
        # Identical values while still connected are skipped
        self.assertFalse(store.record("AA:BB:CC", 80, 75, 90, ts=now - 60))
        # After disconnect, even identical values are stored with gap=True
        store.mark_disconnected("aa:bb:cc")
        self.assertTrue(store.record("aa:bb:cc", 80, 75, 90, ts=now))
        entries = store.samples("aa:bb:cc")
        self.assertEqual(len(entries), 2)
        self.assertFalse(entries[0].gap)
        self.assertTrue(entries[1].gap)

        # Reload from disk preserves normalized key and samples
        reloaded = BatteryHistoryStore(path=self.path)
        self.assertEqual(len(reloaded.samples("AA:BB:CC")), 2)
        self.assertEqual(reloaded.latest("aa:bb:cc").left, 80)
        self.assertEqual(len(reloaded.samples("aa:bb:cc", window_seconds=30, now=now)), 1)

        reloaded.clear("aa:bb:cc")
        self.assertFalse(reloaded.has_any_samples("aa:bb:cc"))
        self.assertEqual(normalize_device_key(None), "default")

    def test_retention_and_sample_cap(self):
        now = time.time()
        store = BatteryHistoryStore(path=self.path)
        store.record("dev1", 90, 90, 90, ts=now - RETENTION_SECONDS - 100)
        store.record("dev1", 85, 85, 85, ts=now)
        entries = store.samples("dev1")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].left, 85)

        # Sample cap trims oldest entries
        with patch.object(store, "_save"):
            for i in range(MAX_SAMPLES_PER_DEVICE + 10):
                store.record("dev2", i % 100, 50, 50, ts=now + i)
        self.assertEqual(len(store.samples("dev2")), MAX_SAMPLES_PER_DEVICE)


class BatteryChartTests(unittest.TestCase):
    def test_compact_segment_omits_unchanged_intermediate_points(self):
        segment = [
            (0.0, 10.0, 80, False),
            (10.0, 10.0, 80, False),
            (20.0, 10.0, 80, False),
            (30.0, 15.0, 75, False),
            (40.0, 15.0, 75, False),
            (50.0, 15.0, 75, False),
        ]
        compacted = _compact_segment(segment)
        # Keeps start (80), transition (75), and final endpoint (75)
        self.assertEqual([pt[0] for pt in compacted], [0.0, 30.0, 50.0])
        # Segments of length <= 2 are untouched
        short = segment[:2]
        self.assertEqual(_compact_segment(short), short)

    def test_tick_and_hover_time_formatting(self):
        ts = 1700000000.0
        self.assertEqual(len(_format_tick(ts, 6 * 3600)), 5)  # HH:MM
        self.assertIn("/", _format_tick(ts, 7 * 24 * 3600))   # DD/MM
        self.assertIn("/", _format_hover_time(ts, 7 * 24 * 3600))


class IdleDisconnectMonitorTests(unittest.TestCase):
    def _make_monitor(self, *, active_fn, disconnect_fn, clock, controller, tray=None):
        with patch("features.battery.idle_disconnect.get_idle_disconnect_enabled", return_value=True), \
             patch("features.battery.idle_disconnect.get_idle_disconnect_minutes", return_value=5):
            return IdleDisconnectMonitor(
                get_controller=lambda: controller,
                get_tray=(lambda: tray) if tray is not None else None,
                audio_active_check=active_fn,
                disconnect_audio=disconnect_fn,
                monotonic=clock,
            )

    def test_sustained_audio_resets_idle_but_brief_sound_does_not(self):
        now = [0.0]
        audio_active = [False]
        controller = Mock(connected=True, device_address="AA:BB:CC:DD:EE:FF", device_name="Buds")
        disconnect_audio = Mock(return_value=True)
        tray = Mock()
        monitor = self._make_monitor(
            active_fn=lambda a, n: audio_active[0],
            disconnect_fn=disconnect_audio,
            clock=lambda: now[0],
            controller=controller,
            tray=tray,
        )

        # Start idle at t=0
        monitor._tick()
        # Brief 2s audio burst (< SUSTAINED_AUDIO_SECONDS) must NOT reset idle timer
        now[0] = 100.0
        audio_active[0] = True
        monitor._tick()
        now[0] = 102.0
        audio_active[0] = False
        monitor._tick()
        self.assertEqual(monitor._idle_since, 0.0)

        # Sustained audio (>= SUSTAINED_AUDIO_SECONDS) resets idle timer
        now[0] = 200.0
        audio_active[0] = True
        monitor._tick()
        now[0] = 200.0 + SUSTAINED_AUDIO_SECONDS
        monitor._tick()
        self.assertEqual(monitor._idle_since, 200.0 + SUSTAINED_AUDIO_SECONDS)
        controller.disconnect_for_idle.assert_not_called()

        # After 5 minutes (300s) of silence, triggers disconnect + OS audio disconnect + tray notify
        audio_active[0] = False
        now[0] += 300.0
        monitor._tick()
        controller.disconnect_for_idle.assert_called_once()
        disconnect_audio.assert_called_once_with("AA:BB:CC:DD:EE:FF", "Buds")
        tray.notify.assert_called_once()

    def test_disabled_or_disconnected_clears_timers(self):
        now = [10.0]
        controller = Mock(connected=True, device_address="AA:BB", device_name="Buds")
        monitor = self._make_monitor(
            active_fn=lambda a, n: False,
            disconnect_fn=Mock(return_value=True),
            clock=lambda: now[0],
            controller=controller,
        )
        monitor._tick()
        self.assertEqual(monitor._idle_since, 10.0)
        controller.connected = False
        monitor._tick()
        self.assertIsNone(monitor._idle_since)


class AsyncSessionValidationTests(unittest.TestCase):
    def test_battery_events_rejects_stale_session_and_accepts_current(self):
        session = [3]
        update_tray = Mock()
        notify = Mock()
        update_battery = Mock()
        record = Mock()
        update_page = Mock()
        events = BatteryEvents(
            update_tray=update_tray,
            notify_battery=notify,
            update_battery=update_battery,
            record_battery=record,
            update_page=update_page,
            get_session=lambda: session[0],
        )

        # Stale session message is ignored completely
        events.on_battery({"left": 50, "right": 60, "case": 70, "transient": False, "session": 2})
        update_tray.assert_not_called()
        update_battery.assert_not_called()
        record.assert_not_called()
        update_page.assert_not_called()

        # Matching session message is processed
        events.on_battery({"left": 50, "right": 60, "case": 70, "transient": False, "session": 3})
        update_tray.assert_called_once_with(50, 60, 70, transient=False)
        notify.assert_called_once_with(50, 60, 70, transient=False)
        update_battery.assert_called_once_with(50, 60, 70, transient=False)
        record.assert_called_once_with(50, 60, 70, transient=False)
        update_page.assert_called_once()

    def test_catalog_sync_skips_stale_session_after_image_fetch(self):
        session = [1]
        publish = Mock()
        client = Mock()
        client.load_last_device_image.return_value = ("", "")
        client.resolve_asset_url.return_value = "https://example.com/buds.png"

        def slow_cache_image(_url):
            # Device reconnected with a new session while image was downloading
            session[0] = 2
            return "/tmp/buds.png"

        client.cache_image.side_effect = slow_cache_image
        sync = CatalogSync(
            publish=publish,
            get_identity=lambda: None,
            get_device_name=lambda: "Redmi Buds 6 Play",
            get_session=lambda: session[0],
            app_version="v1.0.0",
            client=client,
        )
        sync._publish_device()
        # CAPABILITIES_CHANGED may be emitted before download, but CATALOG_DEVICE must NOT be published for stale session
        published_topics = [call.args[0] for call in publish.call_args_list]
        self.assertNotIn("catalog_device", published_topics)
        self.assertTrue(sync._wake.is_set())


if __name__ == "__main__":
    unittest.main()
