"""Bounded SDP lookup through Windows Winsock or Linux BlueZ (no BT packages).

The PowerShell child isolates blocking native SDP calls so cancellation kills
and reaps the actual query, including WSALookupServiceBegin. Works when frozen.
"""
import base64
import errno
import hashlib
import re
import socket
import struct
import subprocess
import sys
import time
from uuid import UUID
import xml.etree.ElementTree as ET


class ConnectionCancelled(OSError):
    pass


SERVICE_UUIDS = (
    "0000fd2d-0000-1000-8000-00805f9b34fb",
    "00001101-0000-1000-8000-008584d01810",
    "00001101-0000-1000-8000-00805f9b34fb",
)

# WSAQUERYSETW uses native pointer alignment; SOCKADDR_BTH uses pack(1).
_WINDOWS_SDP_CS = r'''
using System;
using System.Runtime.InteropServices;
public static class MiBudsSdp {
 [StructLayout(LayoutKind.Sequential, Pack=1)]
 struct Bth { public ushort family; public ulong address; public Guid service; public uint port; }
 [StructLayout(LayoutKind.Sequential)]
 struct Addr { public IntPtr ptr; public int length; }
 [StructLayout(LayoutKind.Sequential)]
 struct Cs { public Addr local; public Addr remote; public int type; public int protocol; }
 [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
 struct Query {
  public uint size; public IntPtr name; public IntPtr service; public IntPtr version;
  public IntPtr comment; public uint ns; public IntPtr provider;
  [MarshalAs(UnmanagedType.LPWStr)] public string context;
  public uint protocols; public IntPtr protocolList; public IntPtr query;
  public uint addresses; public IntPtr addressList; public uint flags; public IntPtr blob;
 }
 [DllImport("ws2_32.dll")] static extern int WSAStartup(ushort v, IntPtr data);
 [DllImport("ws2_32.dll")] static extern int WSACleanup();
 [DllImport("ws2_32.dll")] static extern int WSAGetLastError();
 [DllImport("ws2_32.dll", CharSet=CharSet.Unicode)] static extern int WSAAddressToStringW(ref Bth a, uint n, IntPtr info, System.Text.StringBuilder s, ref uint len);
 [DllImport("ws2_32.dll", CharSet=CharSet.Unicode)] static extern int WSALookupServiceBeginW(ref Query q, uint flags, out IntPtr handle);
 [DllImport("ws2_32.dll", CharSet=CharSet.Unicode)] static extern int WSALookupServiceNextW(IntPtr handle, uint flags, ref uint size, IntPtr result);
 [DllImport("ws2_32.dll")] static extern int WSALookupServiceEnd(IntPtr handle);
 static Exception Error() { return new System.ComponentModel.Win32Exception(WSAGetLastError()); }
 public static int Resolve(string mac, string uuid) {
  string all = ResolveAll(mac, uuid);
  if (string.IsNullOrEmpty(all) || all == "0") return 0;
  int idx = all.IndexOf(',');
  return int.Parse(idx >= 0 ? all.Substring(0, idx) : all);
 }
 public static string ResolveAll(string mac, string uuid) {
  IntPtr data=Marshal.AllocHGlobal(512), guid=Marshal.AllocHGlobal(16), handle=IntPtr.Zero;
  bool started=false;
  var ports=new System.Collections.Generic.List<int>();
  try {
   int err=WSAStartup(0x202,data); if(err!=0) throw new System.ComponentModel.Win32Exception(err); started=true;
   ulong address=Convert.ToUInt64(mac.Replace(":",""),16);
   Bth peer=new Bth { family=32, address=address };
   var context=new System.Text.StringBuilder(128); uint length=128;
   if(WSAAddressToStringW(ref peer,(uint)Marshal.SizeOf(typeof(Bth)),IntPtr.Zero,context,ref length)!=0) throw Error();
   Marshal.StructureToPtr(new Guid(uuid),guid,false);
   Query query=new Query { size=(uint)Marshal.SizeOf(typeof(Query)), service=guid, ns=16, context=context.ToString() };
   if(WSALookupServiceBeginW(ref query,0x1000,out handle)!=0) {
    int code=WSAGetLastError(); if(code==10108 || code==10110 || code==10102) return "0"; throw new System.ComponentModel.Win32Exception(code);
   }
   uint capacity=4096;
   while(true) {
    IntPtr buffer=Marshal.AllocHGlobal((int)capacity);
    try {
     Marshal.WriteInt32(buffer,Marshal.SizeOf(typeof(Query)));
     uint size=capacity;
     if(WSALookupServiceNextW(handle,0x100,ref size,buffer)!=0) {
      int code=WSAGetLastError();
      if(code==10014 && size>capacity && size<=1048576) { capacity=size; continue; }
      if(code==10110 || code==10102 || code==10108) break;
      throw new System.ComponentModel.Win32Exception(code);
     }
     Query result=(Query)Marshal.PtrToStructure(buffer,typeof(Query));
     for(int i=0;i<result.addresses;i++) {
      Cs cs=(Cs)Marshal.PtrToStructure(IntPtr.Add(result.addressList,i*Marshal.SizeOf(typeof(Cs))),typeof(Cs));
      // Windows providers may report the endpoint in LocalAddr or RemoteAddr.
      foreach(Addr a in new Addr[] {cs.remote,cs.local}) {
       if(a.ptr==IntPtr.Zero || a.length<Marshal.SizeOf(typeof(Bth))) continue;
       Bth endpoint=(Bth)Marshal.PtrToStructure(a.ptr,typeof(Bth));
       if(endpoint.family==32 && endpoint.address==address && endpoint.port>=1 && endpoint.port<=30 && cs.protocol==3) {
        int port=(int)endpoint.port;
        if(!ports.Contains(port)) ports.Add(port);
       }
      }
     }
    } finally { Marshal.FreeHGlobal(buffer); }
   }
   return ports.Count==0 ? "0" : string.Join(",", ports);
  } finally {
   if(handle!=IntPtr.Zero) WSALookupServiceEnd(handle);
   if(started) WSACleanup(); Marshal.FreeHGlobal(guid); Marshal.FreeHGlobal(data);
  }
 }
}
'''.strip()

