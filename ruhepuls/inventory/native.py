"""Facts that Windows gives faster or only through its C interfaces. Reads only."""

from __future__ import annotations

import ctypes
import struct
import subprocess
import time
from collections import Counter
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ..core import display, power, registry
from ..core.paths import WINDOWS
from ..core.powershell import NO_WINDOW

RELATION_CORE = 0
WDDM_2_7_CAPS = 70
ADAPTER_REGISTRY_INFO = 8
SMI_FIELDS = (
    "name",
    "driver_version",
    "pcie.link.gen.current",
    "pcie.link.gen.gpumax",
    "pcie.link.width.current",
    "pcie.link.width.max",
    "temperature.gpu",
    "utilization.gpu",
    "power.draw",
    "power.limit",
    "power.default_limit",
    "power.max_limit",
    "memory.total",
)


def boot_time() -> float:
    """When Windows was really started. Shutting down with fast startup does not count."""
    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_uint64
    return time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000


def core_classes() -> list[dict[str, int]]:
    """Cores per efficiency class. More than one class means performance and efficiency cores."""
    kernel32 = ctypes.windll.kernel32
    size = wintypes.DWORD(0)
    kernel32.GetLogicalProcessorInformationEx(RELATION_CORE, None, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    if not kernel32.GetLogicalProcessorInformationEx(RELATION_CORE, buffer, ctypes.byref(size)):
        return []
    classes: Counter[int] = Counter()
    position = 0
    while position < size.value:
        _, length = struct.unpack_from("<II", buffer, position)
        classes[buffer.raw[position + 9]] += 1  # EfficiencyClass follows the one-byte Flags field
        position += length
    return [{"class": level, "cores": count} for level, count in sorted(classes.items())]


def microcode() -> int | None:
    """Revision of the CPU microcode, as Windows sees it."""
    raw = registry.value("HKLM", r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "Update Revision")
    if not isinstance(raw, str) or len(raw) not in (8, 16):
        return None
    words = struct.unpack(f"<{len(raw) // 8}I", bytes.fromhex(raw))
    return words[-1] or words[0] or None


class _AdapterInfo(ctypes.Structure):
    _fields_ = [
        ("handle", wintypes.UINT),
        ("luid", wintypes.LARGE_INTEGER),
        ("sources", wintypes.ULONG),
        ("precise", wintypes.BOOL),
    ]
    _pack_ = 4


class _EnumAdapters(ctypes.Structure):
    _fields_ = [("count", wintypes.ULONG), ("adapters", ctypes.POINTER(_AdapterInfo))]


class _Query(ctypes.Structure):
    _fields_ = [
        ("handle", wintypes.UINT),
        ("type", ctypes.c_int),
        ("data", ctypes.c_void_p),
        ("size", wintypes.UINT),
    ]


def gpu_scheduling() -> list[dict[str, Any]]:
    """Does the driver offer hardware-accelerated GPU scheduling, and is it in use?"""
    gdi32 = ctypes.WinDLL("gdi32")
    listing = _EnumAdapters(0, None)
    if gdi32.D3DKMTEnumAdapters2(ctypes.byref(listing)) or not listing.count:
        return []
    adapters = (_AdapterInfo * listing.count)()
    listing.adapters = ctypes.cast(adapters, ctypes.POINTER(_AdapterInfo))
    if gdi32.D3DKMTEnumAdapters2(ctypes.byref(listing)):
        return []
    found = []
    for adapter in adapters[: listing.count]:
        names = ctypes.create_unicode_buffer(260 * 4)
        caps = wintypes.UINT(0)
        named = _ask(gdi32, adapter.handle, ADAPTER_REGISTRY_INFO, names)
        known = _ask(gdi32, adapter.handle, WDDM_2_7_CAPS, caps)
        gdi32.D3DKMTCloseAdapter(ctypes.byref(wintypes.UINT(adapter.handle)))
        if known:
            name = names.value if named else ""
            found.append({"name": name, "supported": bool(caps.value & 1), "enabled": bool(caps.value & 2)})
    return found


def _ask(gdi32: Any, handle: int, kind: int, box: Any) -> bool:
    query = _Query(handle, kind, ctypes.cast(ctypes.byref(box), ctypes.c_void_p), ctypes.sizeof(box))
    return gdi32.D3DKMTQueryAdapterInfo(ctypes.byref(query)) == 0


def nvidia() -> list[dict[str, Any]]:
    """Readings from nvidia-smi, which comes with every NVIDIA driver."""
    tool = Path(WINDOWS) / "System32" / "nvidia-smi.exe"
    if not tool.is_file():
        return []
    table = _run([str(tool), f"--query-gpu={','.join(SMI_FIELDS)}", "--format=csv,noheader,nounits"])
    bars = [
        next((_number(line.split(":")[1].split()[0]) for line in block.splitlines() if "Total" in line), None)
        for block in _run([str(tool), "-q", "-d", "MEMORY"]).split("BAR1 Memory Usage")[1:]
    ]
    cards = []
    for index, line in enumerate(filter(None, table.splitlines())):
        values = [_number(part.strip()) for part in line.split(",")]
        card = dict(zip(SMI_FIELDS, values, strict=False))
        cards.append({**card, "bar1_mb": bars[index] if index < len(bars) else None})
    return cards


def _run(command: list[str]) -> str:
    try:
        done = subprocess.run(command, capture_output=True, timeout=20, creationflags=NO_WINDOW, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def _number(text: str) -> Any:
    try:
        value = float(text)
    except ValueError:
        return None if text.startswith("[") else text
    return int(value) if value.is_integer() else value


def edid_range(monitor_id: str) -> dict[str, Any]:
    """Name and refresh range from the monitor's own data sheet (EDID)."""
    parts = monitor_id.split("#")
    if len(parts) < 3:
        return {}
    path = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{parts[1]}\{parts[2]}\Device Parameters"
    raw = registry.value("HKLM", path, "EDID")
    if not isinstance(raw, str) or len(raw) < 256:
        return {}
    data = bytes.fromhex(raw)
    facts: dict[str, Any] = {}
    for start in (54, 72, 90, 108):
        block = data[start : start + 18]
        if block[:3] != b"\0\0\0":
            continue
        if block[3] == 0xFD:
            offset = block[4]
            facts["min_hz"] = block[5] + (255 if offset & 1 else 0)
            facts["max_hz"] = block[6] + (255 if offset & 2 else 0)
        if block[3] == 0xFC:
            facts["name"] = block[5:].split(b"\n")[0].decode("cp437", "replace").strip()
    return facts


def screens() -> list[dict[str, Any]]:
    return [{**screen, "edid": edid_range(screen["monitor_id"])} for screen in display.monitors()]


def power_state() -> dict[str, Any]:
    def mains(pair: tuple[str, str]) -> int | None:
        try:
            return power.read_value({"scheme": active, "group": pair[0], "setting": pair[1]})
        except OSError:
            return None

    active = power.active()
    plans = power.schemes()
    return {
        "plan": active,
        "plan_name": plans.get(active, ""),
        "plans": plans,
        "aspm": mains(power.ASPM),
        "usb_suspend": mains(power.USB_SUSPEND),
    }
