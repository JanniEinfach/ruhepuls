"""Network test: the way to the router, the way to the internet, and what happens under load.

Three different things are kept apart, because tweak guides mix them up: the delay inside the
home network, the delay to a server far away, and the extra delay once the line is busy
("bufferbloat"), which no Windows setting can repair but a router can.
"""

from __future__ import annotations

import ctypes
import ipaddress
import socket
import ssl
import struct
import threading
import time
import urllib.request
from collections.abc import Callable
from ctypes import wintypes
from itertools import pairwise
from typing import Any

from .stats import mean, percentile

SERVERS = ("1.1.1.1", "8.8.8.8")
NO_GATEWAY = "0.0.0.0"  # noqa: S104 - what Windows reports for direct connections, nothing is opened
LOAD_HOST = "https://speed.cloudflare.com"
LOAD_SECONDS = 8
LOAD_THREADS = 4
CHUNK = 25_000_000
PAUSE = 0.05

Report = Callable[[float, str], None]
Stopped = Callable[[], bool]


class _Reply(ctypes.Structure):
    _fields_ = [
        ("address", wintypes.ULONG),
        ("status", wintypes.ULONG),
        ("time", wintypes.ULONG),
        ("size", wintypes.USHORT),
        ("reserved", wintypes.USHORT),
        ("data", ctypes.c_void_p),
        ("ttl", ctypes.c_ubyte),
        ("tos", ctypes.c_ubyte),
        ("flags", ctypes.c_ubyte),
        ("options_size", ctypes.c_ubyte),
        ("options", ctypes.c_void_p),
    ]


class Pinger:
    """ICMP echo through the Windows API. Needs no administrator rights."""

    def __init__(self, address: str) -> None:
        self.number = struct.unpack("<I", ipaddress.IPv4Address(address).packed)[0]
        self.dll = ctypes.WinDLL("iphlpapi", use_last_error=True)
        self.dll.IcmpCreateFile.restype = wintypes.HANDLE
        self.dll.IcmpSendEcho.argtypes = [
            wintypes.HANDLE,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.WORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        self.handle = self.dll.IcmpCreateFile()
        self.payload = ctypes.create_string_buffer(b"ruhepuls-ping-test-32-bytes-long", 32)

    def once(self, timeout_ms: int = 1000) -> float | None:
        """Round trip in ms, or None when the answer is missing."""
        box = ctypes.create_string_buffer(ctypes.sizeof(_Reply) + 64)
        start = time.perf_counter()
        answers = self.dll.IcmpSendEcho(self.handle, self.number, self.payload, 32, None, box, len(box), timeout_ms)
        taken = (time.perf_counter() - start) * 1000
        return taken if answers and _Reply.from_buffer(box).status == 0 else None

    def close(self) -> None:
        self.dll.IcmpCloseHandle(wintypes.HANDLE(self.handle))


def describe(samples: list[float | None]) -> dict[str, Any]:
    """Delay, jitter and loss of one series."""
    good = [sample for sample in samples if sample is not None]
    lost = len(samples) - len(good)
    result: dict[str, Any] = {
        "sent": len(samples),
        "loss_percent": round(100 * lost / len(samples), 1) if samples else None,
        "samples": [None if sample is None else round(sample, 2) for sample in samples],
    }
    if not good:
        return {**result, "median_ms": None, "p95_ms": None, "longest_ms": None, "jitter_ms": None}
    ordered = sorted(good)
    steps = [abs(second - first) for first, second in pairwise(good)]
    return {
        **result,
        "median_ms": round(percentile(ordered, 50), 2),
        "p95_ms": round(percentile(ordered, 95), 2),
        "longest_ms": round(ordered[-1], 2),
        "jitter_ms": round(mean(steps), 2) if steps else 0.0,
    }


def series(address: str, count: int, stopped: Stopped, tick: Callable[[], None] = lambda: None) -> dict:
    pinger = Pinger(address)
    samples: list[float | None] = []
    try:
        for _ in range(count):
            if stopped():
                break
            samples.append(pinger.once())
            tick()
            time.sleep(PAUSE)
    finally:
        pinger.close()
    return describe(samples)


def resolve(host: str) -> str:
    """IPv4 address of a game server or website typed in by the user."""
    host = host.strip()
    if not host or len(host) > 253 or any(char in host for char in " /\\:@?#"):
        raise ValueError("not a host name")
    return socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]


