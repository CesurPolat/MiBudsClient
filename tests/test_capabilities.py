"""Model metadata must never grant an unimplemented device protocol."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from features.device.catalog.capabilities import (
    DeviceCapabilities, FUNCTIONS, resolve_capabilities,
)
from features.device.catalog.device_catalog import get_device_models_by_name
from infrastructure.bluetooth.controller import BTController
from features.equalizer.protocol import EqResult, EqState
from features.equalizer.transport import EqTransport
from app.ui.shell.settings_card import SettingsCard
from app.ui.system_tray import SystemTray
from features.latency.controller import LatencyController
from features.device.catalog_sync import CatalogSync


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.play = get_device_models_by_name("Redmi Buds 6 Play")[0]

    def resolve(self, models, name="Redmi Buds 6 Play"):
        return resolve_capabilities(name, SimpleNamespace(models=models))

    def with_effects(self, effects):
        model = deepcopy(self.play)
        for func in model["func_list"]:
            if func["func_id"] == 2016:
                func["extra_data"] = json.dumps({"sound_effect": {"effects": effects}})
        return model

    def test_registry_and_all_bundled_models(self):
        self.assertNotIn(1001, FUNCTIONS)
        self.assertEqual(FUNCTIONS[4018], "FUNC_ONCE_MFB")
        # Independent contract: adding a metadata-only function must not grant
        # controls simply because it was added to the production registry.
        implemented = {
            "eq": {2006, 2016},
            "gestures": {4006, 4001, 4002, 4003, 4004, 4005, 4011, 4012, 4013, 4014, 4018},
            "latency": {3011}, "noise": {1002, 1003, 1004, 1005, 1006, 1007},
            "spatial": {2001, 2002, 2003, 2004, 2005, 2007, 2009, 2020},
        }
        from features.device.catalog.device_catalog import _APP_CATALOG
        for model in _APP_CATALOG["result"]["tw_product_list"]:
            caps = self.resolve([model], model["name"])
            self.assertEqual(caps.model, model["model"])
            self.assertEqual(caps.functions, frozenset(f["func_id"] for f in model["func_list"]))
            expected = {"battery"} | {feature for feature, ids in implemented.items()
                                        if caps.functions.intersection(ids)}
            if 10 in caps.catalog_effects:
                expected.add("custom_eq")
            self.assertEqual(caps.available, expected)
            self.assertEqual(caps.supports("custom_eq"), 10 in caps.catalog_effects)

    def test_catalog_effects_enable_only_each_models_profiles(self):
        expected = {
            "Redmi Buds 4 Pro": (0, 6, 5, 1), "Redmi Buds 4": (),
            "Xiaomi Buds 3": (), "Xiaomi Buds 3T Pro": (),
            "Xiaomi Buds 4 Pro": (0, 6, 5, 1, 11, 12),
            "Xiaomi Buds 3 Star Wars": (), "Redmi Buds 4 Active": (),
            "Redmi Buds 5": (0, 6, 5, 1), "Xiaomi Buds 5": (0, 1, 6, 13, 11, 10),
            "Redmi Buds 5 Pro": (0, 6, 5, 1, 10),
            "Redmi Buds 6 Active": (0, 6, 5, 1, 7),
            "Redmi Buds 6 Lite": (0, 6, 5, 1, 10),
            "Xiaomi OpenWear Stereo": (0, 6, 1), "Redmi Buds 6 Play": (0, 6, 5, 1, 7),
            "Redmi Buds 6": (0, 6, 5, 1),
            "Xiaomi Buds 5 Pro Wi-Fi": (14, 15, 13, 6, 1, 12, 10),
            "Xiaomi Buds 5 Pro": (14, 15, 13, 6, 1, 12, 10),
            "Redmi Buds 6 Pro": (0, 5, 6, 1, 10), "REDMI Buds 8 Pro": (0, 5, 6, 1, 10),
            "REDMI Buds 8 Active": (21, 5, 1, 6, 7, 10),
            "Xiaomi OpenWear Stereo Pro": (21, 14, 15, 1, 6),
            "Xiaomi Buds 6": (21, 14, 15, 13, 1, 6, 10),
            "REDMI Headphones Neo": (21, 5, 6, 1, 10),
            "REDMI Buds 8 Lite": (21, 5, 1, 6, 7, 10),
            "REDMI Buds 8": (21, 5, 1, 6, 7, 10),
        }
        for name, effects in expected.items():
            with self.subTest(name=name):
                caps = self.resolve(get_device_models_by_name(name), name)
                self.assertEqual(caps.catalog_effects, effects)
                self.assertEqual(caps.profiles, effects)
                self.assertEqual(caps.supports("eq"), bool(effects))
                self.assertEqual(caps.supports("custom_eq"), 10 in effects)

    def test_controller_limits_profile_writes_to_selected_model(self):
        controller = BTController()
        controller._connection.connected = True
        controller._device_name = "Xiaomi Buds 5 Pro"
        controller._equalizer.apply = Mock(return_value=EqResult(True))
        self.assertTrue(controller.apply_eq("profile", profile=14).success)
        self.assertTrue(controller.apply_eq("profile", profile=10).success)
        controller._equalizer.apply.reset_mock()
        for profile in (0, 5, 7, 21, True, 14.0):
            with self.subTest(profile=profile):
                self.assertFalse(controller.apply_eq("profile", profile=profile).success)
        controller._equalizer.apply.assert_not_called()

    def test_identity_candidates_are_not_merged(self):
        other = get_device_models_by_name("REDMI Headphones Neo")[0]
        self.assertEqual(self.resolve([other, self.play]).model, self.play["model"])
        self.assertFalse(self.resolve([other, self.play], "renamed").available)
        self.assertEqual(self.resolve([other], "renamed").model, other["model"])
        self.assertFalse(self.resolve([]).available)

    def test_metadata_limits_and_custom_eq(self):
        caps = self.resolve([self.with_effects([0, 10, 999, True, 0])])
        self.assertEqual(caps.profiles, (0, 10))
        self.assertTrue(caps.supports("custom_eq"))
        self.assertFalse(self.resolve([self.play]).supports("custom_eq"))
        model = self.with_effects([])
        for func in model["func_list"]:
            if func["func_id"] in (2016, 4001, 4002, 4003, 4006, 3011):
                func["extra_data"] = "broken JSON"
        caps = self.resolve([model])
        self.assertTrue(caps.supports("eq"))
        self.assertEqual(caps.profiles, ())
        self.assertTrue(caps.supports("gestures"))
        self.assertEqual(caps.gestures, {})
        self.assertTrue(caps.supports("latency"))

    def test_new_catalog_model_uses_implemented_functions(self):
        model = deepcopy(self.play)
        model["model"] = "new.model"
        self.assertEqual(self.resolve([model]).available, self.resolve([self.play]).available)

    def test_ui_filters_sections_and_rejects_old_completion(self):
        card = SettingsCard()
        card.set_capabilities(self.resolve([self.play]))
        card.update_connection_state("connected")
        self.assertTrue(card._available_sections["gestures"])
        self.assertNotIn("eq", card._available_sections)
        self.assertTrue(card.equalizer.quick_controls.visible)
        self.assertFalse(card.equalizer.custom_supported)
        token = card.equalizer.begin("read")
        card.set_capabilities(resolve_capabilities("Redmi Buds 4"))
        card.equalizer.complete(token, EqResult(True, EqState(0), "old"), (0,), "read")
        self.assertIsNone(card.equalizer._state)
        self.assertFalse(card.gestures.visible)
        self.assertFalse(card.equalizer.visible)
        self.assertEqual(card.connected_controls.controls, [card.noise_card, card.equalizer_card])
        self.assertEqual(card.equalizer.source, "software")
        self.assertTrue(card.noise.quick_mode.disabled)
        self.assertNotIn("noise", card._available_sections)
        self.assertEqual(card._selected_section, "general")
        card.update_connection_state("failed")
        self.assertFalse(card.connected_controls.visible)

    def test_controller_rejects_unsupported_commands(self):
        controller = BTController()
        controller._connection.connected = True
        controller._device_name = "Redmi Buds 4"
        controller._connection.send = Mock()
        self.assertFalse(controller.send_command()[0])
        self.assertTrue(controller.request_battery()[0])
        controller._connection.send.reset_mock()
        self.assertFalse(controller.request_eq_settings().success)
        controller._connection.send.assert_not_called()
        with patch.object(controller, "request_battery") as battery, patch(
            "infrastructure.bluetooth.commands.time.sleep",
        ):
            controller.on_connect_setup()
        battery.assert_called_once_with(user_initiated=False)
        controller._connection.send.assert_not_called()

    def test_play_cannot_write_custom_eq_without_effect_10(self):
        controller = BTController()
        controller._connection.connected = True
        controller._device_name = "Redmi Buds 6 Play"
        controller._equalizer.apply = Mock()
        self.assertFalse(controller.apply_eq("save").success)
        controller._equalizer.apply.assert_not_called()

    def test_catalog_capabilities_refresh_without_image_change(self):
        client, publish = Mock(), Mock()
        client.load_last_device_image.return_value = ("", "")
        client.cache_image.return_value = ""
        sync = CatalogSync(publish=publish, get_identity=lambda: None,
                           get_device_name=lambda: "Redmi Buds 6 Play",
                           app_version="v1.0.0", client=client)
        before = self.resolve([self.play])
        after = self.resolve([self.with_effects([0, 10])])
        with patch("features.device.catalog_sync.resolve_capabilities", side_effect=[before, after]):
            sync._publish_device()
            sync._publish_device()
        types = [call.args[0] for call in publish.call_args_list]
        self.assertEqual(types.count("capabilities_changed"), 2)
        self.assertEqual(types.count("catalog_device"), 1)

    def test_no_custom_config_query_for_presets_only(self):
        transport = EqTransport(SimpleNamespace(generation=0, transaction=Mock()))
        transport.channel.transaction.return_value.__enter__ = Mock()
        transport.channel.transaction.return_value.__exit__ = Mock(return_value=False)
        transport._exchange = Mock(return_value=bytes.fromhex("03000700"))
        self.assertTrue(transport.read(custom=False).success)
        self.assertEqual(transport._exchange.call_count, 1)
        self.assertEqual(transport._exchange.call_args.args[2], 7)

    def test_tray_and_automatic_mode_cannot_send(self):
        callback = Mock()
        tray = SystemTray(Mock(), Mock(), callback, latency_available=lambda: False)
        tray._on_mode_select("on")
        callback.assert_not_called()
        device = SimpleNamespace(capabilities=DeviceCapabilities(), latency_state=None, session_ready=False, send_command=Mock())
        with patch("features.latency.controller.get_low_latency_mode", return_value="off"):
            latency = LatencyController(Mock(), lambda: device, lambda: None, Mock(), Mock())
        self.assertFalse(latency.set_effective_latency_state(True))
        latency.apply_monitor_latency_policy(True, "game.exe")
        latency.state["effective_low_latency"] = True
        latency.set_device_capabilities(DeviceCapabilities())
        self.assertIsNone(latency.state["effective_low_latency"])
        device.send_command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
