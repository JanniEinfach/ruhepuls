"""The pulse test: how often, and for how long, is a program pushed off the processor?

A thread with the highest normal priority does nothing but read the clock, pinned to the core
that handles most interrupts. If the clock jumps, something had the core in the meantime: a
driver (interrupt or DPC), the firmware or the scheduler. That is what people feel as a hitch.

The test runs in a process of its own so that nothing in this program can disturb it. It does not
measure input lag or frame rates, and it does not name the culprit; the driver trace does that.
"""

from __future__ import annotations

import ctypes
import gc
import sys
import time
from ctypes import wintypes
from typing import Any

from .stats import percentile

SECONDS = 20
LEAST_US = 10.0  # shorter jumps are the test itself
BUCKET_MS = 50  # one point of the curve
MAX_GAPS = 200_000
TIME_CRITICAL = 15
HIGH_PRIORITY_CLASS = 0x80
PROCESSOR_PERFORMANCE = 8
LEVELS_US = (25, 50, 100, 250, 500, 1000, 2000)


class _CoreTimes(ctypes.Structure):
    _fields_ = [
        ("idle", ctypes.c_int64),
        ("kernel", ctypes.c_int64),
        ("user", ctypes.c_int64),
        ("dpc", ctypes.c_int64),
        ("interrupt", ctypes.c_int64),
        ("interrupts", wintypes.ULONG),
    ]


def core_times() -> list[tuple[int, int, int]]:
    """Per logical processor: total time, time in DPCs and time in interrupts (100 ns units)."""
    count = ctypes.windll.kernel32.GetActiveProcessorCount(0)
    table = (_CoreTimes * count)()
    size = wintypes.ULONG()
    ctypes.windll.ntdll.NtQuerySystemInformation(PROCESSOR_PERFORMANCE, table, ctypes.sizeof(table), ctypes.byref(size))
    return [(core.kernel + core.user, core.dpc, core.interrupt) for core in table]


def load_between(first: list[tuple], second: list[tuple]) -> list[dict[str, float]]:
    """Share of each core that went into DPCs and interrupts, in percent."""
    rows = []
    for before, after in zip(first, second, strict=True):
        total = max(1, after[0] - before[0])
        rows.append(
            {
                "dpc": round(100 * (after[1] - before[1]) / total, 3),
                "interrupt": round(100 * (after[2] - before[2]) / total, 3),
            }
        )
    return rows


def busiest(rows: list[dict[str, float]]) -> int:
    return max(range(len(rows)), key=lambda index: rows[index]["dpc"] + rows[index]["interrupt"])


def watch(seconds: float, clock=time.perf_counter_ns) -> tuple[list[tuple[int, int]], int]:
    """Reads the clock without a break. Returns (moment, length) of every jump, in ns."""
    gaps: list[tuple[int, int]] = []
    least = int(LEAST_US * 1000)
    start = last = clock()
    end = start + int(seconds * 1e9)
    while last < end:
        now = clock()
        if now - last > least:
            gaps.append((last - start, now - last))
            if len(gaps) >= MAX_GAPS:
                break
        last = now
    return gaps, last - start


def summary(gaps: list[tuple[int, int]], length: int) -> dict[str, Any]:
    """Numbers and the curve for the window."""
    lengths = sorted(gap / 1000 for _, gap in gaps)
    points = [0.0] * max(1, length // (BUCKET_MS * 1_000_000) + 1)
    for moment, gap in gaps:
        index = min(len(points) - 1, moment // (BUCKET_MS * 1_000_000))
        points[index] = max(points[index], round(gap / 1000, 1))
    seconds = length / 1e9
    return {
        "seconds": round(seconds, 2),
        "longest_us": round(lengths[-1], 1) if lengths else 0.0,
        "p99_us": round(percentile(lengths, 99), 1) if lengths else 0.0,
        "lost_percent": round(100 * sum(lengths) / 1000 / (length / 1e6), 4),
        "levels": [
            {"us": level, "per_minute": round(sum(1 for gap in lengths if gap >= level) * 60 / seconds, 1)}
            for level in LEVELS_US
        ],
        "curve": points,
        "bucket_ms": BUCKET_MS,
    }


def run(seconds: float = SECONDS) -> dict[str, Any]:
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentThread.restype = wintypes.HANDLE
    kernel32.SetThreadAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    first = core_times()
    time.sleep(2)
    idle = load_between(first, core_times())
    core = busiest(idle)
    gc.disable()
    sys.setswitchinterval(100)
    thread = kernel32.GetCurrentThread()
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), HIGH_PRIORITY_CLASS)
    kernel32.SetThreadPriority(thread, TIME_CRITICAL)
    if core < 8 * ctypes.sizeof(ctypes.c_size_t):
        kernel32.SetThreadAffinityMask(thread, 1 << core)
    watch(0.2)  # warm up, so that loading code is not counted
    before = core_times()
    gaps, length = watch(seconds)
    cores = load_between(before, core_times())
    return {**summary(gaps, length), "core": core, "cores": cores}
