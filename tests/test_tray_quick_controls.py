"""Tray presentation and open-request regressions without a desktop or device."""

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import flet as ft
import msgpack
from flet.controls.base_control import BaseControl
from flet.messaging.protocol import configure_encode_object_for_msgpack

from app.events.tray_device import TrayDeviceEvents
from app.i18n import LANGUAGES, get_language, set_language, t
from app.ui.constants import TRAY_PANEL_HEIGHT
from app.ui.tray_quick_controls import TrayQuickControls
from infrastructure.desktop.tray_window import TrayWindow


class QuickControlTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.action = Mock()
        self.panel = TrayQuickControls(on_action=self.action, on_open=Mock(), on_quit=Mock())
        self.state = {
            "session": 42, "connected": True, "battery": (0, 195, 255),
            "noise": {"modes": (0, 1, 2), "mode": 1, "level": 2,
                      "levels": ((2, "Deep"),), "enabled": True, "can_read": True},
            "eq": {"visible": True, "current": 0, "profiles": (0, 1, 2, 10), "enabled": True},
            "latency_available": True, "latency": {"enabled": None, "mode": "auto"},
        }

    def present(self, **changes):
        return self.panel.present(dict(self.state, **changes), "Device", "")

    def test_battery_refresh_keeps_the_active_menu_and_actions_bind_the_presented_session(self):
        self.present()
        eq_buttons = self.panel._sections["eq"][0].content.controls[0].controls[1].controls[0].controls
        self.assertEqual(len(eq_buttons), 4)
        self.present(battery=(100, 127, 255))
        self.assertIs(self.panel._sections["eq"][0].content.controls[0].controls[1].controls[0].controls[0], eq_buttons[0])
        self.present(session=43)
        eq_buttons[2].on_click(None)
        self.action.assert_called_once_with(dict(session=42, feature="eq", operation="profile", profile=2))
        settings = Mock()
        events = TrayDeviceEvents(tray=Mock(), settings=settings, latency=Mock(),
                                  get_capabilities=Mock(), get_session=lambda: 43,
                                  is_connected=lambda: True, set_single_body=Mock())
        events.on_action(self.action.call_args.args[0])
        settings.equalizer.select_from_tray.assert_not_called()

    def test_catalog_labels_serialize_and_disconnected_panel_has_only_window_actions(self):
        encode = configure_encode_object_for_msgpack(BaseControl)
        for language in LANGUAGES:
            with self.subTest(language=language):
                set_language(language)
                height = self.present()
                self.assertLessEqual(height, TRAY_PANEL_HEIGHT)
                self.assertEqual(self.panel.body.scroll, ft.ScrollMode.AUTO)
                latency_lead = self.panel._sections["latency"][0].content.controls[0].controls[0]
                self.assertIn(t("latency.unknown"), latency_lead.tooltip)
                self.assertTrue(msgpack.packb(self.panel, default=encode))
        self.assertLess(self.present(connected=False), height)
        self.assertFalse(self.panel.body.controls)
        self.assertFalse(self.panel.footer.visible)


class TrayWindowTests(unittest.IsolatedAsyncioTestCase):
    async def test_keyboard_and_blur_dismiss_only_the_panel_and_allow_reopening(self):
        owner = SimpleNamespace(rtl=True)
        page = Mock(window=SimpleNamespace(visible=False, to_front=AsyncMock()))
        win = TrayWindow(owner, Mock, assets_dir="assets", width=368, height=520,
                         render=lambda panel: 300, on_unavailable=Mock())
        win.page, win.panel, win._process = page, Mock(), SimpleNamespace(pid=42)
        win._ready.set()
        with patch("infrastructure.desktop.tray_window.sys.platform", "linux"):
            await win._show(None, win._generation)
            self.assertTrue(page.window.visible and page.rtl)
            await win._key_event(SimpleNamespace(key="Escape"))
            self.assertFalse(page.window.visible)
            await win._show(None, win._generation)
            self.assertTrue(page.window.visible)
            # Blur within the 0.25s post-show grace period is ignored.
            await win._window_event(SimpleNamespace(type=ft.WindowEventType.BLUR))
            self.assertTrue(page.window.visible)
            win._shown_at -= 1.0
            await win._window_event(SimpleNamespace(type=ft.WindowEventType.BLUR))
            self.assertFalse(page.window.visible)
        win._on_unavailable.assert_not_called()

    async def test_open_main_during_registration_cancels_pending_panel(self):
        owner = SimpleNamespace(run_task=lambda fn, *args: asyncio.create_task(fn(*args)))
        win = TrayWindow(owner, Mock, assets_dir="assets", width=368, height=520,
                         render=Mock(), on_unavailable=Mock())
        waiting = asyncio.create_task(win._show(None, win._generation))
        await asyncio.sleep(0)
        win.hide()
        win._ready.set()
        await waiting
        win.render.assert_not_called()
        win._on_unavailable.assert_not_called()

    async def test_failed_registration_restores_main_and_small_linux_area_keeps_body_bounded(self):
        win = TrayWindow(Mock(), Mock, assets_dir="assets", width=368, height=520,
                         render=Mock(), on_unavailable=Mock())
        win._ready.set()
        with self.assertLogs("infrastructure.desktop.tray_window", level="ERROR"):
            await win._show(None, win._generation)
        win._on_unavailable.assert_called_once_with()
        win._work_area = (320, 400)
        window = ft.Window()
        win._set_size(window)
        self.assertLessEqual(window.width, 320)
        self.assertLessEqual(window.height, 400)
