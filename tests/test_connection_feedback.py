"""Connection feedback must survive unrelated UI updates and recover on retry."""

import unittest
from unittest.mock import Mock, patch

from infrastructure.bluetooth.controller import BTController
from features.equalizer.protocol import EqResult, EqState
from features.latency.view import LowLatencyModeSettingItem
from features.device.status import DeviceStatusCard
from features.device.connection_panel import ConnectionPanel
from app.ui.shell.settings_card import SettingsCard


class ConnectionFeedbackTests(unittest.TestCase):
    def test_settings_navigation_items_survive_reconnect_without_duplicates(self):
        from features.device.catalog.capabilities import resolve_capabilities
        card = SettingsCard()
        items = list(card._menu.controls)
        caps = resolve_capabilities(device_name="Redmi Buds 6 Play")
        for _ in range(2):
            card.set_capabilities(caps)
            card.update_connection_state("connected")
            self.assertTrue(card._menu_items["auto"].visible)
            card.update_connection_state("failed")
            self.assertFalse(card._menu_items["auto"].visible)
        self.assertEqual(card._menu.controls, items)
        self.assertEqual(len(card._menu.controls), len(card._menu_items))

    def test_home_quick_controls_and_settings_automation_placement(self):
        from features.device.catalog.capabilities import resolve_capabilities
        card = SettingsCard()
        card.set_capabilities(resolve_capabilities(device_name="Redmi Buds 6 Play"))
        card.update_connection_state("connected")
        home_items = [item.content for item in card.connected_controls.controls]
        self.assertEqual(home_items, [card.latency_item, card.equalizer.quick_controls])
        self.assertTrue(card.connection_card.visible)
        self.assertFalse(card.connected_controls.visible)
        token = card.equalizer.begin("read")
        card.equalizer.complete(token, EqResult(True, EqState(profile=0)), (0, 1, 5, 6, 7), "read")
        card.refresh_connection_panel()
        self.assertFalse(card.connection_card.visible)
        self.assertNotIn(card.auto_settings, card.connected_controls.controls)
        self.assertTrue(card._available_sections["auto"])
        self.assertNotIn("eq", card._available_sections)
        self.assertTrue(card.equalizer.quick_controls.visible)
        card.update_connection_state("failed")
        self.assertFalse(card._available_sections["auto"])
        self.assertFalse(card.equalizer.quick_controls.visible)
        self.assertTrue(card.connection_card.visible)

    def test_eq_failure_retries_read_and_ignores_old_connection_result(self):
        from features.device.catalog.capabilities import resolve_capabilities
        card = SettingsCard()
        card.set_capabilities(resolve_capabilities("Redmi Buds 6 Play"))
        card.update_connection_state("connected")
        token = card.equalizer.begin("read")
        card.equalizer.complete(token, EqResult(False, message="Read timed out"), (), "read")
        card.refresh_connection_panel()
        self.assertTrue(card.connection_panel.retry_button.visible)
        self.assertEqual(card.connection_panel.connection_reason.value, "Read timed out")
        def read(operation, **kwargs):
            self.assertEqual(operation, "read")
            card.equalizer.begin(operation)
        card.equalizer._on_action = read
        reconnect = Mock()
        card.retry_connection(reconnect)
        reconnect.assert_not_called()
        self.assertTrue(card.connection_panel.connection_progress.visible)
        self.assertFalse(card.connection_panel.retry_button.visible)
        new_token = card.equalizer._token
        card.update_connection_state("failed")
        card.equalizer.complete(new_token, EqResult(True, EqState(profile=0)), (0,), "read")
        card.refresh_connection_panel()
        self.assertFalse(card.connected_controls.visible)
        self.assertEqual(card.connection_card.height, 292)

    def test_listener_publishes_retry_countdown_and_final_failure(self):
        from app.i18n import t
        controller, feedback = self.make_controller()
        controller.reconnect = Mock(return_value=False)
        controller._max_reconnect_attempts = 2
        def sleep(_):
            if controller._reconnect_paused:
                controller._running = False
        with patch("infrastructure.bluetooth.link.session.time.sleep", side_effect=sleep):
            controller.listen()
        retries = [call.args for call in feedback.call_args_list if call.args[0] == "retrying"]
        self.assertEqual(len(retries), 5)
        self.assertEqual(retries[0][1], t("connection.retrying", attempts=1, maximum=2, delay=5))
        self.assertEqual(retries[-1][1], t("connection.retrying", attempts=1, maximum=2, delay=1))
        feedback.assert_called_with("failed", t("connection.retry_limit"))

    def test_latency_state_survives_detached_selector_and_reconnect(self):
        from features.device.catalog.capabilities import resolve_capabilities
        card = SettingsCard()
        caps = resolve_capabilities(device_name='Redmi Buds 6 Play')
        card.set_capabilities(caps)
        self.assertNotIn(card.latency_card, card.connected_controls.controls)
        with patch.object(card.latency_item, 'update') as update:
            card.set_latency_mode('auto')
            update.assert_not_called()
        self.assertEqual(card.latency_item.value, 'auto')
        card.update_connection_state('connected')
        self.assertIn(card.latency_card, card.connected_controls.controls)
        self.assertEqual(card.latency_item.value, 'auto')
        card.update_connection_state('failed')
        card.set_latency_mode('on')
        card.update_connection_state('connected')
        self.assertEqual(card.latency_item.value, 'on')

    def test_controls_only_appear_after_connection_and_survive_reconnect(self):
        card = SettingsCard(latency_item=LowLatencyModeSettingItem(value="auto"))
        self.assertTrue(card.connection_panel.visible)
        self.assertTrue(card.connection_panel.connection_progress.visible)
        self.assertFalse(card.connected_controls.visible)
        card.update_connection_state("connected")
        self.assertFalse(card.connection_panel.visible)
        self.assertTrue(card.connected_controls.visible)
        card.update_connection_state("failed", "Connection lost")
        self.assertFalse(card.connected_controls.visible)
        self.assertTrue(card.connection_panel.visible)
        self.assertTrue(card.connection_panel.retry_button.visible)
        card.update_connection_state("connecting")
        self.assertFalse(card.connected_controls.visible)
        self.assertTrue(card.connection_panel.connection_progress.visible)
        card.update_connection_state("connected")
        self.assertTrue(card.connected_controls.visible)
        self.assertEqual(card.latency_item.value, "auto")

    def make_controller(self):
        feedback = Mock()
        controller = BTController(connection_state_callback=feedback)
        controller._connection = Mock(connected=False)
        controller.on_connect_setup = Mock()
        return controller, feedback

    def test_missing_device_reports_actionable_failure_after_connecting(self):
        controller, feedback = self.make_controller()
        with patch("infrastructure.bluetooth.link.session.BluetoothDiscovery.get_connected_devices", return_value=()):
            self.assertFalse(controller.connect())
        self.assertEqual(feedback.call_args_list[0].args, ("connecting", ""))
        state, reason = feedback.call_args.args
        self.assertEqual(state, "failed")
        self.assertIn("No connected Bluetooth device found", reason)
        controller._connection.connect.assert_not_called()

    def test_socket_timeout_keeps_reason_and_success_clears_it(self):
        controller, feedback = self.make_controller()
        controller._bd_addr = "AA:BB:CC:DD:EE:FF"
        controller._connection.connect.side_effect = TimeoutError("timed out")
        with patch("infrastructure.bluetooth.link.session.BluetoothDiscovery.connection_state",
                   return_value={"state": "unknown"}):
            self.assertFalse(controller.connect())
            self.assertEqual(feedback.call_args.args[0], "failed")
            self.assertIn("connection timed out", feedback.call_args.args[1])
            self.assertIn("timed out", feedback.call_args.args[1])
            controller._connection.connect.side_effect = None
            self.assertTrue(controller.connect())
        feedback.assert_called_with("connected", "")

    def test_discovery_exception_reports_failure(self):
        controller, feedback = self.make_controller()
        with patch("infrastructure.bluetooth.link.session.BluetoothDiscovery.get_connected_devices", side_effect=PermissionError("denied")):
            self.assertFalse(controller.connect())
        self.assertIn("access was denied", feedback.call_args.args[1])

    def test_queued_retry_does_not_disconnect_new_connection(self):
        controller, feedback = self.make_controller()
        controller._connection.connected = True
        self.assertTrue(controller.reconnect(force_rediscovery=True))
        controller._connection.disconnect.assert_not_called()

    def test_failure_survives_status_and_battery_then_retry_resets_controls(self):
        card = ConnectionPanel()
        summary = DeviceStatusCard()
        summary.update_connection_state("failed", "Test failure")
        card.update_connection_state("failed", "Test failure")
        summary.update_status("Other status")
        summary.update_battery(60, 70, 80)
        from app.i18n import t
        self.assertEqual(summary.status_bar.value, t("device_status.error"))
        self.assertEqual(summary.status_dot.bgcolor, "orange")
        for state, label, color in (("connecting", "connecting", "amber"),
                                    ("connected", "connected", "green"),
                                    ("disconnected", "disconnected", "grey")):
            summary.update_connection_state(state)
            self.assertEqual(summary.status_bar.value, t("device_status." + label))
            self.assertEqual(summary.status_dot.bgcolor, color)
        self.assertEqual(card.connection_reason.value, "Test failure")
        self.assertTrue(card.retry_button.visible)
        card.update_connection_state("connecting")
        self.assertTrue(card.connection_progress.visible)
        self.assertFalse(card.retry_button.visible)
        self.assertTrue(card.connection_reason.visible)
        card.update_connection_state("connected")
        self.assertFalse(card.connection_progress.visible)
        self.assertFalse(card.retry_button.visible)
        self.assertEqual(card.connection_reason.value, "")


if __name__ == "__main__":
    unittest.main()
