"""Which driver keeps the processor busy? A short kernel trace gives the answer.

Windows can log every interrupt (ISR) and deferred procedure call (DPC) together with the address
of the routine (Event Tracing for Windows). Matched with the list of loaded drivers this shows
how long each driver blocks a core. The trace needs administrator rights, changes no setting and
is deleted after it has been read.
"""

from __future__ import annotations

import bisect
import contextlib
import ctypes
import os
import struct
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ..core.paths import SYSTEM_DRIVE, WINDOWS, guid_bytes
from ..core.programs import file_texts
from .stats import percentile

SECONDS = 15
SESSION = "Ruhepuls driver trace"
SESSION_GUID = "7f2f1a4e-5f5d-4f7b-9a34-3c0f2c1d8e61"
PERF_INFO = uuid.UUID("ce1dbfb4-137e-4da6-87b0-3f59aa102cbc").bytes_le
IMAGE = uuid.UUID("2cb15d1d-5fc1-11d2-abe1-00a0c911f518").bytes_le
DPC_OPCODES, ISR_OPCODES, IMAGE_OPCODES = {66, 68, 69}, {50, 67}, {3, 10}
FLAG_IMAGE_LOAD, FLAG_DPC, FLAG_INTERRUPT = 0x4, 0x20, 0x40
MODE_SEQUENTIAL, MODE_SYSTEM_LOGGER = 0x1, 0x02000000
READ_EVENT_RECORD, READ_RAW_TIME = 0x10000000, 0x1000
WNODE_TRACED_GUID = 0x20000
STOP = 1
FILE_NAME_OFFSET = 56  # fixed part of an image event on 64-bit Windows
LONG_US = 100  # Microsoft asks drivers to stay below this
ABOUT = {"maker": "CompanyName", "about": "FileDescription", "version": "FileVersion"}

Report = Callable[[float, str], None]
Stopped = Callable[[], bool]


class _Properties(ctypes.Structure):
    _fields_ = [
        ("wnode_size", wintypes.ULONG),
        ("provider", wintypes.ULONG),
        ("history", ctypes.c_uint64),
        ("stamp", ctypes.c_int64),
        ("guid", ctypes.c_byte * 16),
        ("clock", wintypes.ULONG),
        ("flags", wintypes.ULONG),
        ("buffer_kb", wintypes.ULONG),
        ("least_buffers", wintypes.ULONG),
        ("most_buffers", wintypes.ULONG),
        ("largest_file", wintypes.ULONG),
        ("mode", wintypes.ULONG),
        ("flush", wintypes.ULONG),
        ("enable", wintypes.ULONG),
        ("age", wintypes.LONG),
        ("buffers", wintypes.ULONG),
        ("free", wintypes.ULONG),
        ("lost", wintypes.ULONG),
        ("written", wintypes.ULONG),
        ("log_lost", wintypes.ULONG),
        ("live_lost", wintypes.ULONG),
        ("thread", wintypes.HANDLE),
        ("file_offset", wintypes.ULONG),
        ("name_offset", wintypes.ULONG),
        ("name", wintypes.WCHAR * 128),
        ("file", wintypes.WCHAR * 512),
    ]


class _Header(ctypes.Structure):
    """EVENT_RECORD, as far as it is needed."""

    _fields_ = [
        ("size", wintypes.USHORT),
        ("type", wintypes.USHORT),
        ("flags", wintypes.USHORT),
        ("property", wintypes.USHORT),
        ("thread", wintypes.ULONG),
        ("process", wintypes.ULONG),
        ("stamp", ctypes.c_int64),
        ("provider", ctypes.c_ubyte * 16),
        ("id", wintypes.USHORT),
        ("version", ctypes.c_ubyte),
        ("channel", ctypes.c_ubyte),
        ("level", ctypes.c_ubyte),
        ("opcode", ctypes.c_ubyte),
        ("task", wintypes.USHORT),
        ("keyword", ctypes.c_uint64),
        ("cpu_time", ctypes.c_uint64),
        ("activity", ctypes.c_byte * 16),
        ("processor", wintypes.USHORT),
        ("logger", wintypes.USHORT),
        ("extended", wintypes.USHORT),
        ("length", wintypes.USHORT),
        ("extended_data", ctypes.c_void_p),
        ("data", ctypes.c_void_p),
        ("context", ctypes.c_void_p),
    ]


