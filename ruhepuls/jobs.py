"""Long tasks that run in the background, with progress and a stop button."""

from __future__ import annotations

import threading
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

RUNNING, DONE, FAILED, STOPPED = "running", "done", "failed", "stopped"
KEEP_SECONDS = 600

Report = Callable[[float | None, str], None]
Stopped = Callable[[], bool]
Task = Callable[[Report, Stopped], Any]


class Busy(RuntimeError):
    """Another task of the same group is still running."""


class JobFailed(RuntimeError):
    """A task ended with a reason the window can show. `code` is a key of the text catalogue."""

    def __init__(self, code: str, **facts: Any) -> None:
        super().__init__(code)
        self.code = code
        self.facts = facts


class Jobs:
    def __init__(self, log: Callable[[str], None] = lambda _text: None) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._stops: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._log = log

    def start(self, kind: str, task: Task, group: str = "") -> dict[str, Any]:
        """Starts a task. Tasks of the same group never run side by side."""
        name = uuid.uuid4().hex[:12]
        with self._lock:
            self._forget_old()
            if group and any(job["group"] == group and job["state"] == RUNNING for job in self._jobs.values()):
                raise Busy(group)
            self._stops[name] = threading.Event()
            self._jobs[name] = {
                "id": name,
                "kind": kind,
                "group": group,
                "state": RUNNING,
                "part": None,
                "note": "",
                "started": time.time(),
                "ended": None,
                "result": None,
                "error": None,
            }
        threading.Thread(target=self._run, args=(name, task), daemon=True).start()
        return self.get(name)

    def _run(self, name: str, task: Task) -> None:
        def report(part: float | None, note: str) -> None:
            self._update(name, part=part, note=note)

        stop = self._stops[name].is_set
        try:
            result = task(report, stop)
            self._update(name, state=STOPPED if stop() else DONE, result=result)
        except JobFailed as error:
            self._update(name, state=FAILED, error={"code": error.code, "facts": error.facts})
        except Exception:  # noqa: BLE001 - the log gets the details, the window a plain sentence
            self._log(traceback.format_exc())
            self._update(name, state=FAILED, error={"code": "unexpected", "facts": {}})
        self._update(name, ended=time.time())

    def _update(self, name: str, **changes: Any) -> None:
        with self._lock:
            self._jobs[name] = {**self._jobs[name], **changes}

    def _forget_old(self) -> None:
        limit = time.time() - KEEP_SECONDS
        old = [name for name, job in self._jobs.items() if job["ended"] and job["ended"] < limit]
        for name in old:
            del self._jobs[name], self._stops[name]

    def get(self, name: str) -> dict[str, Any]:
        with self._lock:
            if name not in self._jobs:
                raise KeyError(name)
            return dict(self._jobs[name])

    def active(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {key: job[key] for key in ("id", "kind", "group", "part", "note", "started")}
                for job in self._jobs.values()
                if job["state"] == RUNNING
            ]

    def stop(self, name: str) -> None:
        self.get(name)
        self._stops[name].set()
