"""Target-info wire framing and diagnostic response coverage."""

import unittest
from unittest.mock import Mock

from infrastructure.bluetooth.controller import BTController
from infrastructure.bluetooth.rcsp import RcspStreamParser, build_identity_request, parse_identity_fields, decode_version


class TargetInfoTests(unittest.TestCase):
    def query(self, fields, status=0, fragmented=False):
        controller = BTController()
        controller._ensure_connected = Mock(return_value=True)
        sent = []
        parser = RcspStreamParser()

        def feed(data):
            controller._identity.feed_packets(parser.feed(data), address=None, device_name="")

        def respond(command):
            sent.append(command)
            payload = bytes([status, command[7]]) + fields
            frame = bytes.fromhex("fe dc ba 00 02") + len(payload).to_bytes(2, "big") + payload + b"\xef"
            # A stale response and a command echo must not finish the request.
            feed(command)
            stale = bytearray(frame)
            stale[8] = (command[7] - 1) & 255
            feed(bytes(stale))
            if fragmented:
                for byte in frame:
                    feed(bytes([byte]))
            else:
                feed(frame)

        controller._connection.send = respond
        results = [controller.request_device_identity(timeout=0.1) for _ in range(2)]
        self.assertNotEqual(sent[0][7], sent[1][7])
        return results

    def test_firmware_tlv_decodes_first_two_bytes_and_preserves_identity(self):
        identity = parse_identity_fields(bytes.fromhex("05 01 20 22 20 22 05 03 27 17 50 9B"))
        self.assertEqual((identity.vid, identity.pid, identity.firmware_version), (0x2717, 0x509b, "2.0.2.2"))
        self.assertIsNone(parse_identity_fields(bytes.fromhex("02 01 20 05 03 27 17 50 9B")).firmware_version)
        self.assertIsNone(parse_identity_fields(bytes.fromhex("05 01 20 22 20")))
        with self.assertRaises(ValueError):
            decode_version(b"\x20")

    def test_exact_read_only_request(self):
        self.assertEqual(build_identity_request(1), bytes.fromhex("FE DC BA C4 02 00 05 01 FF FF FF FF EF"))

    def test_fragmented_response_preserves_entire_frame(self):
        for success, text in self.query(bytes.fromhex("05 03 27 17 50 9B"), fragmented=True):
            self.assertTrue(success)
            self.assertIn("05 03 27 17 50 9B EF", text)
            self.assertIn("RX: FE DC BA 00 02 00 08 00", text)

    def test_unknown_fields_and_rejection_still_expose_hex(self):
        for fields, status in [(bytes.fromhex("02 99 01"), 0), (b"", 3)]:
            for success, text in self.query(fields, status):
                self.assertFalse(success)
                self.assertIn("RX: FE DC BA 00 02", text)
                self.assertTrue(text.endswith(" EF"))