class _LogHeader(ctypes.Structure):
    _fields_ = [
        ("buffer_size", wintypes.ULONG),
        ("version", wintypes.ULONG),
        ("provider_version", wintypes.ULONG),
        ("processors", wintypes.ULONG),
        ("end", ctypes.c_int64),
        ("resolution", wintypes.ULONG),
        ("largest_file", wintypes.ULONG),
        ("mode", wintypes.ULONG),
        ("written", wintypes.ULONG),
        ("start_buffers", wintypes.ULONG),
        ("pointer_size", wintypes.ULONG),
        ("lost", wintypes.ULONG),
        ("mhz", wintypes.ULONG),
        ("logger_name", ctypes.c_void_p),
        ("file_name", ctypes.c_void_p),
        ("time_zone", ctypes.c_byte * 172),
        ("boot", ctypes.c_int64),
        ("frequency", ctypes.c_int64),
        ("begin", ctypes.c_int64),
        ("reserved", wintypes.ULONG),
        ("buffers_lost", wintypes.ULONG),
    ]


_Callback = ctypes.WINFUNCTYPE(None, ctypes.POINTER(_Header))


class _LogFile(ctypes.Structure):
    _fields_ = [
        ("file", wintypes.LPWSTR),
        ("logger", wintypes.LPWSTR),
        ("current", ctypes.c_int64),
        ("buffers_read", wintypes.ULONG),
        ("mode", wintypes.ULONG),
        ("event", ctypes.c_uint64 * 11),
        ("header", _LogHeader),
        ("buffer_callback", ctypes.c_void_p),
        ("buffer_size", wintypes.ULONG),
        ("filled", wintypes.ULONG),
        ("lost", wintypes.ULONG),
        ("callback", _Callback),
        ("kernel", wintypes.ULONG),
        ("context", ctypes.c_void_p),
    ]


