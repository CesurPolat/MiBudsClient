"""Temporary Windows outside-click listener for a visible Flet panel.

Resolve the native window from this application's process tree. The desktop
client can have its own process, and its native title may differ from Page.title.
"""

import logging
import os
import threading


class WindowsOutsideClick:
    def __init__(self, on_outside, *, process_id=None):
        self.on_outside = on_outside
        self.process_id = process_id
        self._stopped = threading.Event()
        self._thread_id = None
        self._post_quit = None

    def start(self):
        threading.Thread(target=self._run, name="tray-outside-click", daemon=True).start()

    def stop(self):
        self._stopped.set()
        if self._post_quit and self._thread_id:
            self._post_quit(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _run(self):
        import ctypes as c
        from ctypes import wintypes as w

        hook = None
        previous_dpi = None
        user = c.WinDLL("user32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        set_dpi_context = getattr(user, "SetThreadDpiAwarenessContext", None)
        if set_dpi_context:
            set_dpi_context.argtypes = [c.c_void_p]
            set_dpi_context.restype = c.c_void_p
            previous_dpi = set_dpi_context(c.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        result_type = c.c_ssize_t
        hook_proc = c.WINFUNCTYPE(result_type, c.c_int, w.WPARAM, w.LPARAM)
        enum_proc = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        class MouseInfo(c.Structure):
            _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD),
                        ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t)]

        class ProcessEntry(c.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                        ("pid", w.DWORD), ("heap", c.c_size_t),
                        ("module", w.DWORD), ("threads", w.DWORD),
                        ("parent", w.DWORD), ("priority", w.LONG),
                        ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

        user.SetWindowsHookExW.argtypes = [c.c_int, hook_proc, w.HINSTANCE, w.DWORD]
        user.SetWindowsHookExW.restype = w.HANDLE
        user.CallNextHookEx.argtypes = [w.HANDLE, c.c_int, w.WPARAM, w.LPARAM]
        user.CallNextHookEx.restype = result_type
        user.UnhookWindowsHookEx.argtypes = [w.HANDLE]
        user.UnhookWindowsHookEx.restype = w.BOOL
        user.WindowFromPoint.argtypes = [w.POINT]
        user.WindowFromPoint.restype = w.HWND
        user.GetAncestor.argtypes = [w.HWND, w.UINT]
        user.GetAncestor.restype = w.HWND
        user.GetWindow.argtypes = [w.HWND, w.UINT]
        user.GetWindow.restype = w.HWND
        user.IsWindowVisible.argtypes = [w.HWND]
        user.IsWindowVisible.restype = w.BOOL
        user.EnumWindows.argtypes = [enum_proc, w.LPARAM]
        user.EnumWindows.restype = w.BOOL
        user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
        user.GetClassNameW.restype = c.c_int
        user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
        user.GetWindowThreadProcessId.restype = w.DWORD
        user.GetForegroundWindow.restype = w.HWND
        user.PeekMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
        user.GetMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user.GetMessageW.restype = w.BOOL
        user.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
        user.PostThreadMessageW.restype = w.BOOL
        user.TranslateMessage.argtypes = [c.POINTER(w.MSG)]
        user.DispatchMessageW.argtypes = [c.POINTER(w.MSG)]
        user.DispatchMessageW.restype = result_type
        kernel.GetCurrentThreadId.restype = w.DWORD
        kernel.GetModuleHandleW.argtypes = [w.LPCWSTR]
        kernel.GetModuleHandleW.restype = w.HMODULE
        kernel.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
        kernel.Process32FirstW.argtypes = [w.HANDLE, c.POINTER(ProcessEntry)]
        kernel.Process32FirstW.restype = w.BOOL
        kernel.Process32NextW.argtypes = [w.HANDLE, c.POINTER(ProcessEntry)]
        kernel.Process32NextW.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]
        kernel.CloseHandle.restype = w.BOOL

        try:
            snapshot = kernel.CreateToolhelp32Snapshot(0x00000002, 0)
            if snapshot == c.c_void_p(-1).value:
                raise c.WinError(c.get_last_error())
            parents = {}
            try:
                entry = ProcessEntry()
                entry.dwSize = c.sizeof(entry)
                if not kernel.Process32FirstW(snapshot, c.byref(entry)):
                    raise c.WinError(c.get_last_error())
                while True:
                    parents[entry.pid] = entry.parent
                    if not kernel.Process32NextW(snapshot, c.byref(entry)):
                        break
            finally:
                kernel.CloseHandle(snapshot)

            process_ids = {self.process_id or os.getpid()}
            while True:
                children = {pid for pid, parent in parents.items() if parent in process_ids}
                if children <= process_ids:
                    break
                process_ids.update(children)

            windows, flutter_windows = [], []

            @enum_proc
            def find_window(hwnd, _):
                if user.IsWindowVisible(hwnd):
                    pid = w.DWORD()
                    user.GetWindowThreadProcessId(hwnd, c.byref(pid))
                    if pid.value in process_ids and not user.GetWindow(hwnd, 4):
                        windows.append(hwnd)
                        name = c.create_unicode_buffer(256)
                        user.GetClassNameW(hwnd, name, len(name))
                        if "FLUTTER" in name.value.upper():
                            flutter_windows.append(hwnd)
                return True

            panel_hwnd = None
            # Native visibility changes can arrive just after to_front returns.
            # Retry on this worker, never blocking the Flet event loop.
            for _ in range(40):
                if self._stopped.is_set():
                    return
                windows.clear()
                flutter_windows.clear()
                user.EnumWindows(find_window, 0)
                candidates = flutter_windows or windows
                foreground = user.GetForegroundWindow()
                if foreground in candidates:
                    panel_hwnd = foreground
                elif len(candidates) == 1:
                    panel_hwnd = candidates[0]
                if panel_hwnd:
                    break
                self._stopped.wait(0.025)
            if not panel_hwnd:
                raise RuntimeError("No unique Flet window in this application's process tree")
            message = w.MSG()
            # Create a message queue before publishing the ID used by stop().
            user.PeekMessageW(c.byref(message), None, 0, 0, 0)
            self._post_quit = user.PostThreadMessageW
            self._thread_id = kernel.GetCurrentThreadId()
            if self._stopped.is_set():
                return

            @hook_proc
            def clicked(code, kind, data):
                try:
                    if (code >= 0 and not self._stopped.is_set()
                            and kind in (0x0201, 0x0204, 0x0207, 0x020B)):
                        point = c.cast(data, c.POINTER(MouseInfo)).contents.pt
                        target = user.WindowFromPoint(point)
                        target = user.GetAncestor(target, 2) if target else None  # GA_ROOT
                        # Treat owned popups as part of the panel too.
                        for _ in range(16):
                            if not target or target == panel_hwnd:
                                break
                            target = user.GetWindow(target, 4)  # GW_OWNER
                        if target != panel_hwnd:
                            self.on_outside(kind == 0x0204)
                            self.stop()
                except Exception:
                    logging.getLogger(__name__).exception("Outside-click callback failed")
                # Observe clicks; always deliver them to their original target.
                return user.CallNextHookEx(hook, code, kind, data)

            hook = user.SetWindowsHookExW(14, clicked, kernel.GetModuleHandleW(None), 0)
            if not hook:
                raise c.WinError(c.get_last_error())
            while not self._stopped.is_set():
                status = user.GetMessageW(c.byref(message), None, 0, 0)
                if status == -1:
                    raise c.WinError(c.get_last_error())
                if status == 0:
                    break
                user.TranslateMessage(c.byref(message))
                user.DispatchMessageW(c.byref(message))
        except Exception:
            logging.getLogger(__name__).exception("Tray outside-click listener unavailable")
        finally:
            if hook:
                user.UnhookWindowsHookEx(hook)
            if previous_dpi and set_dpi_context:
                set_dpi_context(previous_dpi)
            self._thread_id = None
