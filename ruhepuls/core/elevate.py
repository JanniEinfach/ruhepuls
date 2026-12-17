"""Short-lived helper with administrator rights.

The program itself runs as a normal user. Only when something needs administrator rights does it
start this helper, which asks Windows for permission (UAC), does one job and ends. The job names
settings from the catalogue; the helper works out the values itself and compares fingerprints.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import re
import sys
import time
import uuid
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

from . import store
from .paths import ROOT

JOB_NAME = re.compile(r"^[0-9a-f]{32}$")
CANCELLED_BY_USER = 1223
LIMIT_SECONDS = 2 * 60 * 60

Report = Callable[[float | None, str], None]


class _ExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIcon", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def windowless_python() -> str:
    """pythonw.exe next to the running interpreter, so that no console window flashes up."""
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return str(candidate if candidate.is_file() else sys.executable)


class Job:
    """Files through which the program and the helper talk."""

    def __init__(self, folder: Path, name: str) -> None:
        if not JOB_NAME.match(name):
            raise ValueError("bad job name")
        self.folder = folder
        self.order = folder / f"{name}.order.json"
        self.answer = folder / f"{name}.answer.json"
        self.progress = folder / f"{name}.progress.json"
        self.stop = folder / f"{name}.stop"

    def result(self) -> dict[str, Any]:
        """The answer of the helper. An empty one is fine: it means done, nothing to report."""
        answer = store.load(self.answer)
        return answer if isinstance(answer, dict) else {"error": "no-answer"}

    def clean(self) -> None:
        for path in (self.order, self.answer, self.progress, self.stop):
            path.unlink(missing_ok=True)


def run(
    order: dict[str, Any],
    data: Path,
    report: Report | None = None,
    stopped: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Carries out an order with administrator rights and waits for the answer."""
    if is_admin():
        from .. import privileged

        return privileged.execute(order, data, report or (lambda _part, _note: None), stopped or (lambda: False))
    name = uuid.uuid4().hex
    job = Job(data / "jobs", name)
    store.save(job.order, order)
    # The helper only accepts exactly this order, even if somebody rewrites the file meanwhile
    digest = hashlib.sha256(job.order.read_bytes()).hexdigest()
    try:
        process = _start(name, digest, data)
        if isinstance(process, str):
            return {"error": process}
        return _wait(process, job, report, stopped)
    finally:
        job.clean()


def _start(name: str, digest: str, data: Path) -> Any:
    info = _ExecuteInfo(
        cbSize=ctypes.sizeof(_ExecuteInfo),
        fMask=0x40,
        lpVerb="runas",
        lpFile=windowless_python(),
        lpParameters=f'-I "{ROOT / "start.py"}" --helper {name} {digest} "{data}"',
        lpDirectory=str(ROOT),
        nShow=0,
    )
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    if shell32.ShellExecuteExW(ctypes.byref(info)):
        return info.hProcess
    return "denied" if ctypes.get_last_error() == CANCELLED_BY_USER else "elevation-failed"


def _wait(process: Any, job: Job, report: Report | None, stopped: Callable[[], bool] | None) -> dict[str, Any]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    deadline = time.monotonic() + LIMIT_SECONDS
    try:
        while kernel32.WaitForSingleObject(process, 250) and time.monotonic() < deadline:
            if stopped and stopped():
                job.stop.touch()
            note = store.load(job.progress)
            if note and report:
                report(note.get("part"), note.get("note", ""))
    finally:
        kernel32.CloseHandle(process)
    return job.result()


def helper_main(name: str, digest: str, data: str) -> int:
    """Entry point of the helper process."""
    folder = Path(data)
    jobs = folder / "jobs"
    redirected = any(place.is_symlink() or place.is_junction() for place in (folder, jobs))
    if not JOB_NAME.match(name) or not jobs.is_dir() or redirected:
        return 2
    job = Job(jobs, name)
    last = 0.0

    def report(part: float | None, note: str) -> None:
        nonlocal last
        if time.monotonic() - last > 0.3:
            last = time.monotonic()
            store.save(job.progress, {"part": part, "note": note})

    from .. import privileged

    try:
        content = job.order.read_bytes()
        if hashlib.sha256(content).hexdigest() == digest:
            answer = privileged.execute(json.loads(content), folder, report, job.stop.exists)
        else:
            answer = {"error": "order-changed"}
    except Exception as error:  # noqa: BLE001 - the reason has to reach the window
        answer = {"error": f"{type(error).__name__}: {error}"}
    store.save(job.answer, answer)
    return 0