_advapi32 = ctypes.WinDLL("advapi32")
_advapi32.OpenTraceW.restype = ctypes.c_uint64
_advapi32.OpenTraceW.argtypes = [ctypes.POINTER(_LogFile)]
_advapi32.ProcessTrace.argtypes = [
    ctypes.POINTER(ctypes.c_uint64),
    wintypes.ULONG,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_advapi32.CloseTrace.argtypes = [ctypes.c_uint64]
_advapi32.ControlTraceW.argtypes = [
    ctypes.c_uint64,
    wintypes.LPCWSTR,
    ctypes.POINTER(_Properties),
    wintypes.ULONG,
]


def _properties(file: Path) -> _Properties:
    box = _Properties(
        wnode_size=ctypes.sizeof(_Properties),
        clock=1,  # performance counter
        flags=WNODE_TRACED_GUID,
        buffer_kb=512,
        least_buffers=32,
        most_buffers=128,
        largest_file=512,
        mode=MODE_SEQUENTIAL | MODE_SYSTEM_LOGGER,
        flush=1,
        enable=FLAG_IMAGE_LOAD | FLAG_DPC | FLAG_INTERRUPT,
        name_offset=_Properties.name.offset,
        file_offset=_Properties.file.offset,
    )
    ctypes.memmove(box.guid, guid_bytes(SESSION_GUID), 16)
    box.file = str(file)
    return box


def record(file: Path, seconds: float, report: Report, stopped: Stopped) -> int:
    """Writes the trace file. Returns the number of events Windows could not keep up with."""
    _advapi32.ControlTraceW(0, SESSION, ctypes.byref(_properties(file)), STOP)  # left over from a crash
    handle = ctypes.c_uint64()
    code = _advapi32.StartTraceW(ctypes.byref(handle), SESSION, ctypes.byref(_properties(file)))
    if code:
        raise ctypes.WinError(code)
    start = time.monotonic()
    try:
        while (passed := time.monotonic() - start) < seconds and not stopped():
            report(0.85 * passed / seconds, "trace")
            time.sleep(0.2)
    finally:
        box = _properties(file)
        _advapi32.ControlTraceW(handle.value, None, ctypes.byref(box), STOP)
    return int(box.lost)


class _Reader:
    """Collects the two kinds of events from a trace file."""

    def __init__(self) -> None:
        self.images: list[tuple[int, int, str]] = []
        self.calls: list[tuple[int, int, int, bool]] = []  # routine, start, end, is interrupt
        self.processors: set[int] = set()

    def __call__(self, pointer: Any) -> None:
        event = pointer.contents
        provider, code = bytes(event.provider), event.opcode
        if provider == PERF_INFO and (code in DPC_OPCODES or code in ISR_OPCODES) and event.length >= 16:
            start, routine = struct.unpack("<QQ", ctypes.string_at(event.data, 16))
            self.calls.append((routine, start, event.stamp, code in ISR_OPCODES))
        elif provider == IMAGE and code in IMAGE_OPCODES and event.length > FILE_NAME_OFFSET:
            data = ctypes.string_at(event.data, event.length)
            base, size, process = struct.unpack_from("<QQI", data)
            if process == 0 or base >> 63:
                name = data[FILE_NAME_OFFSET:].decode("utf-16-le", "replace").split("\0")[0]
                self.images.append((base, size, name))


def read(file: Path) -> tuple[_Reader, int]:
    """Reads a trace file. Returns the events and the clock frequency."""
    reader = _Reader()
    keep = _Callback(reader)
    log = _LogFile(file=str(file), mode=READ_EVENT_RECORD | READ_RAW_TIME, callback=keep)
    handle = ctypes.c_uint64(_advapi32.OpenTraceW(ctypes.byref(log)))
    if handle.value == ctypes.c_uint64(-1).value:
        raise ctypes.WinError()
    try:
        code = _advapi32.ProcessTrace(ctypes.byref(handle), 1, None, None)
    finally:
        _advapi32.CloseTrace(handle)
    if code:
        raise ctypes.WinError(code)
    return reader, log.header.frequency


def evaluate(
    images: list[tuple[int, int, str]], calls: list[tuple[int, int, int, bool]], frequency: int
) -> dict[str, Any]:
    """Sums up the calls per driver."""
    drivers = sorted({(base, size, name) for base, size, name in images})
    starts = [base for base, _, _ in drivers]
    times: dict[str, dict[bool, list[float]]] = defaultdict(lambda: {False: [], True: []})
    for routine, start, end, interrupt in calls:
        index = bisect.bisect_right(starts, routine) - 1
        known = index >= 0 and routine < drivers[index][0] + drivers[index][1]
        times[drivers[index][2] if known else ""][interrupt].append(max(0, end - start) * 1e6 / frequency)
    moments = [end for _, _, end, _ in calls]
    seconds = (max(moments) - min(moments)) / frequency if len(moments) > 1 else 0.0
    rows = [_row(name, kinds, seconds) for name, kinds in times.items()]
    rows.sort(key=lambda row: row["total_ms"], reverse=True)
    return {"seconds": round(seconds, 2), "calls": len(calls), "drivers": rows}


def _row(name: str, kinds: dict[bool, list[float]], seconds: float) -> dict[str, Any]:
    both = sorted(kinds[False] + kinds[True])
    total = sum(both) / 1000
    return {
        "path": name,
        "file": name.rsplit("\\", 1)[-1] or "?",
        "dpcs": len(kinds[False]),
        "interrupts": len(kinds[True]),
        "total_ms": round(total, 2),
        "percent_of_core": round(total / 10 / seconds, 3) if seconds else None,
        "longest_us": round(both[-1], 1),
        "p99_us": round(percentile(both, 99), 1),
        "over_100us": sum(1 for value in both if value > LONG_US),
    }


def driver_file(name: str) -> str:
    """Kernel paths like \\SystemRoot\\... as a normal path."""
    path = name.replace("\\??\\", "")
    if path.lower().startswith("\\systemroot"):
        return WINDOWS + path[len("\\systemroot") :]
    device = ctypes.create_unicode_buffer(512)
    if ctypes.windll.kernel32.QueryDosDeviceW(SYSTEM_DRIVE[:2], device, 512) and path.startswith(device.value):
        return SYSTEM_DRIVE[:2] + path[len(device.value) :]
    if path.startswith("\\Windows"):
        return SYSTEM_DRIVE[:2] + path
    return path if ":" in path else rf"{WINDOWS}\System32\drivers\{path.rsplit(chr(92), 1)[-1]}"


def run(folder: Path, report: Report, stopped: Stopped, seconds: float = SECONDS) -> dict[str, Any]:
    """Complete test. Runs in the helper with administrator rights."""
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"trace-{uuid.uuid4().hex}.etl"
    try:
        lost = record(file, seconds, report, stopped)
        report(0.9, "evaluate")
        reader, frequency = read(file)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(file)
    result = evaluate(reader.images, reader.calls, frequency)
    for row in result["drivers"][:25]:
        row.update(file_texts(driver_file(row["path"]), ABOUT) if row["path"] else {})
    return {**result, "lost_events": lost}
