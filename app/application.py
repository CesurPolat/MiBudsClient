"""Compose the Flet window, device features, and background services."""

import sys
import threading

import flet as ft

from app.events.subscriptions import subscribe_ui_events
from app.events.topics import PubSubTopic
from app.i18n import is_rtl, set_language
from app.preferences import get_language_preference, get_selected_bluetooth_address
from app.shutdown import ApplicationShutdown
from app.single_instance import start_instance_listener
from app.ui.constants import APP_TITLE, APP_VERSION, COLOR_BG, PAGE_PADDING
from app.ui.page_updates import refresh_page
from app.ui.shell.layout import AppLayout
from app.ui.shell.settings_card import create_settings_card
from app.ui.system_tray import SystemTray
from app.ui.flet_system_tray import FletSystemTray
from app.ui.window_manager import WindowManager
from features.battery.history import BatteryHistoryStore
from features.battery.idle_disconnect import IdleDisconnectMonitor
from features.device.catalog_sync import CatalogSync
from features.device.controller import DeviceConnection
from features.device.status import DeviceStatusCard
from features.diagnostics.debug_console import DebugConsoleManager
from features.diagnostics.debug_view import DebugConsoleDialog
from features.diagnostics.error_report_view import ErrorReportDialog, ErrorReportEvents
from features.diagnostics.error_reports import ErrorReportManager, ReportQueue, guard_ui_callbacks
from features.latency import LatencyController
from features.latency.game_monitor import FullscreenGameMonitor
from features.updates.updater import start_update_check
from infrastructure.audio.software_eq import SoftwareEqEngine
from infrastructure.bluetooth import BTController

application_shutdown = ApplicationShutdown()

# Temporary manual QA switch: show the report form on every application launch.
SHOW_STARTUP_TEST_ERROR = False

# Linux uses the original native menu; other platforms use the Flet panel.
USE_FLET_TRAY = not sys.platform.startswith("linux")

