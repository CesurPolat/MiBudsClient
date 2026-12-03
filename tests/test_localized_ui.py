from features.device.catalog.capabilities import resolve_capabilities
"""Live language changes preserve controls, pending requests, and user input."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import flet as ft
import msgpack
from flet.controls.base_control import BaseControl
from flet.messaging.protocol import configure_encode_object_for_msgpack

from features.gestures.protocol import GestureResult
from features.gestures.view import GestureSettings
from pubsub_fakes import subscribe_test_ui
from app.ui.shell.layout import AppLayout
from app.ui.shell.settings_card import SettingsCard
from features.device.status import DeviceStatusCard
from features.updates.view import show_update_notification
from app.ui.localization import refresh_translations
from app.ui.system_tray import SystemTray
from app.i18n import LANGUAGES, get_language, message, set_language, t


class LocalizedUITests(unittest.TestCase):
    def setUp(self):
        set_language("en")
        self.preference_patch = patch("features.settings.view.get_language_preference", return_value="system")
        self.preference_patch.start()
        self.addCleanup(self.preference_patch.stop)
        self.addCleanup(set_language, "en")
        self.assign = Mock()
        self.refresh = Mock()
        self.settings = SettingsCard(
            gestures=GestureSettings(on_refresh=self.refresh, on_assignment=self.assign),
        )
        self.settings.set_capabilities(resolve_capabilities("Redmi Buds 6 Play"))
        self.device = DeviceStatusCard()
        self.layout = AppLayout(self.device, self.settings, Mock())
        self.page = SimpleNamespace(controls=[self.layout], overlay=[], update=Mock(), pubsub=Mock())
        self.tray = Mock()
        self.deliver = subscribe_test_ui(
            page=self.page, device_status_card=self.device, settings_card=self.settings,
            window_manager=Mock(), latency=Mock(), tray=self.tray, debug_console=Mock(),
            on_window_show=Mock(),
        )

    def switch(self, language):
        with patch("app.events.application.set_language_preference") as save:
            self.deliver("language", language=language)
        save.assert_called_once_with(language)

    def test_change_preserves_navigation_user_input_and_pending_gesture(self):
        self.layout.show_settings(True)
        self.settings.update_connection_state("connected")
        self.settings.auto_settings._field.value = "my-game.exe"
        self.settings.auto_settings.expanded = True
        self.settings.startup_switch.value = True
        panel = self.settings.gestures
        panel._opened = True
        panel.body.visible = True
        token = panel.begin(message("gesture.reading"))
        self.device.update_battery(128 + 67, 42, 90)
        controls = (self.layout.settings_content, self.settings.auto_settings._field, panel.body)
        self.switch("tr")
        self.assertEqual(self.layout.navigation_button.content.value, "Geri")
        self.assertEqual(self.settings.startup_item.title.value, "Başlangıçta Çalıştır")
        self.assertEqual(self.device.battery_panel._left._label_text.value, "Sol")
        self.assertEqual(self.device.battery_panel._left._value_text.value, "%67")
        self.assertEqual(panel.status.value, "Hareket ayarları okunuyor...")
        self.assertEqual(panel._token, token)
        self.assertTrue(panel._busy)
        self.assertTrue(panel.body.visible)
        self.assertTrue(self.settings.startup_switch.value)
        self.assertTrue(self.settings.auto_settings.expanded)
        self.assertEqual(self.settings.auto_settings._field.value, "my-game.exe")
        self.assertEqual(controls, (self.layout.settings_content, self.settings.auto_settings._field, panel.body))
        self.refresh.assert_not_called()
        self.assign.assert_not_called()
        self.tray.refresh_menu.assert_called_once_with()
        panel.complete(token, GestureResult(True, {1: (1, 2)}, message("gesture.loaded")), {1: (1, 2)})
        self.assertEqual(panel.status.value, "Hareket ayarları yüklendi.")
        selector = panel.selectors[(1, "left")]
        callback = selector.on_select
        self.switch("zh-CN")
        self.assertEqual(panel.status.value, "触控设置已加载。")
        self.assertEqual(selector.label, "左")
        self.assertEqual(selector.options[0].text, "播放/暂停")
        self.assertIs(selector, panel.selectors[(1, "left")])
        self.assertIs(callback, selector.on_select)
        self.switch("en")
        self.assertEqual(selector.label, "Left")
        self.assertEqual(self.layout.navigation_button.content.value, "Back")

    def test_failure_reason_status_identity_and_open_update_translate_in_place(self):
        reason = message("connection.technical", reason=message("connection.permission"), details="winerror 5")
        self.deliver("connection_state", state="failed", reason=reason)
        self.deliver("status", text=message("connection.retry_limit"), color="red")
        self.deliver("device_identity", text=message("identity.timeout"))
        show_update_notification(self.page, "v9.8.7")
        notice = self.page.overlay[0]
        checkbox = notice.content.controls[1].controls[0]
        checkbox.value = True
        self.switch("tr")
        self.assertEqual(self.settings.connection_panel.connection_label.value, "Bağlanılamadı")
        self.assertIn("Bluetooth erişimi reddedildi", self.settings.connection_panel.connection_reason.value)
        self.assertIn("winerror 5", self.settings.connection_panel.connection_reason.tooltip)
        self.assertTrue(self.settings.connection_panel.retry_button.visible)
        self.assertFalse(self.settings.connected_controls.visible)
        self.assertEqual(self.device.status_bar.value, t("device_status.error"))
        self.assertEqual(self.device.status_dot.bgcolor, "orange")
        self.assertIs(self.page.overlay[0], notice)
        self.assertTrue(notice.open)
        self.assertTrue(checkbox.value)
        self.assertEqual(notice.content.controls[0].value, "Yeni sürüm mevcut: v9.8.7")

    def test_raw_user_data_is_not_translated_and_message_strings_serialize(self):
        self.settings.auto_settings._field.value = "Settings"
        self.device.update_catalog_device("Redmi Buds 6 Play")
        self.switch("zh-CN")
        self.assertEqual(self.settings.auto_settings._field.value, "Settings")
        packed = msgpack.packb(self.layout, default=configure_encode_object_for_msgpack(BaseControl))
        decoded = msgpack.unpackb(packed)
        self.assertIn("设置", repr(decoded))
        self.assertIn("Redmi Buds 6 Play", repr(decoded))

    def test_new_components_use_selected_language_without_refresh(self):
        set_language("zh-CN")
        self.assertEqual(DeviceStatusCard().status_bar.value, t("device_status.disconnected"))
        self.assertEqual(SettingsCard().startup_item.title.value, "开机启动")

    def test_all_languages_refresh_live_and_arabic_switches_layout_direction(self):
        self.layout.show_settings(True)
        self.settings.auto_settings._field.value = "game.exe"
        self.settings.update_connection_state("connected")
        token = self.settings.gestures.begin(message("gesture.reading"))
        selector = self.settings.language_selector
        self.assertEqual({option.key for option in selector.options}, {"system", *LANGUAGES})
        for language in LANGUAGES:
            with self.subTest(language=language):
                self.switch(language)
                self.assertEqual(self.page.rtl, language == "ar")
                self.assertEqual(self.settings.auto_settings._field.value, "game.exe")
                self.assertEqual(self.settings.gestures._token, token)
                self.assertTrue(self.settings.gestures._busy)
                self.assertFalse(self.settings.connected_controls.visible)
                self.assertTrue(self.settings.connection_panel.visible)
                self.assertEqual(self.settings.connection_panel.connection_label.value, t("eq.reading"))
                self.assertIs(self.settings.language_selector, selector)
                self.assertEqual(selector.value, language)
                self.assertEqual(self.layout.navigation_button.content.value, t("nav.back"))
                self.assertEqual(self.settings.gestures.status.value, t("gesture.reading"))
                msgpack.packb(self.layout, default=configure_encode_object_for_msgpack(BaseControl))
        self.assign.assert_not_called()
        self.refresh.assert_not_called()

    def test_invalid_language_events_do_not_save_or_refresh(self):
        with patch("app.events.application.set_language_preference") as save:
            for value in (None, "zz", [], {}):
                self.deliver("language", language=value)
        save.assert_not_called()
        self.tray.refresh_menu.assert_not_called()
        self.assertEqual(get_language(), "en")

    def test_tray_menu_labels_and_notifications_follow_current_language(self):
        from tray_fakes import fake_tray_api
        api = fake_tray_api()
        tray = SystemTray(Mock(), Mock())
        tray._linux_notifications = None
        tray.set_state({"connected": True, "latency_available": True,
                        "latency": {"mode": "off", "enabled": False}})
        labels = []
        def run(setup):
            icon = api.Icon.return_value
            setup(icon)
            labels.append(icon.menu.items[0].text)
            set_language("tr")
            tray.refresh_menu()
            labels.extend(entry.text for entry in icon.menu.items if entry is not api.Menu.SEPARATOR)
            tray.notify(message("tray.connected"), silent=False)
        api.Icon.return_value.run.side_effect = run
        with patch("app.ui.system_tray.pystray", api):
            tray.run()
        self.assertEqual(labels[:2], ["Open", "Aç"])
        self.assertIn("Oyun Modu: Kapalı", labels)
        api.Icon.return_value.notify.assert_called_once_with("Kulaklık bağlandı", "Mi Buds Client")
        self.assertFalse(tray.available)


if __name__ == "__main__":
    unittest.main()
