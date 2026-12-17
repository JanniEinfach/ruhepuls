"""Frame rates with PresentMon, Intel's open measuring tool.

PresentMon watches what programs hand to the screen. It does not reach into the game. It is
downloaded once from its official release page when the user asks for it, and only used if
checksum and signature are right. Recordings from PresentMon, CapFrameX or FrameView can be
read as well.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import subprocess
import urllib.request
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..core import powershell, store
from ..core.paths import PROGRAM_FILES
from ..core.powershell import NO_WINDOW
from ..core.programs import with_window
from .stats import mean, percentile

VERSION = "2.6.1"
FILE = f"PresentMon-{VERSION}-x64.exe"
URL = f"https://github.com/GameTechDev/PresentMon/releases/download/v{VERSION}/{FILE}"
SHA256 = "809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a"
SIGNER = "CN=Intel Corporation,"
LARGEST_DOWNLOAD = 20_000_000
LEAST_FRAMES = 100
SECONDS = 60
CURVE_POINTS = 400
FRAME_COLUMNS = ("MsBetweenPresents", "msBetweenPresents", "FrameTime", "MsBetweenAppStart")
EXTRA_COLUMNS = {
    "gpu_busy_ms": ("MsGPUBusy", "GPUBusy", "msGPUActive"),
    "cpu_busy_ms": ("MsCPUBusy", "CPUBusy"),
    "display_ms": ("MsUntilDisplayed", "DisplayLatency", "msUntilDisplayed"),
    "click_ms": ("MsClickToPhotonLatency", "ClickToPhotonLatency"),
}
NO_GAMES = {"explorer.exe", "textinputhost.exe", "applicationframehost.exe", "systemsettings.exe", "taskmgr.exe"}
PROCESS_NAME = re.compile(r"^[^\\/:*?\"<>|]{1,120}\.exe$", re.IGNORECASE)


class FrameError(RuntimeError):
    """`str(error)` is a key in the text catalogue."""


# ---------------------------------------------------------------------- the tool


def tool(data: Path) -> Path:
    return data / "tools" / FILE


def checksum(content: bytes) -> bool:
    return hashlib.sha256(content).hexdigest() == SHA256


def ready(data: Path) -> bool:
    path = tool(data)
    return path.is_file() and checksum(path.read_bytes())


def download(data: Path) -> None:
    """Gets PresentMon from the official release page and checks it twice."""
    request = urllib.request.Request(URL, headers={"User-Agent": "Ruhepuls"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            content = answer.read(LARGEST_DOWNLOAD)
    except OSError as error:
        raise FrameError("download-failed") from error
    if not checksum(content):
        raise FrameError("checksum-wrong")
    path = tool(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    answer = powershell.run("signature.ps1", {"Path": str(path)})
    if answer.get("status") != "Valid" or not str(answer.get("subject")).startswith(SIGNER):
        path.unlink(missing_ok=True)
        raise FrameError("signature-wrong")


def record(data: Path, process: str, seconds: int) -> str:
    """Runs in the helper. Returns the recording as CSV text."""
    if not PROCESS_NAME.match(process):
        raise FrameError("process-name")
    content = tool(data).read_bytes()
    if not checksum(content):
        raise FrameError("checksum-wrong")
    # Run a copy in a place only administrators can write to, so that nobody can swap it in between
    folder = Path(PROGRAM_FILES) / f"Ruhepuls-{uuid.uuid4().hex}"
    folder.mkdir()
    copy, output = folder / FILE, folder / "frames.csv"
    copy.write_bytes(content)
    command = [str(copy), "--process_name", process, "--output_file", str(output)]
    command += ["--timed", str(seconds), "--terminate_after_timed", "--no_console_stats"]
    command += ["--session_name", "RuhepulsFrames", "--stop_existing_session"]
    try:
        subprocess.run(command, capture_output=True, timeout=seconds + 30, creationflags=NO_WINDOW, check=False)
        return output.read_text(encoding="utf-8-sig", errors="replace") if output.is_file() else ""
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------------- evaluation


def parse(text: str) -> dict[str, Any]:
    """Reads a recording and evaluates the program with the most frames."""
    lines = [line for line in text.lstrip("﻿").splitlines() if line and not line.startswith("//")]
    if not lines:
        raise FrameError("no-frames")
    rows = csv.DictReader(io.StringIO("\n".join(lines)))
    names = rows.fieldnames or []
    column = next((name for name in FRAME_COLUMNS if name in names), None)
    if not column:
        raise FrameError("format-unknown")
    chains: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        chains[(row.get("Application") or "", row.get("SwapChainAddress") or "")].append(row)
    if not chains:
        raise FrameError("no-frames")
    (program, _), best = max(chains.items(), key=lambda item: len(item[1]))
    times = [value for value in (_number(row.get(column)) for row in best) if value and value > 0]
    if len(times) < LEAST_FRAMES:
        raise FrameError("too-few-frames")
    result = evaluate(times)
    for key, choices in EXTRA_COLUMNS.items():
        source = next((name for name in choices if name in names), None)
        values = [value for value in (_number(row.get(source)) for row in best) if value] if source else []
        result[key] = round(percentile(sorted(values), 50), 2) if values else None
    modes = {row.get("PresentMode") for row in best} - {None, ""}
    return {**result, "program": program, "mode": modes.pop() if len(modes) == 1 else None}


def _number(text: str | None) -> float | None:
    try:
        return float(text or "")
    except ValueError:
        return None


def evaluate(times: list[float]) -> dict[str, Any]:
    """Frame times in ms -> average, 1 % low and hitches. The definitions are shown in the window."""
    ordered = sorted(times)
    slowest = ordered[-max(1, len(ordered) // 100) :]
    middle = percentile(ordered, 50)
    hitches = [value for value in times if value > 2 * middle and value > middle + 8]
    size = max(1, len(times) // CURVE_POINTS)
    return {
        "frames": len(times),
        "seconds": round(sum(times) / 1000, 1),
        "average_fps": round(1000 / mean(times), 1),
        "low_fps": round(1000 / mean(slowest), 1),  # average of the slowest 1 % of frames
        "p99_ms": round(percentile(ordered, 99), 2),
        "median_ms": round(middle, 2),
        "longest_ms": round(ordered[-1], 1),
        "hitches": len(hitches),  # frames that took more than twice as long as usual
        "curve": [round(max(times[start : start + size]), 2) for start in range(0, len(times), size)],
    }


def programs() -> list[str]:
    """Programs with a window, as candidates for a recording."""
    return [name for name in with_window() if PROCESS_NAME.match(name) and name.lower() not in NO_GAMES]


def remember(data: Path, process: str) -> None:
    store.save(data / "frames.json", {"process": process})
