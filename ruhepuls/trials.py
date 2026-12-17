"""A new refresh rate on probation.

A display that does not cope with the new rate stays black, and nobody can click "undo" then.
That is why the old rate comes back by itself unless somebody says in time that all is well. The
clock runs here and not in the window, so it works even if the window cannot be seen.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from .core.engine import APPLIED

SECONDS = 15.0


class Trials:
    def __init__(self, undo: Callable[[int], Any], seconds: float = SECONDS) -> None:
        self.undo = undo
        self.seconds = seconds
        self.lock = threading.Lock()
        self.changes: list[int] = []
        self.until = 0.0
        self.timer: threading.Timer | None = None

    def start(self, results: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Puts new refresh rates on probation. `results` come from the engine."""
        changes = [
            result["change"]
            for result in results
            if result["status"] == APPLIED and any(step["kind"] == "refresh-rate" for step in result["steps"])
        ]
        if not changes:
            return None
        self.give_up()
        with self.lock:
            self.changes = changes
            self.until = time.time() + self.seconds
            self.timer = threading.Timer(self.seconds, self.give_up)
            self.timer.daemon = True
            self.timer.start()
        return self.state()

    def state(self) -> dict[str, Any] | None:
        with self.lock:
            return {"changes": self.changes, "seconds": max(0.0, self.until - time.time())} if self.changes else None

    def _take(self) -> list[int]:
        with self.lock:
            if self.timer:
                self.timer.cancel()
            changes, self.changes, self.timer = self.changes, [], None
            return changes

    def keep(self) -> dict[str, Any]:
        return {"kept": self._take()}

    def give_up(self) -> dict[str, Any]:
        """Puts the old rate back, the last change first."""
        changes = self._take()
        for change in reversed(changes):
            self.undo(change)
        return {"undone": changes}
