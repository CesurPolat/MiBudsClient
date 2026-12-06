"""Platform-specific audio activity detection and OS-level Bluetooth audio disconnect."""

import ctypes
import logging
import math
import os
import struct
import re
import shutil
import subprocess
import sys

_PEAK_THRESHOLD = 0.002


def _normalize_mac_hex(address: str | None) -> str:
    if not address:
        return ""
    return re.sub(r"[^0-9A-Fa-f]", "", address).upper()


def _format_mac_colons(address: str | None) -> str:
    hex_str = _normalize_mac_hex(address)
    if len(hex_str) != 12:
        return (address or "").strip()
    return ":".join(hex_str[i:i + 2] for i in range(0, 12, 2))


def is_device_audio_active(device_address: str | None = None, device_name: str | None = None) -> bool:
    """Return True when non-trivial audio is actively playing or recording on the earbuds."""
    if sys.platform.startswith("win"):
        return _win_is_device_audio_active(device_address, device_name)
    return _linux_is_device_audio_active(device_address, device_name)


def disconnect_bluetooth_audio(device_address: str | None = None, device_name: str | None = None) -> bool:
    """Disconnect the Bluetooth audio device at OS level without unpairing or admin rights."""
    if sys.platform.startswith("win"):
        return _win_bluetooth_audio_oneshot(device_address, device_name, connect=False)
    return _linux_bluetoothctl_action("disconnect", device_address)


def reconnect_bluetooth_audio(device_address: str | None = None, device_name: str | None = None) -> bool:
    """Reconnect the Bluetooth audio device at OS level without admin rights."""
    if sys.platform.startswith("win"):
        return _win_bluetooth_audio_oneshot(device_address, device_name, connect=True)
    return _linux_bluetoothctl_action("connect", device_address)


# ─────────────────────────────────────────────────────────────────────────────
# Linux backend (PipeWire/PulseAudio via pactl + BlueZ via bluetoothctl)
# ─────────────────────────────────────────────────────────────────────────────

def _linux_audio_blocks(pactl: str, kind: str) -> list[str]:
    # Parse stable English field names regardless of the desktop language.
    result = subprocess.run(
        [pactl, "list", kind], capture_output=True, text=True,
        timeout=3, check=True, env={**os.environ, "LC_ALL": "C.UTF-8"},
    )
    return re.split(r"(?m)^(?:Sink|Source|Source Output) #", result.stdout)[1:]


def _linux_field(block: str, field: str) -> str:
    match = re.search(r"(?m)^\s*" + re.escape(field) + r":\s*(.+)$", block)
    return match.group(1).strip() if match else ""


def _linux_matches_device(block: str, address: str | None, name: str | None) -> bool:
    mac = _normalize_mac_hex(address)
    if len(mac) == 12:
        # Match endpoint identity, never a substring in an application's metadata.
        endpoint = _linux_field(block, "Name")
        if mac in re.sub(r"[^0-9A-Fa-f]", "", endpoint).upper():
            return True
        addresses = re.findall(r'(?:api\.bluez5\.address|device\.string) = "([^"]+)"', block)
        return any(_normalize_mac_hex(value) == mac for value in addresses)
    return bool(name and _linux_field(block, "Description").casefold() == name.casefold())


def _linux_monitor_has_audio(parec: str, monitor: str) -> bool:
    # Take a bounded stereo sample in memory. Do not save audio or use the mic.
    # Stereo avoids cancelling opposite-phase channels when downmixing to mono.
    process = subprocess.Popen(
        [parec, "--raw", "--format=float32le", "--rate=48000", "--channels=2",
         "--latency-msec=50", "--client-name=MiBudsClient Idle Meter",
         "--stream-name=MiBudsClient Idle Meter", "--device=" + monitor],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        try:
            data, _ = process.communicate(timeout=0.35)
        except subprocess.TimeoutExpired:
            process.kill()
            data, _ = process.communicate(timeout=1)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=1)
    if len(data) < 8:
        raise RuntimeError("No audio samples from the selected Bluetooth output")
    # The probe is intentionally killed after the sampling window, so its exit
    # code is not an indication of failure when valid PCM has been received.
    samples = struct.iter_unpack("<f", data[:len(data) - len(data) % 4])
    peak = 0.0
    for (value,) in samples:
        if not math.isfinite(value):
            raise RuntimeError("Invalid audio sample from Bluetooth output")
        peak = max(peak, abs(value))
    return peak >= _PEAK_THRESHOLD


