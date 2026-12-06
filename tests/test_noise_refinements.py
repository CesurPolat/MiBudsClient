"""Tests for recent ANC error/adaptive refinements and GestureTransport single-parse notifications."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from features.device.catalog.capabilities import resolve_capabilities
from features.gestures.transport import GestureTransport
from features.noise.protocol import (
    NoiseRejectedError,
    NoiseTimeoutError,
    NoiseUnconfirmedError,
    noise_capabilities,
)
from features.noise.transport import NoiseTransport


class NoiseTransportRefinementsTests(unittest.TestCase):
    def setUp(self):
        self.channel = Mock(generation=3, revision=1)
        self.channel.transaction.return_value.__enter__ = Mock()
        self.channel.transaction.return_value.__exit__ = Mock(return_value=False)
        self.caps = noise_capabilities(resolve_capabilities("Redmi Buds 5 Pro"))

    def test_write_rejection_and_timeout_raise_specific_noise_errors(self):
        self.channel.exchange.side_effect = ConnectionError("rejected")
        with self.assertRaises(NoiseRejectedError):
            NoiseTransport(self.channel).apply(self.caps, 3, 1)

        self.channel.exchange.side_effect = TimeoutError("timed out")
        with self.assertRaises(NoiseTimeoutError):
            NoiseTransport(self.channel).apply(self.caps, 3, 1)

    def test_unconfirmed_write_preserves_last_reported_state(self):
        # ACK succeeds, readback returns mode=0 (off) instead of requested mode=1 (ANC)
        self.channel.exchange.side_effect = [b"ACK", bytes.fromhex("04 00 0b 00 00")]
        with patch("features.noise.transport.time.monotonic", side_effect=[0] * 7 + [3]):
            with self.assertRaises(NoiseUnconfirmedError) as ctx:
                NoiseTransport(self.channel).apply(self.caps, 3, 1)
        self.assertIsNotNone(ctx.exception.last_state)
        self.assertEqual(ctx.exception.last_state.mode, 0)


class GestureTransportSingleParseTests(unittest.TestCase):
    def test_notify_parses_gesture_records_and_ignores_stale_generation_or_other_configs(self):
        conn = SimpleNamespace(connected=True, send=Mock())
        transport = GestureTransport(conn)
        gen = transport.generation

        # Non-gesture config updates channel values but returns None
        self.assertIsNone(transport.notify(gen, {7: b"\x00"}))
        # Stale generation is ignored
        self.assertIsNone(transport.notify(gen - 1, {2: bytes.fromhex("01 01 03")}))
        # Valid gesture config 2 returns parsed assignments (including physical aliases)
        assignments = transport.notify(gen, {2: bytes.fromhex("01 01 03 02 02 03")})
        self.assertEqual(assignments[1], (1, 3))
        self.assertEqual(assignments[2], (2, 3))
        self.assertEqual(assignments[4004], (1, 3))
        self.assertEqual(assignments[4005], (2, 3))
        # Malformed gesture payload returns None safely
        self.assertIsNone(transport.notify(gen, {2: b"\x01\x02"}))


if __name__ == "__main__":
    unittest.main()
