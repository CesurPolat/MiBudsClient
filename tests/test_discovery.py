"""Both discovery backends must select only connected catalog models."""

import json
import unittest
from unittest.mock import patch

from infrastructure.bluetooth.discovery import BluetoothDiscovery
from features.device.catalog.device_catalog import _load_app_catalog, install_catalog


class DiscoveryTests(unittest.TestCase):
    def test_windows_skips_other_connected_devices(self):
        data = [
            {"Name": "Bluetooth Keyboard", "Address": "112233445566"},
            {"Name": "Redmi Buds 6", "Address": "112233445577"},
            {"Name": "Redmi Buds 6 Play", "Address": "AABBCCDDEEFF"},
        ]
        device = BluetoothDiscovery._parse_output_win(json.dumps(data))
        self.assertEqual(device.name, "Redmi Buds 6")
        self.assertEqual(device.address, "11:22:33:44:55:77")

    def test_windows_requires_matching_name_and_address(self):
        for data in (
            {"Name": "Keyboard", "Address": "112233445566"},
            {"Name": "Redmi Buds 6 Play", "Address": ""}, [], None,
        ):
            with self.subTest(data=data):
                self.assertIsNone(BluetoothDiscovery._parse_output_win(json.dumps(data)))

    def test_name_matching_tolerates_case_and_outer_whitespace_only(self):
        self.assertTrue(BluetoothDiscovery._is_supported_device(" redmi buds 6 PLAY "))
        self.assertTrue(BluetoothDiscovery._is_supported_device("Redmi Buds 6"))
        for name in ("Redmi Buds 6 Play Pro", "My Redmi Buds 6 Play", None):
            self.assertFalse(BluetoothDiscovery._is_supported_device(name))

    def test_catalog_updates_change_discovery_without_legacy_name_fallback(self):
        self.addCleanup(install_catalog, _load_app_catalog())
        install_catalog({"code": 0, "result": {"tw_product_list": [{
            "name": "New catalog earbuds", "model": "test.new", "vid": "2717", "pid": "abcd",
        }]}})
        self.assertTrue(BluetoothDiscovery._is_supported_device(" NEW CATALOG EARBUDS "))
        self.assertFalse(BluetoothDiscovery._is_supported_device("Redmi Buds 6 Play"))
        self.assertFalse(BluetoothDiscovery._is_supported_device("New catalog earbuds Pro"))

    def test_linux_skips_other_models_before_querying_connection(self):
        devices = "Device 11:22:33:44:55:66 Keyboard\nDevice AA:BB:CC:DD:EE:FF Redmi Buds 6\n"
        with patch("infrastructure.bluetooth.discovery.subprocess.check_output", side_effect=[devices, "Connected: yes"]) as run:
            device = BluetoothDiscovery._get_connected_device_linux()
        self.assertEqual(device.address, "AA:BB:CC:DD:EE:FF")
        self.assertEqual(run.call_args.args[0], ["bluetoothctl", "info", "AA:BB:CC:DD:EE:FF"])
        self.assertEqual(run.call_count, 2)

    def test_linux_does_not_select_disconnected_target(self):
        with patch("infrastructure.bluetooth.discovery.subprocess.check_output", side_effect=[
            "Device AA:BB:CC:DD:EE:FF Redmi Buds 6 Play", "Connected: no",
        ]):
            self.assertIsNone(BluetoothDiscovery._get_connected_device_linux())

    def test_windows_native_discovery_treats_winerror_6_and_1167_as_empty(self):
        from infrastructure.bluetooth.link import windows_discovery

        for code in (6, 259, 1167):
            with self.subTest(winerror=code):
                fake_api = unittest.mock.Mock()
                fake_api.BluetoothFindFirstDevice.return_value = 0
                with patch("infrastructure.bluetooth.link.windows_discovery.ctypes.WinDLL", return_value=fake_api), \
                     patch("infrastructure.bluetooth.link.windows_discovery.ctypes.set_last_error"), \
                     patch("infrastructure.bluetooth.link.windows_discovery.ctypes.get_last_error", return_value=code):
                    self.assertEqual(windows_discovery.get_connected_devices(), ())

    def test_windows_connection_state_falls_back_to_pnp_on_winerror_126(self):
        pnp_json = json.dumps([{"Name": "Redmi Buds 6 Play", "Address": "AABBCCDDEEFF"}])
        with patch("infrastructure.bluetooth.link.discovery.sys.platform", "win32"), \
             patch("infrastructure.bluetooth.link.windows_discovery.get_connected_devices",
                   side_effect=OSError("[WinError 126] The specified module could not be found")), \
             patch.object(BluetoothDiscovery, "_run_discovery_script_win", return_value=pnp_json):
            self.assertEqual(
                BluetoothDiscovery.connection_state("AA:BB:CC:DD:EE:FF"),
                {"state": "connected", "source": "windows_pnp"},
            )
            self.assertEqual(
                BluetoothDiscovery.connection_state("11:22:33:44:55:66"),
                {"state": "disconnected", "source": "windows_pnp"},
            )

    def test_session_short_circuits_without_sdp_or_error_report_when_disconnected(self):
        from infrastructure.bluetooth.controller import BTController

        report = unittest.mock.Mock()
        feedback = unittest.mock.Mock()
        controller = BTController(connection_state_callback=feedback, error_callback=report)
        controller._bd_addr = "AA:BB:CC:DD:EE:FF"
        controller._connection = unittest.mock.Mock(connected=False)
        with patch("infrastructure.bluetooth.link.session.BluetoothDiscovery.connection_state",
                   return_value={"state": "disconnected", "source": "windows_native"}):
            self.assertFalse(controller.connect())
        controller._connection.connect.assert_not_called()
        report.assert_not_called()
        self.assertEqual(feedback.call_args.args[0], "failed")