def run(gateway: str | None, report: Report, stopped: Stopped, count: int = 60, extra: str = "") -> dict[str, Any]:
    """Quiet line: router first, then two well-known servers and, if wanted, one of your own."""
    targets = [("router", gateway)] if gateway and gateway != NO_GATEWAY else []
    targets += [("internet", address) for address in SERVERS]
    if extra:
        targets.append(("own", resolve(extra)))
    done = 0
    total = len(targets) * count

    def tick() -> None:
        nonlocal done
        done += 1
        report(done / total, "ping")

    rows = []
    for kind, address in targets:
        shown = extra if kind == "own" else address
        rows.append({"kind": kind, "address": shown, **series(address, count, stopped, tick)})
    return {"targets": rows}


# ---------------------------------------------------------------------- under load


def under_load(report: Report, stopped: Stopped) -> dict[str, Any]:
    """Delay to the internet while the line is full, downwards and then upwards."""
    address = SERVERS[0]
    calm = series(address, 30, stopped)
    report(0.2, "download")
    down = _with_traffic(address, _download, stopped)
    report(0.6, "upload")
    up = _with_traffic(address, _upload, stopped)
    report(1.0, "done")
    return {
        "calm": calm,
        "download": down,
        "upload": up,
        "extra_down_ms": _extra(calm, down),
        "extra_up_ms": _extra(calm, up),
    }


def _extra(calm: dict[str, Any], busy: dict[str, Any]) -> float | None:
    if calm["median_ms"] is None or busy["median_ms"] is None:
        return None
    return round(max(0.0, busy["median_ms"] - calm["median_ms"]), 1)


def _with_traffic(address: str, transfer: Callable, stopped: Stopped) -> dict[str, Any]:
    moved = [0] * LOAD_THREADS
    errors: list[str] = []
    deadline = time.monotonic() + LOAD_SECONDS

    def over() -> bool:
        return stopped() or time.monotonic() > deadline

    threads = [
        threading.Thread(target=transfer, args=(moved, index, over, errors), daemon=True)
        for index in range(LOAD_THREADS)
    ]
    start = time.monotonic()
    for thread in threads:
        thread.start()
    time.sleep(1.5)  # let the line fill up first
    pinger = Pinger(address)
    samples = []
    while not over():
        samples.append(pinger.once())
        time.sleep(PAUSE)
    pinger.close()
    taken = time.monotonic() - start
    for thread in threads:
        thread.join(timeout=5)
    return {
        **describe(samples),
        "mbit": round(sum(moved) * 8 / taken / 1e6, 1) if sum(moved) else None,
        "megabytes": round(sum(moved) / 1e6, 1),
        "error": errors[0] if errors and not sum(moved) else "",
    }


def _open(request: urllib.request.Request) -> Any:
    return urllib.request.urlopen(request, timeout=10, context=ssl.create_default_context())


def _download(moved: list[int], index: int, over: Stopped, errors: list[str]) -> None:
    try:
        while not over():
            with _open(_request(f"/__down?bytes={CHUNK}")) as answer:
                while not over() and (piece := answer.read(65536)):
                    moved[index] += len(piece)
    except OSError as error:
        errors.append(type(error).__name__)


def _upload(moved: list[int], index: int, over: Stopped, errors: list[str]) -> None:
    piece = bytes(1_000_000)
    try:
        while not over():
            with _open(_request("/__up", piece)):
                moved[index] += len(piece)
    except OSError as error:
        errors.append(type(error).__name__)


def _request(path: str, data: bytes | None = None) -> urllib.request.Request:
    headers = {"User-Agent": "Ruhepuls network test", "Content-Type": "application/octet-stream"}
    return urllib.request.Request(LOAD_HOST + path, data=data, headers=headers)
