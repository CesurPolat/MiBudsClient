"""Persistent per-device battery history recorded on value/charging changes."""

from dataclasses import dataclass
import json
import os
import threading
import time

from .stream import BATTERY_UNKNOWN, battery_state

RETENTION_SECONDS = 7 * 24 * 3600
MAX_SAMPLES_PER_DEVICE = 2000
DEFAULT_DEVICE_KEY = "default"
_SCHEMA_VERSION = 1


def normalize_device_key(device_id: str | None) -> str:
    """Normalize a device identifier (Bluetooth address or name) for storage."""
    if isinstance(device_id, str):
        cleaned = device_id.strip().upper()
        if cleaned:
            return cleaned
    return DEFAULT_DEVICE_KEY


def _sanitize_raw(value) -> int:
    if type(value) is int and (value == BATTERY_UNKNOWN or battery_state(value) is not None):
        return value
    return BATTERY_UNKNOWN


def _default_history_path() -> str:
    app_data = os.getenv("APPDATA") or os.path.expanduser("~")
    data_dir = os.path.join(app_data, "MiBudsClient")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "battery_history.json")


@dataclass(frozen=True)
class BatterySample:
    """Single timestamped battery snapshot with raw protocol bytes."""

    ts: float
    left: int
    right: int
    case: int
    gap: bool = False

    def to_dict(self) -> dict:
        item = {
            "ts": round(self.ts, 2),
            "l": self.left,
            "r": self.right,
            "c": self.case,
        }
        if self.gap:
            item["g"] = True
        return item

    @classmethod
    def from_dict(cls, data: dict) -> "BatterySample | None":
        if not isinstance(data, dict):
            return None
        ts = data.get("ts")
        if not isinstance(ts, (int, float)) or ts <= 0:
            return None
        left = _sanitize_raw(data.get("l", BATTERY_UNKNOWN))
        right = _sanitize_raw(data.get("r", BATTERY_UNKNOWN))
        case = _sanitize_raw(data.get("c", BATTERY_UNKNOWN))
        if left == BATTERY_UNKNOWN and right == BATTERY_UNKNOWN and case == BATTERY_UNKNOWN:
            return None
        return cls(ts=float(ts), left=left, right=right, case=case, gap=bool(data.get("g", False)))


class BatteryHistoryStore:
    """Thread-safe JSON-backed battery history store keyed by device."""

    def __init__(self, path: str | None = None):
        self._path = path or _default_history_path()
        self._lock = threading.RLock()
        self._devices: dict[str, list[BatterySample]] = {}
        self._disconnected: set[str] = set()
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self._path):
            return
        try:
            with open(self._path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception as exc:
            print(f"Failed to load battery history: {exc}")
            return
        if not isinstance(payload, dict):
            return
        raw_devices = payload.get("devices")
        if not isinstance(raw_devices, dict):
            return
        cutoff = time.time() - RETENTION_SECONDS
        for raw_key, raw_list in raw_devices.items():
            if not isinstance(raw_key, str) or not isinstance(raw_list, list):
                continue
            key = normalize_device_key(raw_key)
            parsed: list[BatterySample] = []
            for entry in raw_list:
                sample = BatterySample.from_dict(entry)
                if sample is not None and sample.ts >= cutoff:
                    parsed.append(sample)
            if parsed:
                parsed.sort(key=lambda item: item.ts)
                self._devices[key] = parsed[-MAX_SAMPLES_PER_DEVICE:]

    def _save(self) -> None:
        payload = {
            "version": _SCHEMA_VERSION,
            "devices": {
                key: [sample.to_dict() for sample in entries]
                for key, entries in self._devices.items()
                if entries
            },
        }
        try:
            directory = os.path.dirname(self._path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            tmp_path = f"{self._path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, separators=(",", ":"))
            os.replace(tmp_path, self._path)
        except Exception as exc:
            print(f"Failed to save battery history: {exc}")

    def mark_disconnected(self, device_id: str | None) -> None:
        """Mark the device as disconnected so the next sample starts a new segment."""
        key = normalize_device_key(device_id)
        with self._lock:
            self._disconnected.add(key)

    def record(
        self,
        device_id: str | None,
        left: int,
        right: int,
        case: int,
        *,
        ts: float | None = None,
    ) -> bool:
        """Append a sample if values changed or after a disconnect. Return True when stored."""
        left = _sanitize_raw(left)
        right = _sanitize_raw(right)
        case = _sanitize_raw(case)
        if left == BATTERY_UNKNOWN and right == BATTERY_UNKNOWN and case == BATTERY_UNKNOWN:
            return False

        key = normalize_device_key(device_id)
        now = float(ts) if ts is not None else time.time()

        with self._lock:
            entries = self._devices.setdefault(key, [])
            after_disconnect = key in self._disconnected
            if not after_disconnect and entries:
                last = entries[-1]
                if last.left == left and last.right == right and last.case == case:
                    return False

            gap = after_disconnect and bool(entries)
            self._disconnected.discard(key)
            entries.append(BatterySample(ts=now, left=left, right=right, case=case, gap=gap))

            cutoff = now - RETENTION_SECONDS
            if entries[0].ts < cutoff:
                entries = [item for item in entries if item.ts >= cutoff]
            if len(entries) > MAX_SAMPLES_PER_DEVICE:
                entries = entries[-MAX_SAMPLES_PER_DEVICE:]
            self._devices[key] = entries
            self._save()
            return True

    def samples(
        self,
        device_id: str | None,
        window_seconds: float | None = None,
        *,
        now: float | None = None,
    ) -> list[BatterySample]:
        """Return chronological samples for a device within the optional trailing window."""
        key = normalize_device_key(device_id)
        with self._lock:
            entries = list(self._devices.get(key, ()))
        if window_seconds is None:
            return entries
        ref = float(now) if now is not None else time.time()
        cutoff = ref - window_seconds
        return [item for item in entries if item.ts >= cutoff]

    def has_any_samples(self, device_id: str | None) -> bool:
        key = normalize_device_key(device_id)
        with self._lock:
            return bool(self._devices.get(key))

    def latest(self, device_id: str | None) -> BatterySample | None:
        key = normalize_device_key(device_id)
        with self._lock:
            entries = self._devices.get(key)
            return entries[-1] if entries else None

    def clear(self, device_id: str | None) -> None:
        key = normalize_device_key(device_id)
        with self._lock:
            changed = key in self._devices
            self._devices.pop(key, None)
            self._disconnected.discard(key)
            if changed:
                self._save()