def _linux_is_device_audio_active(address: str | None = None, name: str | None = None) -> bool:
    pactl, parec = shutil.which("pactl"), shutil.which("parec")
    # Unknown activity must not disconnect someone during music or a call.
    if not pactl or not parec:
        logging.getLogger(__name__).debug("Idle audio measurement requires pactl and parec")
        return True
    try:
        sinks = _linux_audio_blocks(pactl, "sinks")
        selected = next((block for block in sinks if _linux_matches_device(block, address, name)), None)
        if selected is None:
            raise RuntimeError("Selected Bluetooth audio output not found")
        monitor = _linux_field(selected, "Monitor Source")
        if not monitor or monitor == "n/a":
            raise RuntimeError("Selected Bluetooth output has no monitor source")

        sources = _linux_audio_blocks(pactl, "sources")
        microphone_ids = {
            block.splitlines()[0].strip() for block in sources
            if _linux_matches_device(block, address, name)
            and _linux_field(block, "Monitor of Sink") == "n/a"
            and not _linux_field(block, "Name").endswith(".monitor")
        }
        if microphone_ids:
            recordings = _linux_audio_blocks(pactl, "source-outputs")
            if any(_linux_field(block, "Source") in microphone_ids
                   and _linux_field(block, "Corked") == "no" for block in recordings):
                return True
        return _linux_monitor_has_audio(parec, monitor)
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        logging.getLogger(__name__).debug("Idle audio measurement unavailable: %s", exc)
        return True