_WINDOWS_SDP_HASH = hashlib.sha256(_WINDOWS_SDP_CS.encode("utf-8")).hexdigest()[:12]

_WINDOWS_LOAD_BLOCK = (
    "$ErrorActionPreference = 'Stop'\n"
    "try {\n"
    "$src = @'\n"
    + _WINDOWS_SDP_CS
    + "\n'@\n"
    "$base = [Environment]::GetFolderPath('LocalApplicationData')\n"
    "if (-not $base) { $base = [IO.Path]::GetTempPath() }\n"
    "$dir = [IO.Path]::Combine($base, 'MiBudsClient', 'sdp_cache')\n"
    f"$dll = [IO.Path]::Combine($dir, 'MiBudsSdp_{_WINDOWS_SDP_HASH}.dll')\n"
    "$loaded = $false\n"
    "$tmp = $null\n"
    "try {\n"
    " if (Test-Path -LiteralPath $dll) {\n"
    "  try {\n"
    "   Add-Type -Path $dll\n"
    "   $loaded = $true\n"
    "  } catch {\n"
    "   Remove-Item -LiteralPath $dll -Force -ErrorAction SilentlyContinue\n"
    "  }\n"
    " }\n"
    " if (-not $loaded) {\n"
    "  [IO.Directory]::CreateDirectory($dir) | Out-Null\n"
    f"  $tmp = [IO.Path]::Combine($dir, \"MiBudsSdp_{_WINDOWS_SDP_HASH}.$PID.dll\")\n"
    "  Add-Type -TypeDefinition $src -OutputAssembly $tmp -OutputType Library\n"
    "  if (-not (Test-Path -LiteralPath $dll)) {\n"
    "   Move-Item -LiteralPath $tmp -Destination $dll -Force\n"
    "  } else {\n"
    "   Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue\n"
    "  }\n"
    "  Add-Type -Path $dll\n"
    "  $loaded = $true\n"
    " }\n"
    "} catch {\n"
    " if ($tmp -and (Test-Path -LiteralPath $tmp)) {\n"
    "  Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue\n"
    " }\n"
    "}\n"
    "if (-not $loaded) {\n"
    " Add-Type -TypeDefinition $src\n"
    "}\n"
)

_WINDOWS_QUERY = (
    _WINDOWS_LOAD_BLOCK
    + "[MiBudsSdp]::Resolve('__ADDRESS__', '__UUID__')\n"
    "} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }\n"
)

