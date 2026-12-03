"""Independent Flet desktop client for a tray panel (Flet 1.1.3).

Uses a separate Flet socket connection/client, without another Python app,
Bluetooth controller, or changes to the main window. The low-level transport is
isolated here because Flet's run_async() installs process-wide signal handlers.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import logging
import sys
import time

import flet as ft

from .window_geometry import fit_window_size, get_work_area_size


@contextmanager
def _native_pixels():
    """Keep native cursor/monitor/window geometry in one physical pixel space."""
    import ctypes as c
    user = c.WinDLL("user32", use_last_error=True)
    change = getattr(user, "SetThreadDpiAwarenessContext", None)
    previous = None
    if change:
        change.argtypes = [c.c_void_p]
        change.restype = c.c_void_p
        previous = change(c.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    try:
        yield
    finally:
        if previous:
            change(previous)


def cursor_position():
    if sys.platform != "win32":
        return None
    import ctypes as c
    from ctypes import wintypes as w
    point = w.POINT()
    with _native_pixels():
        if c.windll.user32.GetCursorPos(c.byref(point)):
            return point.x, point.y
    return None


def place_window(pid, point, width, height, *, activate=True):
    if sys.platform == "win32" and point is not None:
        with _native_pixels():
            _place_window(pid, point, width, height, activate)


def _place_window(pid, point, logical_width, logical_height, activate):
    """Place only this client near the click, clamped to its monitor work area.

    All geometry is native screen pixels, avoiding Flet/logical DPI mixing.
    """
    if sys.platform != "win32" or point is None:
        return
    import ctypes as c
    from ctypes import wintypes as w
    user = c.WinDLL("user32", use_last_error=True)
    shcore = c.WinDLL("shcore", use_last_error=True)
    enum_proc = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    class MonitorInfo(c.Structure):
        _fields_ = [("size", w.DWORD), ("monitor", w.RECT),
                    ("work", w.RECT), ("flags", w.DWORD)]

    user.EnumWindows.argtypes = [enum_proc, w.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    user.IsWindowVisible.argtypes = [w.HWND]
    user.GetWindow.argtypes = [w.HWND, w.UINT]
    user.GetWindow.restype = w.HWND
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    user.GetClassNameW.restype = c.c_int
    user.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
    user.MonitorFromPoint.restype = w.HANDLE
    user.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(MonitorInfo)]
    user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
    user.AllowSetForegroundWindow.argtypes = [w.DWORD]
    user.AllowSetForegroundWindow.restype = w.BOOL
    user.SetForegroundWindow.argtypes = [w.HWND]
    windows, flutter_windows = [], []

    @enum_proc
    def find(hwnd, _):
        owner = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, c.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd) and not user.GetWindow(hwnd, 4):
            windows.append(hwnd)
            name = c.create_unicode_buffer(256)
            user.GetClassNameW(hwnd, name, len(name))
            if "FLUTTER" in name.value.upper():
                flutter_windows.append(hwnd)
        return True

    user.EnumWindows(find, 0)
    candidates = flutter_windows or windows
    if len(candidates) != 1:
        raise RuntimeError("Could not resolve the dedicated tray client window")
    hwnd = candidates[0]
    # Mark only the panel as a tool window; do not create a second Alt+Tab entry.
    get_style = user.GetWindowLongPtrW if c.sizeof(c.c_void_p) == 8 else user.GetWindowLongW
    set_style = user.SetWindowLongPtrW if c.sizeof(c.c_void_p) == 8 else user.SetWindowLongW
    get_style.argtypes = [w.HWND, c.c_int]
    get_style.restype = c.c_ssize_t
    set_style.argtypes = [w.HWND, c.c_int, c.c_ssize_t]
    set_style.restype = c.c_ssize_t
    style = get_style(hwnd, -20)  # GWL_EXSTYLE
    c.set_last_error(0)
    previous = set_style(hwnd, -20, (style | 0x00000080) & ~0x00040000)
    if not previous and c.get_last_error():
        raise c.WinError(c.get_last_error())
    info = MonitorInfo()
    info.size = c.sizeof(info)
    monitor = user.MonitorFromPoint(w.POINT(*point), 2)
    if not user.GetMonitorInfoW(monitor, c.byref(info)):
        raise c.WinError(c.get_last_error())
    # Explicitly size the panel instead of preserving the client's default
    # 1280x720 bounds with SWP_NOSIZE. Flet dimensions are logical pixels.
    scale = 1.0
    # The hidden client may still belong to a monitor with a different DPI.
    dpi_x, dpi_y = w.UINT(), w.UINT()
    get_dpi = shcore.GetDpiForMonitor
    get_dpi.argtypes = [w.HANDLE, c.c_int, c.POINTER(w.UINT), c.POINTER(w.UINT)]
    if get_dpi(monitor, 0, c.byref(dpi_x), c.byref(dpi_y)) == 0:
        scale = dpi_x.value / 96
    area = info.work
    width = min(round(logical_width * scale), max(1, area.right - area.left))
    height = min(round(logical_height * scale), max(1, area.bottom - area.top))
    left = max(area.left, min(point[0] - width + 12, area.right - width))
    top = max(area.top, min(point[1] + 12, area.bottom - height))
    flags = 0x0004 | 0x0020 | (0 if activate else 0x0010)
    if not user.SetWindowPos(hwnd, None, left, top, width, height, flags):
        raise c.WinError(c.get_last_error())
    if activate:
        user.AllowSetForegroundWindow(pid)
        user.SetForegroundWindow(hwnd)


class TrayWindow:
    def __init__(self, owner_page, panel_factory, *, assets_dir, width, height, render,
                 on_unavailable, on_error=None):
        self.owner_page = owner_page
        self._panel_factory = panel_factory
        self.panel = None
        self._assets_dir = assets_dir
        self.width, self.height, self.render = width, height, render
        self._on_unavailable = on_unavailable
        self._on_error = on_error
        self._work_area = None
        self._point = None
        self.page = None
        self._loop = None
        self._task = None
        self._process = None
        self._listener = None
        self._ready = asyncio.Event()
        self._stopped = False
        self._showing = False
        self._shown_at = 0.0
        self._generation = 0
        self._last_right_dismiss_at = 0.0
        self._show_lock = asyncio.Lock()

    def _schedule(self, coro_fn, *args):
        try:
            return self.owner_page.run_task(coro_fn, *args)
        except RuntimeError:
            logging.getLogger(__name__).debug("Owner Flet page closed; skipping tray task")
            return None

    def start(self):
        if not self._stopped and (self._task is None or self._task.done()):
            self._ready.clear()
            self._task = self._schedule(self._run)

    def _set_size(self, window):
        window.full_screen = False
        window.maximized = False
        window.resizable = False
        window.maximizable = False
        window.min_width = window.min_height = 1
        window.width, window.height, _, _ = fit_window_size(
            (self.width, self.height), (1, 1), self._work_area,
        )

    def _render(self):
        self.page.rtl = self.owner_page.rtl
        self.height = self.render(self.panel)

    async def _run(self):
        from flet.controls.context import _context_page
        from flet.messaging.flet_socket_server import FletSocketServer
        from flet_desktop import open_flet_view_async, close_flet_view

        self._loop = asyncio.get_running_loop()
        session_ready = False
        executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tray-flet")
        server = None
        pid_file = None

        def before_main(page):
            # Include these in the initial client registration response, rather
            # than showing a normal application window before connected() runs.
            page.window.visible = False
            page.window.opacity = 0
            page.window.skip_task_bar = True
            page.window.frameless = True
            self._set_size(page.window)

        async def connected(session):
            page = session.page
            token = _context_page.set(page)
            try:
                page.title = "MiBudsClient Tray"
                page.padding = 0
                page.bgcolor = ft.Colors.TRANSPARENT
                page.rtl = self.owner_page.rtl
                page.theme = self.owner_page.theme
                page.dark_theme = self.owner_page.dark_theme
                page.theme_mode = ft.ThemeMode.DARK
                if self._on_error is not None:
                    page.on_error = self._on_error
                page.window.bgcolor = ft.Colors.TRANSPARENT
                page.window.resizable = False
                page.window.maximizable = False
                page.window.always_on_top = True
                page.window.prevent_close = True
                page.window.on_event = self._window_event
                page.on_keyboard_event = self._key_event
                self.panel = self._panel_factory()
                self.page = page
                self._render()
                self._set_size(page.window)
                page.add(self.panel)
                await session.after_event(page)
                # Let Flutter's initial window_manager setup (frameless/skip_task_bar/hide
                # from before_main) finish before _show() reveals the window on cold start.
                await asyncio.sleep(0.25)
                nonlocal session_ready
                session_ready = True
                if self._process is not None:
                    self._ready.set()
            finally:
                _context_page.reset(token)

        try:
            if sys.platform.startswith("linux"):
                self._work_area = await asyncio.to_thread(get_work_area_size)
            server = FletSocketServer(loop=self._loop,
                                      on_session_created=connected, before_main=before_main,
                                      executor=executor)
            await server.start()
            self._process, pid_file = await open_flet_view_async(
                server.page_url, self._assets_dir, True,
            )
            if session_ready:
                self._ready.set()
            if self._stopped:
                self._terminate_process()
            await self._process.wait()
        except Exception:
            logging.getLogger(__name__).exception("Tray panel client failed")
        finally:
            self._stop_listener()
            self._ready.set()  # Wake a pending open even if registration failed.
            self.page = None
            self.panel = None
            if pid_file:
                close_flet_view(pid_file)
            if server:
                await server.close()
            executor.shutdown(wait=False, cancel_futures=True)
            self._process = None
            self._loop = None

    def show(self, point=None):
        if self._stopped:
            return
        if self.page and self.page.window.visible:
            self.hide()
            return
        if time.monotonic() - self._last_right_dismiss_at < 0.35:
            self._last_right_dismiss_at = 0.0
            return
        self._generation += 1
        self._stop_listener()
        self.start()
        self._schedule(self._show, point, self._generation)

    async def _show(self, point, generation):
        async with self._show_lock:
            try:
                await asyncio.wait_for(self._ready.wait(), timeout=8)
                if self._stopped or generation != self._generation:
                    return
                if self.page is None or self._process is None:
                    raise RuntimeError("Tray desktop client unavailable")
                self._showing = True
                self._point = point
                self._render()
                window = self.page.window
                self._set_size(window)
                if point is None:
                    window.alignment = ft.Alignment.BOTTOM_RIGHT
                # Apply native placement before revealing the panel, avoiding
                # a flash at the client's initial/default window position.
                window.opacity = 0
                window.visible = True
                window.minimized = False
                window.focused = True
                self.page.update()
                await asyncio.wait_for(window.to_front(), timeout=3)
                for attempt in range(60):
                    if self._stopped or generation != self._generation:
                        return
                    try:
                        place_window(self._process.pid, point, self.width, self.height)
                        break
                    except RuntimeError:
                        if attempt == 59:
                            raise
                        # Allow the native visibility message to be applied.
                        await asyncio.sleep(0.025)
                window.opacity = 1
                self.page.update()
                self._shown_at = time.monotonic()
                if sys.platform == "win32":
                    from .outside_click import WindowsOutsideClick

                    def outside(right_click=False):
                        async def dismiss():
                            if generation == self._generation:
                                if right_click:
                                    self._last_right_dismiss_at = time.monotonic()
                                self.hide()
                        self._schedule(dismiss)

                    self._listener = WindowsOutsideClick(outside, process_id=self._process.pid)
                    self._listener.start()
            except Exception:
                logging.getLogger(__name__).exception("Could not show tray panel")
                if not self._stopped and generation == self._generation:
                    try:
                        self.hide()
                    finally:
                        self._on_unavailable()
            finally:
                self._showing = False

    def _stop_listener(self):
        listener, self._listener = self._listener, None
        if listener:
            listener.stop()

    def hide(self):
        self._generation += 1
        self._stop_listener()
        if self.page and self.page.window.visible:
            self.page.window.focused = False
            self.page.window.visible = False
            self.page.update()

    async def _window_event(self, event):
        if event.type == ft.WindowEventType.CLOSE:
            self.hide()
        elif (event.type == ft.WindowEventType.BLUR
              and not self._showing
              and time.monotonic() - self._shown_at >= 0.25
              and self.page and self.page.window.visible):
            self.hide()

    async def _key_event(self, event):
        if event.key == "Escape":
            self.hide()

    def refresh(self):
        async def refresh():
            if not self._stopped and self.page and self.page.window.visible:
                previous_height = self.height
                self._render()
                resized = self.height != previous_height
                native_placement = self._process is not None and self._point is not None
                if resized and not native_placement:
                    self._set_size(self.page.window)
                self.page.update()
                if resized and native_placement and not self._showing:
                    try:
                        place_window(self._process.pid, self._point, self.width, self.height, activate=False)
                    except Exception:
                        logging.getLogger(__name__).debug(
                            "Could not reposition tray panel during refresh", exc_info=True,
                        )
        if self.page and self.page.window.visible and not self._stopped:
            self._schedule(refresh)

    def _terminate_process(self):
        if self._process and self._process.returncode is None:
            try:
                self._process.terminate()
            except ProcessLookupError:
                pass

    def stop(self):
        self._stopped = True
        self._stop_listener()
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._terminate_process)
                return
            except RuntimeError:
                pass
        self._terminate_process()