def _linux_bluetoothctl_action(action: str, device_address: str | None) -> bool:
    btctl = shutil.which("bluetoothctl")
    mac = _format_mac_colons(device_address)
    if not btctl or not mac:
        return False
    try:
        res = subprocess.run(
            [btctl, action, mac],
            capture_output=True, text=True, timeout=8, check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Windows backend (pure ctypes COM: MMDevice + IAudioMeterInformation + IKsControl)
# ─────────────────────────────────────────────────────────────────────────────

if sys.platform.startswith("win"):
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_str(cls, text: str) -> "_GUID":
            clean = text.strip("{}")
            parts = clean.split("-")
            d1 = int(parts[0], 16)
            d2 = int(parts[1], 16)
            d3 = int(parts[2], 16)
            tail = bytes.fromhex(parts[3] + parts[4])
            return cls(d1, d2, d3, (ctypes.c_ubyte * 8)(*tail))

    class _PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]

    class _PROPVARIANT(ctypes.Structure):
        _fields_ = [
            ("vt", wintypes.WORD),
            ("reserved1", wintypes.WORD),
            ("reserved2", wintypes.WORD),
            ("reserved3", wintypes.WORD),
            ("val", ctypes.c_void_p),
            ("extra", ctypes.c_void_p),
        ]

    class _KSPROPERTY(ctypes.Structure):
        _fields_ = [
            ("Set", _GUID),
            ("Id", wintypes.ULONG),
            ("Flags", wintypes.ULONG),
        ]

    _COINIT_MULTITHREADED = 0x0
    _CLSCTX_ALL = 0x17
    _STGM_READ = 0x0
    _DEVICE_STATE_ACTIVE = 0x1
    _DEVICE_STATE_UNPLUGGED = 0x8
    _E_RENDER = 0
    _E_CAPTURE = 1
    _E_MULTIMEDIA = 1
    _VT_LPWSTR = 31
    _RPC_E_CHANGED_MODE = -2147417850  # 0x80010106

    _CLSID_MMDEVICE_ENUMERATOR = _GUID.from_str("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
    _IID_IMMDEVICE_ENUMERATOR = _GUID.from_str("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _IID_IAUDIO_METER_INFORMATION = _GUID.from_str("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
    _IID_IDEVICE_TOPOLOGY = _GUID.from_str("{2A07407E-6497-4A18-9787-32F79BD0D98F}")
    _IID_IPART = _GUID.from_str("{AE2DE0E4-5BCA-4F2D-AA46-5D13F8FDB3A9}")
    _IID_IKS_CONTROL = _GUID.from_str("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _KSPROPSETID_BTAUDIO = _GUID.from_str("{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}")
    _KSPROPERTY_ONESHOT_RECONNECT = 0
    _KSPROPERTY_ONESHOT_DISCONNECT = 1
    _KSPROPERTY_TYPE_GET = 0x00000001
    _KSPROPERTY_TYPE_SET = 0x00000002

    _PKEY_DEVICE_FRIENDLY_NAME = _PROPERTYKEY(
        _GUID.from_str("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14,
    )
    _PKEY_DEVICE_INSTANCE_ID = _PROPERTYKEY(
        _GUID.from_str("{78C34FC8-104A-4ACA-9EA4-524D52996E57}"), 256,
    )

    _ole32 = ctypes.OleDLL("ole32")
    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None
    _ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID), ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
    ]
    _ole32.CoCreateInstance.restype = ctypes.c_long
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.restype = None
    _ole32.PropVariantClear.argtypes = [ctypes.POINTER(_PROPVARIANT)]
    _ole32.PropVariantClear.restype = ctypes.c_long

    def _vtable_fn(obj_ptr: ctypes.c_void_p, index: int, restype, *argtypes):
        vtable = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
        return proto(vtable[index])

    def _release(ptr: ctypes.c_void_p | None) -> None:
        if ptr and ptr.value:
            try:
                _vtable_fn(ptr, 2, wintypes.ULONG)(ptr)
            except Exception:
                pass

    class _ComScope:
        def __init__(self):
            self._should_uninit = False

        def __enter__(self):
            hr = _ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
            self._should_uninit = hr >= 0
            if hr < 0 and hr != _RPC_E_CHANGED_MODE:
                raise OSError(f"CoInitializeEx failed: 0x{hr & 0xFFFFFFFF:08X}")
            return self

        def __exit__(self, *_exc):
            if self._should_uninit:
                _ole32.CoUninitialize()

    def _create_enumerator() -> ctypes.c_void_p | None:
        enum_ptr = ctypes.c_void_p()
        hr = _ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDEVICE_ENUMERATOR),
            None,
            _CLSCTX_ALL,
            ctypes.byref(_IID_IMMDEVICE_ENUMERATOR),
            ctypes.byref(enum_ptr),
        )
        return enum_ptr if hr >= 0 and enum_ptr.value else None

    def _read_prop_str(prop_store: ctypes.c_void_p, key: _PROPERTYKEY) -> str:
        pv = _PROPVARIANT()
        try:
            get_val = _vtable_fn(prop_store, 5, ctypes.c_long, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))
            if get_val(prop_store, ctypes.byref(key), ctypes.byref(pv)) < 0:
                return ""
            if pv.vt == _VT_LPWSTR and pv.val:
                return ctypes.wstring_at(pv.val)
            return ""
        finally:
            _ole32.PropVariantClear(ctypes.byref(pv))

    def _device_matches(dev_ptr: ctypes.c_void_p, mac_hex: str, name_cf: str) -> bool:
        prop_store = ctypes.c_void_p()
        try:
            open_props = _vtable_fn(dev_ptr, 4, ctypes.c_long, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
            if open_props(dev_ptr, _STGM_READ, ctypes.byref(prop_store)) < 0 or not prop_store.value:
                return False
            instance_id = _read_prop_str(prop_store, _PKEY_DEVICE_INSTANCE_ID).upper()
            friendly = _read_prop_str(prop_store, _PKEY_DEVICE_FRIENDLY_NAME)
            if mac_hex and mac_hex in re.sub(r"[^0-9A-F]", "", instance_id):
                return True
            if name_cf and name_cf in friendly.casefold():
                return True
            return False
        finally:
            _release(prop_store)

    def _get_peak(dev_ptr: ctypes.c_void_p) -> float:
        meter_ptr = ctypes.c_void_p()
        try:
            activate = _vtable_fn(
                dev_ptr, 3, ctypes.c_long,
                ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
            )
            if activate(dev_ptr, ctypes.byref(_IID_IAUDIO_METER_INFORMATION), _CLSCTX_ALL, None, ctypes.byref(meter_ptr)) < 0:
                return 0.0
            if not meter_ptr.value:
                return 0.0
            peak = ctypes.c_float(0.0)
            get_peak = _vtable_fn(meter_ptr, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
            if get_peak(meter_ptr, ctypes.byref(peak)) < 0:
                return 0.0
            return float(peak.value)
        finally:
            _release(meter_ptr)

    def _enum_endpoints(enum_ptr: ctypes.c_void_p, flow: int, state_mask: int = _DEVICE_STATE_ACTIVE) -> list[ctypes.c_void_p]:
        coll_ptr = ctypes.c_void_p()
        devices: list[ctypes.c_void_p] = []
        try:
            enum_fn = _vtable_fn(enum_ptr, 3, ctypes.c_long, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
            if enum_fn(enum_ptr, flow, state_mask, ctypes.byref(coll_ptr)) < 0 or not coll_ptr.value:
                return devices
            count = wintypes.UINT(0)
            get_count = _vtable_fn(coll_ptr, 3, ctypes.c_long, ctypes.POINTER(wintypes.UINT))
            if get_count(coll_ptr, ctypes.byref(count)) < 0:
                return devices
            item_fn = _vtable_fn(coll_ptr, 4, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
            for idx in range(count.value):
                dev_ptr = ctypes.c_void_p()
                if item_fn(coll_ptr, idx, ctypes.byref(dev_ptr)) >= 0 and dev_ptr.value:
                    devices.append(dev_ptr)
            return devices
        finally:
            _release(coll_ptr)

    def _win_is_device_audio_active(device_address: str | None, device_name: str | None) -> bool:
        mac_hex = _normalize_mac_hex(device_address)
        name_cf = (device_name or "").strip().casefold()
        try:
            with _ComScope():
                enum_ptr = _create_enumerator()
                if enum_ptr is None:
                    return False
                try:
                    matched_any = False
                    for flow in (_E_RENDER, _E_CAPTURE):
                        endpoints = _enum_endpoints(enum_ptr, flow, _DEVICE_STATE_ACTIVE)
                        try:
                            for dev_ptr in endpoints:
                                if (mac_hex or name_cf) and _device_matches(dev_ptr, mac_hex, name_cf):
                                    matched_any = True
                                    if _get_peak(dev_ptr) > _PEAK_THRESHOLD:
                                        return True
                        finally:
                            for dev_ptr in endpoints:
                                _release(dev_ptr)

                    if matched_any:
                        return False

                    # Fallback to default render endpoint if Bluetooth endpoint name/MAC didn't match.
                    default_ptr = ctypes.c_void_p()
                    try:
                        get_default = _vtable_fn(
                            enum_ptr, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
                        )
                        if get_default(enum_ptr, _E_RENDER, _E_MULTIMEDIA, ctypes.byref(default_ptr)) >= 0 and default_ptr.value:
                            return _get_peak(default_ptr) > _PEAK_THRESHOLD
                    finally:
                        _release(default_ptr)
                    return False
                finally:
                    _release(enum_ptr)
        except Exception:
            return False

    def _send_ks_oneshot(enum_ptr: ctypes.c_void_p, endpoint_ptr: ctypes.c_void_p, prop_id: int) -> bool:
        topo_ptr = ctypes.c_void_p()
        conn_ptr = ctypes.c_void_p()
        peer_conn_ptr = ctypes.c_void_p()
        part_ptr = ctypes.c_void_p()
        peer_topo_ptr = ctypes.c_void_p()
        filter_dev_ptr = ctypes.c_void_p()
        ks_ptr = ctypes.c_void_p()
        dev_id_ptr = ctypes.c_void_p()
        try:
            activate = _vtable_fn(
                endpoint_ptr, 3, ctypes.c_long,
                ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
            )
            if activate(endpoint_ptr, ctypes.byref(_IID_IDEVICE_TOPOLOGY), _CLSCTX_ALL, None, ctypes.byref(topo_ptr)) < 0 or not topo_ptr.value:
                return False

            get_conn = _vtable_fn(topo_ptr, 4, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
            if get_conn(topo_ptr, 0, ctypes.byref(conn_ptr)) < 0 or not conn_ptr.value:
                return False

            get_connected_to = _vtable_fn(conn_ptr, 8, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
            if get_connected_to(conn_ptr, ctypes.byref(peer_conn_ptr)) < 0 or not peer_conn_ptr.value:
                return False

            qi = _vtable_fn(peer_conn_ptr, 0, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))
            if qi(peer_conn_ptr, ctypes.byref(_IID_IPART), ctypes.byref(part_ptr)) < 0 or not part_ptr.value:
                return False

            get_topo = _vtable_fn(part_ptr, 12, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
            if get_topo(part_ptr, ctypes.byref(peer_topo_ptr)) < 0 or not peer_topo_ptr.value:
                return False

            get_dev_id = _vtable_fn(peer_topo_ptr, 8, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
            if get_dev_id(peer_topo_ptr, ctypes.byref(dev_id_ptr)) < 0 or not dev_id_ptr.value:
                return False

            get_device = _vtable_fn(enum_ptr, 5, ctypes.c_long, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))
            dev_id_str = ctypes.wstring_at(dev_id_ptr.value)
            if get_device(enum_ptr, dev_id_str, ctypes.byref(filter_dev_ptr)) < 0 or not filter_dev_ptr.value:
                return False

            activate_ks = _vtable_fn(
                filter_dev_ptr, 3, ctypes.c_long,
                ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
            )
            if activate_ks(filter_dev_ptr, ctypes.byref(_IID_IKS_CONTROL), _CLSCTX_ALL, None, ctypes.byref(ks_ptr)) < 0 or not ks_ptr.value:
                return False

            ks_property = _vtable_fn(
                ks_ptr, 3, ctypes.c_long,
                ctypes.POINTER(_KSPROPERTY), wintypes.ULONG,
                ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG),
            )
            for flags in (_KSPROPERTY_TYPE_GET, _KSPROPERTY_TYPE_SET):
                prop = _KSPROPERTY(_KSPROPSETID_BTAUDIO, prop_id, flags)
                bytes_ret = wintypes.ULONG(0)
                hr = ks_property(ks_ptr, ctypes.byref(prop), ctypes.sizeof(prop), None, 0, ctypes.byref(bytes_ret))
                if hr >= 0:
                    return True
            return False
        except Exception:
            return False
        finally:
            if dev_id_ptr.value:
                _ole32.CoTaskMemFree(dev_id_ptr)
            for ptr in (ks_ptr, filter_dev_ptr, peer_topo_ptr, part_ptr, peer_conn_ptr, conn_ptr, topo_ptr):
                _release(ptr)

    def _win_bluetooth_audio_oneshot(
        device_address: str | None, device_name: str | None, *, connect: bool,
    ) -> bool:
        mac_hex = _normalize_mac_hex(device_address)
        name_cf = (device_name or "").strip().casefold()
        if not mac_hex and not name_cf:
            return False
        prop_id = _KSPROPERTY_ONESHOT_RECONNECT if connect else _KSPROPERTY_ONESHOT_DISCONNECT
        state_mask = (_DEVICE_STATE_ACTIVE | _DEVICE_STATE_UNPLUGGED) if connect else _DEVICE_STATE_ACTIVE
        try:
            with _ComScope():
                enum_ptr = _create_enumerator()
                if enum_ptr is None:
                    return False
                try:
                    succeeded = False
                    for flow in (_E_RENDER, _E_CAPTURE):
                        endpoints = _enum_endpoints(enum_ptr, flow, state_mask)
                        try:
                            for dev_ptr in endpoints:
                                if _device_matches(dev_ptr, mac_hex, name_cf):
                                    if _send_ks_oneshot(enum_ptr, dev_ptr, prop_id):
                                        succeeded = True
                        finally:
                            for dev_ptr in endpoints:
                                _release(dev_ptr)
                    return succeeded
                finally:
                    _release(enum_ptr)
        except Exception:
            return False
else:
    def _win_is_device_audio_active(_device_address: str | None, _device_name: str | None) -> bool:
        return False

    def _win_bluetooth_audio_oneshot(
        _device_address: str | None, _device_name: str | None, *, connect: bool,
    ) -> bool:
        return False
