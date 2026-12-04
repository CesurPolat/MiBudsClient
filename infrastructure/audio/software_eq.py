"""Cross-platform software-layer EQ (Equalizer APO on Windows, PipeWire on Linux)."""

from dataclasses import dataclass
import base64
import ctypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from app.i18n import message as m
from app.preferences import get_eq_apo_config_dir


@dataclass(frozen=True)
class SoftwareEqStatus:
    available: bool
    configured: bool
    active: bool
    backend: str
    detail: str = ""
    include_line: str = ""


def _atomic_write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.replace(tmp_path, path)


def _normalize_mac_hex(address: str | None) -> str:
    if not address:
        return ""
    return re.sub(r"[^0-9A-Fa-f]", "", address).upper()


class EqualizerApoBackend:
    """Windows software EQ via Equalizer APO's auto-reloading Include file."""

    name = "equalizer_apo"

    def __init__(self):
        self._active = False

    def _live_config_path(self) -> str:
        # Equalizer APO only watches its own ConfigPath directory for hot-reload.
        config_dir = self._find_apo_config_dir()
        if config_dir:
            return os.path.join(config_dir, "mibuds_eq.txt")
        base = os.getenv("PUBLIC") or os.getenv("ProgramData") or os.path.expanduser("~")
        return os.path.join(base, "MiBudsClient", "mibuds_eq.txt")

    def _find_apo_config_dir(self) -> str | None:
        override = get_eq_apo_config_dir()
        if override and os.path.isdir(override):
            return override
        if sys.platform.startswith("win"):
            try:
                import winreg
                for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(root, r"SOFTWARE\EqualizerAPO") as key:
                            value, _ = winreg.QueryValueEx(key, "ConfigPath")
                            if isinstance(value, str) and os.path.isdir(value):
                                return value
                    except OSError:
                        continue
            except Exception:
                pass
        for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.getenv(env_key)
            if base:
                candidate = os.path.join(base, "EqualizerAPO", "config")
                if os.path.isdir(candidate):
                    return candidate
        return None

    def _main_config_path(self) -> str | None:
        config_dir = self._find_apo_config_dir()
        if not config_dir:
            return None
        return os.path.join(config_dir, "config.txt")

    def _include_line(self) -> str:
        return "Include: mibuds_eq.txt"

    def _is_linked(self, main_config: str | None) -> bool:
        if not main_config or not os.path.isfile(main_config):
            return False
        target = os.path.normcase(os.path.normpath(self._live_config_path()))
        try:
            with open(main_config, "r", encoding="utf-8", errors="ignore") as fh:
                for raw in fh:
                    line = raw.strip()
                    if line.lower().startswith("include:"):
                        included = line[8:].strip().strip('"')
                        if not os.path.isabs(included):
                            included = os.path.join(os.path.dirname(main_config), included)
                        if os.path.normcase(os.path.normpath(included)) == target:
                            return True
        except OSError:
            return False
        return False

    def _is_live_writable(self) -> bool:
        live_path = self._live_config_path()
        if not os.path.isfile(live_path):
            return False
        try:
            with open(live_path, "r+", encoding="utf-8"):
                return True
        except OSError:
            return False

    def status(self) -> SoftwareEqStatus:
        main_config = self._main_config_path()
        include_line = self._include_line()
        if main_config is None:
            return SoftwareEqStatus(
                available=False,
                configured=False,
                active=False,
                backend=self.name,
                detail=m("eq.software_apo_missing"),
                include_line=include_line,
            )
        linked = self._is_linked(main_config) and self._is_live_writable()
        return SoftwareEqStatus(
            available=True,
            configured=linked,
            active=self._active and linked,
            backend=self.name,
            detail=m("eq.software_ready") if linked else m("eq.software_setup_needed"),
            include_line=include_line,
        )

    _STOCK_APO_LINES = {
        "preamp: -6 db",
        "include: example.txt",
        "graphiceq: 25 0; 40 0; 63 0; 100 0; 160 0; 250 0; 400 0; 630 0; 1000 0; 1600 0; 2500 0; 4000 0; 6300 0; 10000 0; 16000 0",
    }

    @classmethod
    def _clean_config_lines(cls, existing: list[str], include_line: str) -> list[str]:
        has_stock_example = any(
            line.strip().lower() == "include: example.txt" for line in existing
        )
        cleaned: list[str] = []
        for line in existing:
            stripped = line.strip().lower()
            if stripped.startswith("include:") and "mibuds_eq.txt" in stripped:
                continue
            if has_stock_example and stripped in cls._STOCK_APO_LINES:
                cleaned.append(f"# {line}")
                continue
            cleaned.append(line)
        cleaned.append(include_line)
        return cleaned

    def setup(self) -> tuple[bool, str]:
        main_config = self._main_config_path()
        if main_config is None:
            return False, m("eq.software_apo_missing")
        live_path = self._live_config_path()
        include_line = self._include_line()
        try:
            if not os.path.exists(live_path):
                with open(live_path, "w", encoding="utf-8") as fh:
                    fh.write("# Managed by MiBudsClient\n")
            with open(main_config, "r", encoding="utf-8", errors="ignore") as fh:
                existing = fh.read().splitlines()
            cleaned = self._clean_config_lines(existing, include_line)
            with open(main_config, "w", encoding="utf-8") as fh:
                fh.write("\n".join(cleaned) + "\n")
            return True, m("eq.software_ready")
        except PermissionError:
            if not sys.platform.startswith("win"):
                return False, m("eq.software_setup_needed")
            return self._elevated_link(main_config, live_path, include_line)
        except OSError as exc:
            return False, str(exc)

    def _elevated_link(self, main_config: str, live_path: str, include_line: str) -> tuple[bool, str]:
        escaped_path = main_config.replace("'", "''")
        escaped_live = live_path.replace("'", "''")
        escaped_line = include_line.replace("'", "''")
        ps_cmd = (
            f"$p='{escaped_path}'; $live='{escaped_live}'; "
            "if (-not (Test-Path $live)) { Set-Content -Path $live -Value '# Managed by MiBudsClient' -Encoding UTF8 }; "
            "& icacls $live /grant '*S-1-5-32-545:(M)' | Out-Null; "
            "$lines = @(Get-Content -Path $p -ErrorAction SilentlyContinue); "
            "$hasEx = ($lines | Where-Object { $_.Trim().ToLower() -eq 'include: example.txt' }).Count -gt 0; "
            "$stock = @('preamp: -6 db','include: example.txt','graphiceq: 25 0; 40 0; 63 0; 100 0; 160 0; 250 0; 400 0; 630 0; 1000 0; 1600 0; 2500 0; 4000 0; 6300 0; 10000 0; 16000 0'); "
            "$out = @(); "
            "foreach ($l in $lines) { "
            "  $t = $l.Trim().ToLower(); "
            "  if ($t -match '^include:.*mibuds_eq\\.txt') { continue } "
            "  if ($hasEx -and ($stock -contains $t)) { $out += ('# ' + $l); continue } "
            "  $out += $l "
            "}; "
            f"$out += '{escaped_line}'; "
            "Set-Content -Path $p -Value $out -Encoding UTF8"
        )
        encoded_cmd = base64.b64encode(ps_cmd.encode("utf-16le")).decode("ascii")
        try:
            res = ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                "powershell.exe",
                f"-NoProfile -WindowStyle Hidden -EncodedCommand {encoded_cmd}",
                None,
                0,
            )
            if res <= 32:
                return False, m("eq.software_setup_needed")
            for _ in range(100):
                time.sleep(0.25)
                if self._is_linked(main_config) and self._is_live_writable():
                    return True, m("eq.software_ready")
            return False, m("eq.software_setup_needed")
        except Exception as exc:
            return False, str(exc)

    def apply_bands(
        self,
        bands: tuple[tuple[int, float], ...],
        *,
        device_name: str | None = None,
        device_address: str | None = None,
    ) -> tuple[bool, str]:
        st = self.status()
        if not st.available:
            return False, st.detail
        if not st.configured:
            return False, m("eq.software_setup_needed")
        if not bands:
            return False, m("eq.invalid")

        pairs = "; ".join(f"{int(freq)} {float(gain):.1f}" for freq, gain in bands)
        lines = ["# Managed by MiBudsClient - do not edit manually"]
        clean_name = re.sub(r"[\r\n]+", " ", (device_name or "").strip())
        if clean_name:
            lines.append(f"Device: {clean_name}")
        else:
            lines.append("Device: all")
        lines.append(f"GraphicEQ: {pairs}")
        lines.append("")
        try:
            with open(self._live_config_path(), "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
            self._active = True
            return True, m("eq.software_applied")
        except OSError as exc:
            self._active = False
            return False, str(exc)

    def bypass(self) -> None:
        self._active = False
        live_path = self._live_config_path()
        if os.path.exists(live_path):
            try:
                with open(live_path, "w", encoding="utf-8") as fh:
                    fh.write("# Managed by MiBudsClient (bypassed)\n")
            except OSError:
                pass

    def stop(self) -> None:
        self.bypass()


class PipeWireEqBackend:
    """Linux software EQ via PipeWire's native biquad filter-chain."""

    name = "pipewire"
    _SINK_NAME = "mibuds_software_eq"

    def __init__(self):
        self._proc: subprocess.Popen | None = None
        self._previous_sink: str | None = None
        self._active = False

    def _config_path(self) -> str:
        base = os.getenv("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "MiBudsClient", "pipewire-eq.conf")

    @staticmethod
    def _has_pipewire() -> bool:
        return bool(shutil.which("pipewire") and shutil.which("pactl"))

    def status(self) -> SoftwareEqStatus:
        available = self._has_pipewire()
        if not available:
            return SoftwareEqStatus(
                available=False,
                configured=False,
                active=False,
                backend=self.name,
                detail=m("eq.software_pipewire_missing"),
            )
        running = self._proc is not None and self._proc.poll() is None
        return SoftwareEqStatus(
            available=True,
            configured=True,
            active=self._active and running,
            backend=self.name,
            detail=m("eq.software_ready"),
        )

    def setup(self) -> tuple[bool, str]:
        st = self.status()
        return st.available, st.detail

    @staticmethod
    def _pactl(*args: str) -> str:
        pactl = shutil.which("pactl")
        if not pactl:
            return ""
        try:
            res = subprocess.run(
                [pactl, *args],
                capture_output=True, text=True, timeout=3, check=False,
            )
            return res.stdout.strip() if res.returncode == 0 else ""
        except Exception:
            return ""

    def _resolve_target_sink(self, device_address: str | None, device_name: str | None) -> str | None:
        sinks_out = self._pactl("list", "short", "sinks")
        if not sinks_out:
            return None
        mac_hex = _normalize_mac_hex(device_address)
        name_cf = (device_name or "").strip().casefold()
        for line in sinks_out.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            sink_name = parts[1].strip()
            if sink_name == self._SINK_NAME:
                continue
            if mac_hex and mac_hex in re.sub(r"[^0-9A-Fa-f]", "", sink_name).upper():
                return sink_name
            if name_cf and name_cf in sink_name.casefold():
                return sink_name
        return None

    def _build_config(self, bands: tuple[tuple[int, float], ...], target_sink: str | None) -> str:
        nodes = []
        links = []
        total = len(bands)
        for idx, (freq, gain) in enumerate(bands):
            label = "bq_lowshelf" if idx == 0 else ("bq_highshelf" if idx == total - 1 else "bq_peaking")
            node_name = f"eq_band_{idx}"
            nodes.append(
                f"                    {{\n"
                f"                        type = builtin\n"
                f"                        name = {node_name}\n"
                f"                        label = {label}\n"
                f"                        control = {{ \"Freq\" = {float(freq):.1f} \"Q\" = 1.41 \"Gain\" = {float(gain):.1f} }}\n"
                f"                    }}"
            )
            if idx > 0:
                links.append(
                    f"                    {{ output = \"eq_band_{idx - 1}:Out\" input = \"{node_name}:In\" }}"
                )
        nodes_block = "\n".join(nodes)
        links_block = "\n".join(links)
        target_line = f'                    target.object = "{target_sink}"\n' if target_sink else ""
        return (
            "context.properties = {\n"
            "    log.level = 0\n"
            "}\n"
            "context.spa-libs = {\n"
            "    audio.convert.* = audioconvert/libspa-audioconvert\n"
            "    support.*       = support/libspa-support\n"
            "}\n"
            "context.modules = [\n"
            "    { name = libpipewire-module-protocol-native }\n"
            "    { name = libpipewire-module-client-node }\n"
            "    { name = libpipewire-module-adapter }\n"
            "    {\n"
            "        name = libpipewire-module-filter-chain\n"
            "        args = {\n"
            "            node.description = \"MiBudsClient Software EQ\"\n"
            "            media.name       = \"MiBudsClient Software EQ\"\n"
            "            filter.graph = {\n"
            "                nodes = [\n"
            f"{nodes_block}\n"
            "                ]\n"
            "                links = [\n"
            f"{links_block}\n"
            "                ]\n"
            "            }\n"
            "            audio.channels = 2\n"
            "            audio.position = [ FL FR ]\n"
            "            capture.props = {\n"
            f"                node.name   = \"{self._SINK_NAME}\"\n"
            "                media.class = Audio/Sink\n"
            "            }\n"
            "            playback.props = {\n"
            f"                node.name    = \"{self._SINK_NAME}_out\"\n"
            "                node.passive = true\n"
            f"{target_line}"
            "            }\n"
            "        }\n"
            "    }\n"
            "]\n"
        )

    def _stop_process(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def apply_bands(
        self,
        bands: tuple[tuple[int, float], ...],
        *,
        device_name: str | None = None,
        device_address: str | None = None,
    ) -> tuple[bool, str]:
        if not self._has_pipewire():
            return False, m("eq.software_pipewire_missing")
        if not bands:
            return False, m("eq.invalid")
        target_sink = self._resolve_target_sink(device_address, device_name)
        current_default = self._pactl("get-default-sink")
        if current_default and current_default != self._SINK_NAME:
            self._previous_sink = current_default

        config_path = self._config_path()
        try:
            _atomic_write(config_path, self._build_config(bands, target_sink))
            self._stop_process()
            self._proc = subprocess.Popen(
                [shutil.which("pipewire"), "-c", config_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            sink_ready = False
            for _ in range(10):
                time.sleep(0.15)
                if self._proc.poll() is not None:
                    self._active = False
                    return False, m("eq.software_unavailable")
                if self._SINK_NAME in self._pactl("list", "short", "sinks"):
                    self._pactl("set-default-sink", self._SINK_NAME)
                    sink_ready = True
                    break
            if not sink_ready:
                self._active = False
                self._stop_process()
                return False, m("eq.software_unavailable")
            self._active = True
            return True, m("eq.software_applied")
        except Exception as exc:
            self._active = False
            self._stop_process()
            return False, str(exc)

    def bypass(self) -> None:
        self._active = False
        self._stop_process()
        if self._previous_sink:
            self._pactl("set-default-sink", self._previous_sink)
            self._previous_sink = None

    def stop(self) -> None:
        self.bypass()


class SoftwareEqEngine:
    """Thread-safe facade over the platform software EQ backend."""

    def __init__(self, backend=None):
        self._lock = threading.Lock()
        if backend is not None:
            self._backend = backend
        elif sys.platform.startswith("win"):
            self._backend = EqualizerApoBackend()
        else:
            self._backend = PipeWireEqBackend()

    def status(self) -> SoftwareEqStatus:
        with self._lock:
            return self._backend.status()

    def setup(self) -> tuple[bool, str]:
        with self._lock:
            return self._backend.setup()

    def apply_bands(
        self,
        bands: tuple[tuple[int, float], ...],
        *,
        device_name: str | None = None,
        device_address: str | None = None,
    ) -> tuple[bool, str]:
        with self._lock:
            return self._backend.apply_bands(
                bands,
                device_name=device_name,
                device_address=device_address,
            )

    def bypass(self) -> None:
        with self._lock:
            self._backend.bypass()

    def stop(self) -> None:
        with self._lock:
            self._backend.stop()