async def main(page: ft.Page):
    """Main application entry point."""
    set_language(get_language_preference())
    page.rtl = is_rtl()

    ui_lock = threading.RLock()
    sync_tray = None

    def publish(topic: PubSubTopic, /, **message):
        if not application_shutdown.started.is_set():
            page.pubsub.send_all_on_topic(topic.value, message)

    def update_ui(*, sync_tray_state: bool = True, refresh_i18n: bool = False, fit_content: bool = False):
        with ui_lock:
            if application_shutdown.started.is_set():
                return
            refresh_page(
                page,
                window_mgr,
                sync_tray=sync_tray if sync_tray_state else None,
                refresh_i18n=refresh_i18n,
                fit_content=fit_content,
            )

    debug_console = DebugConsoleManager(publish=publish)
    debug_console.install()
    
    # ─────────────────────────────────────────────────────────────────────────
    # Page Configuration
    # ─────────────────────────────────────────────────────────────────────────
    page.title = APP_TITLE
    page.bgcolor = COLOR_BG
    page.padding = PAGE_PADDING
    page.theme = ft.Theme(surfaces=ft.ThemeSurfaces.TONAL)
    page.dark_theme = ft.Theme(surfaces=ft.ThemeSurfaces.TONAL)
    
    # Newer Flet API properties
    page.window.icon = "icon.ico" if page.platform == ft.PagePlatform.WINDOWS else "icon.png"  # Path relative to assets_dir
    
    page.scroll = "auto"
    page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
    window_mgr = WindowManager(page, auto_resize=True, on_shutdown=application_shutdown.stop)
    update_ui()

    # ─────────────────────────────────────────────────────────────────────────
    # Initialize Managers
    # ─────────────────────────────────────────────────────────────────────────
    
    controller: BTController | None = None
    report_queue = ReportQueue(
        notify=lambda state: publish(PubSubTopic.ERROR_REPORT_STATUS, state=state),
        on_report_status=lambda status: publish(PubSubTopic.CONNECTION_REPORT_STATUS, **status),
    )
    reports = ErrorReportManager(
        publish=publish, app_version=APP_VERSION,
        get_device=lambda: (getattr(controller, 'diagnostic_identity', None) or {}).get('device_name', ''),
        auto_submit=report_queue.enqueue,
        get_identity=lambda: getattr(controller, 'diagnostic_identity', None),
    )
    application_shutdown.register("F12 listener", debug_console.stop_f12_hotkey_listener)
    application_shutdown.register("error reports", report_queue.stop)
    report_dialog = ErrorReportDialog(page, report_queue, ui_lock=ui_lock)
    debug_console.on_exception = reports.capture
    page.on_error = lambda e: reports.capture(RuntimeError(str(getattr(e, 'data', '') or 'Flet error').splitlines()[0]), 'ui')

    tray: SystemTray | None = None

    latency = LatencyController(
        publish=publish,
        get_controller=lambda: controller,
        get_tray=lambda: tray,
        on_rules_change=lambda *args: settings_card.set_low_latency_rules(*args),
        on_ui_update=update_ui,
    )
    application_shutdown.register("latency watcher", latency.stop)

    def tray_exit_request() -> None:
        publish(PubSubTopic.APP, action="close")

    tray_class = FletSystemTray if USE_FLET_TRAY else SystemTray
    tray = tray_class(
        **({"page": page, "on_error": page.on_error} if USE_FLET_TRAY else {}),
        on_show=window_mgr.show,
        on_exit=tray_exit_request,
        on_latency_mode_select=latency.select_latency_mode_from_tray,
        get_latency_mode=lambda: latency.state["selected_mode"],
        latency_available=lambda: controller is not None and controller.capabilities.supports("latency"),
        on_device_action=lambda request: publish(PubSubTopic.TRAY_DEVICE_ACTION, **request),
    )
    window_mgr.tray_available = lambda: tray.available
    application_shutdown.register("system tray", tray.stop)

    # ─────────────────────────────────────────────────────────────────────────
    # Create UI Components
    # ─────────────────────────────────────────────────────────────────────────
    device_status_card = DeviceStatusCard()

    # ─────────────────────────────────────────────────────────────────────────
    # Controller Callbacks
    # ─────────────────────────────────────────────────────────────────────────
    device_connection = DeviceConnection(
        publish=publish,
        get_controller=lambda: controller,
    )
    application_shutdown.register("device requests", device_connection.stop)

    page.on_keyboard_event = debug_console.handle_keyboard_event
    if page.platform == ft.PagePlatform.LINUX:
        debug_dialog = DebugConsoleDialog(page, debug_console, ui_lock=ui_lock)
        debug_console.set_ui_console(debug_dialog.toggle)
        application_shutdown.register("debug console", debug_dialog.stop)
    catalog_sync = CatalogSync(
        publish=publish,
        get_identity=lambda: controller.device_identity if controller is not None else None,
        get_device_name=lambda: controller.device_name if controller is not None else "",
        get_session=lambda: controller.eq_session if controller is not None else None,
        app_version=APP_VERSION,
    )
    application_shutdown.register("catalog sync", catalog_sync.stop)
    cached_name, cached_image = catalog_sync.cached_device
    tray.set_device(cached_name, cached_image)
    if cached_image:
        device_status_card.update_catalog_device(cached_name, cached_image)

    # ─────────────────────────────────────────────────────────────────────────
    # Initialize Bluetooth Controller
    # ─────────────────────────────────────────────────────────────────────────
    def on_connection_event(event):
        publish(PubSubTopic.CONNECTION_EVENT, event=event)
        catalog_sync.identity_changed(None)
        if event == "connected" and controller is not None:
            threading.Thread(target=controller.request_device_identity, kwargs={"reconnect": False}, daemon=True).start()

    def on_identity(identity):
        catalog_sync.identity_changed(identity)
        publish(PubSubTopic.FIRMWARE_INFO, identity=identity)

    controller = BTController(
        error_callback=reports.capture,
        identity_callback=on_identity,
        connection_state_callback=lambda state, reason: publish(
            PubSubTopic.CONNECTION_STATE, state=state, reason=reason,
        ),
        status_callback=device_connection.update_status,
        battery_callback=device_connection.update_battery,
        check_battery_callback=device_connection.request_battery_delayed,
        connection_event_callback=on_connection_event,
    )
    
    controller.config_callback = lambda session, records, eq, gestures=None: publish(
        PubSubTopic.CONFIG_NOTIFICATION, session=session, records=records, eq=eq, gestures=gestures,
    )
    controller.device_candidates_callback = lambda devices: publish(
        PubSubTopic.DEVICE_CANDIDATES, devices=[(item.name, item.address) for item in devices],
    )
    window_mgr.on_activity_change = controller.set_battery_polling_active
    controller.set_battery_polling_active(bool(
        page.window.visible and not page.window.minimized and getattr(page.window, "focused", False)
    ))
    application_shutdown.register("Bluetooth", controller.stop)

    # ─────────────────────────────────────────────────────────────────────────
    # Build Settings Card with Controller Actions
    # ─────────────────────────────────────────────────────────────────────────
    battery_history = BatteryHistoryStore()
    software_eq = SoftwareEqEngine()
    application_shutdown.register("software eq", software_eq.stop)
    idle_disconnect = IdleDisconnectMonitor(
        get_controller=lambda: controller,
        get_tray=lambda: tray,
    )
    application_shutdown.register("idle disconnect", idle_disconnect.stop)

    def active_device_id() -> str | None:
        return (
            (controller.device_address if controller is not None else None)
            or get_selected_bluetooth_address()
            or (controller.device_name if controller is not None else None)
        )

    settings_card = create_settings_card(
        controller=controller,
        latency=latency,
        update_status=device_connection.update_status,
        publish=publish,
        on_update=lambda: update_ui(fit_content=True),
        on_language_change=lambda e: publish(
            PubSubTopic.LANGUAGE, language=e.control.value,
        ),
        battery_history=battery_history,
        device_id=active_device_id(),
        on_refresh_battery=device_connection.request_battery,
        on_idle_disconnect_change=idle_disconnect.set_enabled,
        on_idle_minutes_change=idle_disconnect.set_minutes,
        software_eq=software_eq,
    )
    settings_card.connection_panel.device_selector.on_select = (
        lambda event: device_connection.select_device(event.control.value)
    )
    settings_card.set_catalog_device(cached_name, cached_image)
    settings_card.connection_panel.retry_button.on_click = lambda e: settings_card.retry_connection(
        device_connection.reconnect_on_show)

    # ─────────────────────────────────────────────────────────────────────────
    # Build Page Layout
    # ─────────────────────────────────────────────────────────────────────────
    layout = AppLayout(device_status_card, settings_card, on_update=update_ui,
                       viewport_width=page.width,
                       on_settings_change=window_mgr.set_settings_open)
    async def on_page_resize(_):
        if layout.set_viewport_width(page.width):
            update_ui(fit_content=True)
        if layout.fit_settings_height():
            page.update()
    page.on_resize = on_page_resize
    content_measurement = ft.Screenshot(content=layout)
    page.add(content_measurement)
    window_mgr.set_content_measurement(content_measurement)
    guard_ui_callbacks(page.controls, reports.capture, ui_lock=ui_lock)

    sync_tray = subscribe_ui_events(
        ui_lock=ui_lock,
        page=page,
        device_status_card=device_status_card,
        settings_card=settings_card,
        window_manager=window_mgr,
        latency=latency,
        tray=tray,
        debug_console=debug_console,
        on_window_show=device_connection.reconnect_on_show,
        publish=publish,
        update_ui=update_ui,
        shutdown=application_shutdown,
        get_capabilities=lambda: controller.capabilities,
        get_identity=lambda: controller.device_identity if controller.connected else None,
        get_device_session=lambda: controller.eq_session,
        is_connected=lambda: controller.connected,
        report_events=ErrorReportEvents(dialog=report_dialog, reports=reports, queue=report_queue),
        battery_history=battery_history,
        get_device_id=active_device_id,
        get_device_name=lambda: controller.device_name,
    )
    if SHOW_STARTUP_TEST_ERROR:
        try:
            raise RuntimeError("Test error: application startup error report form")
        except RuntimeError as exc:
            reports.capture(exc, 'startup_test')
    report_queue.start()
    catalog_sync.start()
    threading.Thread(target=tray.run, daemon=True).start()
    debug_console.start_f12_hotkey_listener(debug_console.request_toggle)

    # ─────────────────────────────────────────────────────────────────────────
    # Update Checker
    # ─────────────────────────────────────────────────────────────────────────
    start_update_check(
        on_update_available=lambda version: publish(
            PubSubTopic.UPDATE_NOTIFICATION, latest_ver=version,
        )
    )

    def on_fullscreen_change(is_fullscreen: bool, app_id: str):
        publish(
            PubSubTopic.FULLSCREEN_STATE, is_fullscreen=is_fullscreen, app_id=app_id,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Monitor fullscreen apps for automatic latency mode and forward logs to the UI.
    # ─────────────────────────────────────────────────────────────────────────
    game_monitor = FullscreenGameMonitor(
        on_fullscreen_change=on_fullscreen_change,
        on_log=lambda msg: publish(PubSubTopic.STATUS, text=msg, color="orange"),
    )
    application_shutdown.register("game monitor", game_monitor.stop)
    game_monitor.start()
    idle_disconnect.start()

    # ─────────────────────────────────────────────────────────────────────────
    # Start Bluetooth Listener
    # ─────────────────────────────────────────────────────────────────────────
    threading.Thread(target=controller.listen, daemon=True).start()

    # ─────────────────────────────────────────────────────────────────────────
    # Start Single Instance Listener
    # ─────────────────────────────────────────────────────────────────────────
    start_instance_listener(window_mgr)