_WINDOWS_BATCH_QUERY = (
    _WINDOWS_LOAD_BLOCK
    + "foreach ($u in @(__UUIDS__)) {\n"
    " try {\n"
    "  $ch = [MiBudsSdp]::ResolveAll('__ADDRESS__', $u)\n"
    "  [Console]::Out.WriteLine(\"$u=$ch\")\n"
    " } catch {\n"
    "  $msg = $_.Exception.Message -replace '[\\r\\n]+', ' '\n"
    "  [Console]::Out.WriteLine(\"$u=ERR:$msg\")\n"
    " }\n"
    "}\n"
    "} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }\n"
)


class PlatformBackend:
    @property
    def resolution_source(self):
        return "linux_sdp" if sys.platform.startswith("linux") else "windows_sdp"

    @property
    def supports_batch_sdp(self):
        return sys.platform == "win32"

    def _run_windows_powershell(self, script, timeout, cancel):
        deadline = time.monotonic() + timeout
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        with subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=0x08000000,
        ) as process:
            try:
                while True:
                    if cancel.is_set():
                        raise ConnectionCancelled("SDP lookup cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("SDP lookup timed out")
                    try:
                        output, error = process.communicate(timeout=min(0.05, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if process.returncode:
                    raise OSError("Windows SDP query failed: " + error.decode(errors="replace").strip())
                return output
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()

    def resolve_rfcomm_channels(self, address, service_uuids, timeout, cancel):
        """Resolve multiple service UUIDs in a single Windows PowerShell invocation."""
        if sys.platform != "win32":
            return {str(UUID(u)): self.resolve_rfcomm_channel(address, u, timeout, cancel) for u in service_uuids}
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", address):
            raise ValueError("Invalid Bluetooth address")
        normalized = [str(UUID(u)) for u in service_uuids]
        if not normalized:
            return {}
        uuids_literal = ", ".join(f"'{u}'" for u in normalized)
        script = _WINDOWS_BATCH_QUERY.replace("__ADDRESS__", address).replace("__UUIDS__", uuids_literal)
        output = self._run_windows_powershell(script, timeout, cancel)
        results = {}
        for raw_line in output.decode(errors="replace").splitlines():
            line = raw_line.strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip().lower()
            if key not in normalized:
                continue
            val = val.strip()
            if val.startswith("ERR:"):
                results[key] = OSError("Windows SDP query failed: " + val[4:].strip())
                continue
            raw_parts = [part.strip() for part in val.split(",") if part.strip()]
            channels = []
            invalid = False
            for part in raw_parts:
                ch = int(part)
                if ch == 0:
                    continue
                if 1 <= ch <= 30:
                    if ch not in channels:
                        channels.append(ch)
                else:
                    invalid = True
                    break
            if invalid:
                results[key] = OSError("Invalid SDP RFCOMM channel")
            elif not channels:
                results[key] = None
            elif len(channels) == 1:
                results[key] = channels[0]
            elif key == SERVICE_UUIDS[2]:
                results[key] = tuple(channels)
            else:
                results[key] = channels[0]
        return {u: results.get(u, None) for u in normalized}

    def resolve_rfcomm_channel(self, address, service_uuid, timeout, cancel):
        if sys.platform != "win32" and not sys.platform.startswith("linux"):
            return None
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", address):
            raise ValueError("Invalid Bluetooth address")
        service_uuid = str(UUID(service_uuid))
        if sys.platform.startswith("linux"):
            return self._resolve_linux_channel(address, service_uuid, timeout, cancel)
        script = _WINDOWS_QUERY.replace("__ADDRESS__", address).replace("__UUID__", service_uuid)
        output = self._run_windows_powershell(script, timeout, cancel)
        channel = int(output.strip())
        if channel == 0:
            return None
        if not 1 <= channel <= 30:
            raise OSError("Invalid SDP RFCOMM channel")
        return channel

    def _resolve_linux_channel(self, address, service_uuid, timeout, cancel):
        deadline = time.monotonic() + timeout
        if cancel.is_set():
            raise ConnectionCancelled("SDP lookup cancelled")
        if timeout <= 0:
            raise TimeoutError("SDP lookup timed out")
        # Search Bluetooth-base UUIDs directly, including services that are not
        # in the public browse group. sdptool search cannot accept an arbitrary
        # vendor 128-bit UUID, so browse this peer for those and match locally.
        # No RFCOMM channels are probed and no other Bluetooth peers are scanned.
        if service_uuid[8:] == "-0000-1000-8000-00805f9b34fb":
            command = ["sdptool", "search", "--bdaddr", address, "--xml",
                       f"0x{int(service_uuid[:8], 16):x}"]
        else:
            command = ["sdptool", "browse", "--xml", address]
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except FileNotFoundError as error:
            return self._resolve_linux_l2cap_sdp(address, service_uuid, deadline, cancel, cause=error)
        with process:
            try:
                while True:
                    if cancel.is_set():
                        raise ConnectionCancelled("SDP lookup cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Linux SDP lookup timed out")
                    try:
                        output, error = process.communicate(timeout=min(0.05, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if cancel.is_set():
                    raise ConnectionCancelled("SDP lookup cancelled")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Linux SDP lookup timed out")
                if process.returncode:
                    raise OSError("Linux SDP query failed: " + error.decode(errors="replace").strip())
                # Some sdptool versions report failed browse requests on stderr
                # while returning zero. Do not present those as empty catalogs.
                if error.strip():
                    raise OSError("Linux SDP query reported: " + error.decode(errors="replace").strip())
                return _linux_record_channel(output, service_uuid)
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()

    def _resolve_linux_l2cap_sdp(self, address, service_uuid, deadline, cancel, *, cause=None):
        """Query the peer's SDP server directly over L2CAP PSM 0x0001 when sdptool is absent."""
        if not hasattr(socket, "AF_BLUETOOTH") or not hasattr(socket, "BTPROTO_L2CAP"):
            raise OSError("Linux SDP discovery requires BlueZ's sdptool") from cause
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        try:
            if cancel.is_set():
                raise ConnectionCancelled("SDP lookup cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Linux SDP lookup timed out")
            sock.settimeout(min(1.0, remaining))
            try:
                sock.connect((address, 0x0001))
            except socket.timeout as exc:
                raise TimeoutError("Linux SDP lookup timed out") from exc

            attr_lists = bytearray()
            cont_state = b"\x00"
            for tx_id in range(1, 17):
                if cancel.is_set():
                    raise ConnectionCancelled("SDP lookup cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Linux SDP lookup timed out")
                request = _encode_sdp_search_attr_request(tx_id, service_uuid, cont_state)
                sock.settimeout(min(0.2, remaining))
                sock.sendall(request)
                while True:
                    if cancel.is_set():
                        raise ConnectionCancelled("SDP lookup cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Linux SDP lookup timed out")
                    sock.settimeout(min(0.1, remaining))
                    try:
                        response = sock.recv(4096)
                        break
                    except socket.timeout:
                        continue
                chunk, cont_state = _parse_sdp_search_attr_response(response, tx_id)
                attr_lists.extend(chunk)
                if cont_state == b"\x00":
                    break
            else:
                raise OSError("Linux L2CAP SDP response exceeded continuation limit")
            return _linux_l2cap_record_channel(bytes(attr_lists), service_uuid)
        finally:
            sock.close()

    def create_rfcomm_socket(self):
        if not hasattr(socket, "AF_BLUETOOTH") or not hasattr(socket, "BTPROTO_RFCOMM"):
            raise OSError(
                errno.EAFNOSUPPORT,
                "Python socket module was built without Bluetooth RFCOMM support (AF_BLUETOOTH)",
            )
        return socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)


def _sdp_uuid(value):
    """Expand only standard short UUIDs; preserve vendor-specific 128-bit IDs."""
    if re.fullmatch(r"(?:0x)?[0-9a-fA-F]{1,8}", value):
        short = int(value, 16)
        return str(UUID(f"{short:08x}-0000-1000-8000-00805f9b34fb"))
    return str(UUID(value))


def _linux_record_channel(output, service_uuid):
    """Read RFCOMM only from the exact service's own ProtocolDescriptorList."""
    # BlueZ emits separate XML documents, with optional human-readable headers.
    # Parse each record independently, so channels cannot cross record bounds.
    records = re.findall(rb"<record\b[^>]*>.*?</record\s*>", output, re.DOTALL)
    if output.count(b"<record") != len(records):
        raise OSError("Incomplete Linux SDP XML records")
    channels = set()
    for raw in records:
        try:
            record = ET.fromstring(raw)
            attributes = {int(attr.attrib["id"], 0): attr for attr in record.findall("attribute")}
            services = []
            for attribute_id in (0x0001, 0x0003):  # ServiceClassIDList, ServiceID
                attr = attributes.get(attribute_id)
                if attr is not None:
                    for node in attr.iter("uuid"):
                        try:
                            services.append(_sdp_uuid(node.attrib["value"]))
                        except (KeyError, ValueError):
                            continue
        except (ET.ParseError, KeyError, ValueError):
            # Ignore malformed unrelated records from `sdptool browse --xml`.
            continue
        if service_uuid not in services:
            continue
        try:
            protocols = attributes.get(0x0004)
            if protocols is None:
                continue
            for descriptor in protocols.findall("./sequence/sequence"):
                fields = list(descriptor)
                if not fields or fields[0].tag != "uuid":
                    continue
                if _sdp_uuid(fields[0].attrib["value"]) != "00000003-0000-1000-8000-00805f9b34fb":
                    continue
                if len(fields) != 2 or fields[1].tag != "uint8":
                    raise ValueError("Invalid RFCOMM descriptor")
                channel = int(fields[1].attrib["value"], 0)
                if not 1 <= channel <= 30:
                    raise ValueError("Invalid RFCOMM channel")
                channels.add(channel)
        except (KeyError, ValueError) as error:
            raise OSError("Invalid Linux SDP service record") from error
    if len(channels) > 1:
        raise OSError("Ambiguous RFCOMM channels for the requested service UUID")
    return next(iter(channels), None)


def _encode_sdp_search_attr_request(tx_id: int, service_uuid: str, cont_state: bytes = b"\x00") -> bytes:
    """Build an SDP_ServiceSearchAttributeRequest PDU (0x06) for one exact UUID."""
    parsed = UUID(service_uuid)
    norm = str(parsed)
    if norm[8:] == "-0000-1000-8000-00805f9b34fb" and int(norm[:8], 16) <= 0xFFFF:
        short = int(norm[:8], 16)
        uuid_elem = struct.pack("!BH", 0x19, short)
    else:
        uuid_elem = b"\x1c" + parsed.bytes
    service_pattern = bytes([0x35, len(uuid_elem)]) + uuid_elem
    max_attr_bytes = struct.pack("!H", 4096)
    # Request ServiceClassIDList (0x0001), ServiceID (0x0003), ProtocolDescriptorList (0x0004).
    attr_id_list = bytes.fromhex("35 09 09 00 01 09 00 03 09 00 04")
    params = service_pattern + max_attr_bytes + attr_id_list + cont_state
    return struct.pack("!BHH", 0x06, tx_id, len(params)) + params


def _parse_sdp_search_attr_response(response: bytes, expected_tx_id: int) -> tuple[bytes, bytes]:
    """Validate an SDP_ServiceSearchAttributeResponse PDU (0x07) and return (attr_bytes, cont_state)."""
    if len(response) < 7:
        raise OSError("Truncated Linux L2CAP SDP response")
    pdu_id, resp_tx_id, param_len = struct.unpack("!BHH", response[:5])
    if pdu_id == 0x01:
        err_code = struct.unpack("!H", response[5:7])[0] if len(response) >= 7 else 0
        raise OSError(f"Linux L2CAP SDP error response (code=0x{err_code:04x})")
    if pdu_id != 0x07 or resp_tx_id != expected_tx_id:
        raise OSError("Unexpected Linux L2CAP SDP response PDU or transaction ID")
    params = response[5:5 + param_len]
    if len(params) < 3:
        raise OSError("Truncated Linux L2CAP SDP parameters")
    attr_count = struct.unpack("!H", params[:2])[0]
    if 2 + attr_count >= len(params):
        raise OSError("Invalid Linux L2CAP SDP attribute list length")
    attr_bytes = params[2:2 + attr_count]
    cont_len = params[2 + attr_count]
    if cont_len > 16 or 3 + attr_count + cont_len > len(params):
        raise OSError("Invalid Linux L2CAP SDP continuation state")
    cont_state = params[2 + attr_count:3 + attr_count + cont_len]
    return attr_bytes, cont_state


def _decode_sdp_element(buf: bytes, offset: int = 0) -> tuple[tuple[str, object], int]:
    """Decode one Bluetooth SDP Data Element at offset -> ((kind, value), next_offset)."""
    if offset >= len(buf):
        raise ValueError("Unexpected end of SDP data element")
    header = buf[offset]
    offset += 1
    type_desc = header >> 3
    size_idx = header & 0x07
    if type_desc == 0 and size_idx == 0:
        return ("nil", None), offset
    if size_idx <= 4:
        size = 1 << size_idx
    elif size_idx == 5:
        if offset + 1 > len(buf):
            raise ValueError("Truncated SDP 1-byte length")
        size = buf[offset]
        offset += 1
    elif size_idx == 6:
        if offset + 2 > len(buf):
            raise ValueError("Truncated SDP 2-byte length")
        size = struct.unpack("!H", buf[offset:offset + 2])[0]
        offset += 2
    else:
        if offset + 4 > len(buf):
            raise ValueError("Truncated SDP 4-byte length")
        size = struct.unpack("!I", buf[offset:offset + 4])[0]
        offset += 4
    if offset + size > len(buf):
        raise ValueError("Truncated SDP element payload")
    payload = buf[offset:offset + size]
    end = offset + size
    if type_desc == 1:  # Unsigned int
        return ("uint", int.from_bytes(payload, "big")), end
    if type_desc == 2:  # Signed int
        return ("int", int.from_bytes(payload, "big", signed=True)), end
    if type_desc == 3:  # UUID
        if size == 2:
            val = f"{int.from_bytes(payload, 'big'):08x}-0000-1000-8000-00805f9b34fb"
        elif size == 4:
            val = f"{int.from_bytes(payload, 'big'):08x}-0000-1000-8000-00805f9b34fb"
        elif size == 16:
            val = str(UUID(bytes=payload))
        else:
            raise ValueError("Invalid SDP UUID size")
        return ("uuid", val), end
    if type_desc in (6, 7):  # DES / DEA sequence
        items = []
        pos = 0
        while pos < len(payload):
            item, pos = _decode_sdp_element(payload, pos)
            items.append(item)
        return ("seq", items), end
    return ("raw", payload), end


def _collect_sdp_uuids(elem: tuple[str, object]) -> list[str]:
    kind, val = elem
    if kind == "uuid":
        return [val]
    if kind == "seq":
        out = []
        for child in val:
            out.extend(_collect_sdp_uuids(child))
        return out
    return []


def _linux_l2cap_record_channel(attr_lists_bytes: bytes, service_uuid: str):
    """Extract RFCOMM channel(s) from binary SDP AttributeLists for exact service_uuid."""
    if not attr_lists_bytes:
        return None
    try:
        (kind, records), end = _decode_sdp_element(attr_lists_bytes, 0)
        if kind != "seq" or end != len(attr_lists_bytes):
            raise ValueError("Invalid top-level SDP AttributeLists")
    except ValueError as error:
        raise OSError("Invalid Linux L2CAP SDP service record") from error

    channels = []
    for rec_kind, rec_items in records:
        if rec_kind != "seq" or len(rec_items) % 2 != 0:
            continue
        attrs = {}
        for i in range(0, len(rec_items), 2):
            k_type, k_val = rec_items[i]
            if k_type == "uint":
                attrs[k_val] = rec_items[i + 1]
        services = []
        for attr_id in (0x0001, 0x0003):
            if attr_id in attrs:
                services.extend(_collect_sdp_uuids(attrs[attr_id]))
        if service_uuid not in services:
            continue
        proto = attrs.get(0x0004)
        if proto is None or proto[0] != "seq":
            continue
        for desc_kind, desc_fields in proto[1]:
            if desc_kind != "seq" or not desc_fields:
                continue
            if desc_fields[0] != ("uuid", "00000003-0000-1000-8000-00805f9b34fb"):
                continue
            if len(desc_fields) != 2 or desc_fields[1][0] != "uint":
                raise OSError("Invalid Linux L2CAP SDP RFCOMM descriptor")
            channel = desc_fields[1][1]
            if not 1 <= channel <= 30:
                raise OSError("Invalid Linux L2CAP SDP RFCOMM channel")
            if channel not in channels:
                channels.append(channel)
    if not channels:
        return None
    if len(channels) > 1:
        if service_uuid == SERVICE_UUIDS[2]:
            return tuple(channels)
        raise OSError("Ambiguous RFCOMM channels for the requested service UUID")
    return channels[0]
