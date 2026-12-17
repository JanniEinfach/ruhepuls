"""Runs the PowerShell scripts that ship with the program and reads their JSON answer.

Only files from the `scripts` folder are started, never text put together at run time. That
keeps every command readable for users and for security software.
"""

from __future__ import annotations

import contextlib
import json
import queue
import subprocess
import threading
from pathlib import Path
from typing import Any

from .paths import SCRIPTS, WINDOWS

EXE = rf"{WINDOWS}\System32\WindowsPowerShell\v1.0\powershell.exe"
NO_WINDOW = 0x08000000
IDLE_SECONDS = 20


class ScriptError(RuntimeError):
    """The script did not deliver a usable answer."""


def command(script: str, arguments: dict[str, str] | None = None) -> list[str]:
    path = (SCRIPTS / script).resolve()
    if path.parent != SCRIPTS.resolve() or path.suffix != ".ps1" or not path.is_file():
        raise ScriptError(f"unknown script {script}")
    line = [EXE, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(path)]
    for name, value in (arguments or {}).items():
        line += [f"-{name}", str(value)]
    return line


def run(script: str, arguments: dict[str, str] | None = None, timeout: int = 90) -> Any:
    """One start, one answer."""
    try:
        done = subprocess.run(
            command(script, arguments),
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ScriptError(f"{script}: {type(error).__name__}") from error
    text = done.stdout.decode("utf-8-sig", "replace").strip()
    try:
        return json.loads(text)
    except ValueError:
        detail = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ScriptError(f"{script}: {detail[0] if detail else 'no JSON answer'}") from None


class Session:
    """A script that stays open and answers one JSON line per JSON line.

    It starts with the first question and ends by itself after a short pause.
    """

    def __init__(self, script: str, idle: float = IDLE_SECONDS) -> None:
        self.script = script
        self.idle = idle
        self.lock = threading.Lock()
        self.process: subprocess.Popen[bytes] | None = None
        self.answers: queue.Queue[bytes] = queue.Queue()
        self.timer: threading.Timer | None = None

    def ask(self, order: dict[str, Any], timeout: float = 60) -> dict[str, Any]:
        with self.lock:
            if self.timer:
                self.timer.cancel()
            try:
                process = self._running()
                assert process.stdin is not None
                process.stdin.write(json.dumps(order).encode("ascii") + b"\n")
                process.stdin.flush()
                answer = json.loads(self.answers.get(timeout=timeout))
            except (OSError, ValueError, queue.Empty) as error:
                self._end()
                raise ScriptError(f"{self.script}: {type(error).__name__}") from error
            self.timer = threading.Timer(self.idle, self.close)
            self.timer.daemon = True
            self.timer.start()
        if not isinstance(answer, dict):
            raise ScriptError(f"{self.script}: unexpected answer")
        return answer

    def _running(self) -> subprocess.Popen[bytes]:
        if self.process and self.process.poll() is None:
            return self.process
        self.answers = queue.Queue()
        self.process = subprocess.Popen(
            command(self.script),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        threading.Thread(target=self._read, args=(self.process, self.answers), daemon=True).start()
        return self.process

    @staticmethod
    def _read(process: subprocess.Popen[bytes], answers: queue.Queue[bytes]) -> None:
        assert process.stdout is not None
        with process.stdout:
            for line in process.stdout:
                answers.put(line)
        answers.put(b"")  # the script has ended: wakes up whoever is still waiting

    def _end(self) -> None:
        process, self.process = self.process, None
        if process:
            process.kill()
            with contextlib.suppress(OSError):
                process.stdin.close()  # type: ignore[union-attr]
            process.wait(10)

    def close(self) -> None:
        with self.lock:
            self._end()


devices = Session("device.ps1")


def script_names() -> list[str]:
    return sorted(Path(path).name for path in SCRIPTS.glob("*.ps1"))
