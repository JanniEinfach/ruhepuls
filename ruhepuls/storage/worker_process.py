"""Measures a drive in a process of its own, so that the window stays quick."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from ..core.paths import ROOT
from ..core.powershell import NO_WINDOW


def _folders_last_time(database: Path) -> int:
    if not database.is_file():
        return 0
    try:
        with closing(sqlite3.connect(database)) as con:
            return int(con.execute("SELECT COUNT(*) FROM dirs").fetchone()[0])
    except sqlite3.Error:
        return 0


def run(drive: str, database: Path, report: Callable[[float | None, str], None], stopped: Callable[[], bool]) -> None:
    """Starts the measurement and passes its progress on. The old result stays until the new one is complete."""
    expected = _folders_last_time(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen(
        [sys.executable, "-I", str(ROOT / "start.py"), "--scan-drive", drive, str(database)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    ) as process:
        for line in process.stdout or ():
            if stopped():
                process.kill()
                break
            text = line.decode("ascii", "ignore").strip()
            if text.isdigit():
                report(min(0.97, int(text) / expected) if expected else None, text)
    if process.returncode and not stopped():
        raise RuntimeError("the measurement of the drive has failed")
