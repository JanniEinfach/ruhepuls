"""The safety notice: which version was accepted, when and in which language."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import store

NOTICE_VERSION = 1  # raise this number when the meaning of the notice changes; it is then shown again


class ConsentMissing(PermissionError):
    """Nothing may be changed before the notice has been accepted."""


class Consent:
    def __init__(self, data: Path) -> None:
        self.path = data / "consent.json"

    def state(self) -> dict[str, Any]:
        saved = store.load(self.path, {})
        valid = isinstance(saved, dict) and saved.get("version") == NOTICE_VERSION and bool(saved.get("at"))
        return {
            "version": NOTICE_VERSION,
            "accepted": valid,
            "at": saved.get("at") if valid else None,
            "language": saved.get("language") if valid else None,
        }

    def accept(self, version: int, language: str) -> dict[str, Any]:
        if version != NOTICE_VERSION:
            raise ConsentMissing("another version of the notice was shown")
        store.save(self.path, {"version": version, "at": time.time(), "language": language[:5]})
        return self.state()

    def withdraw(self) -> dict[str, Any]:
        self.path.unlink(missing_ok=True)
        return self.state()

    def require(self) -> None:
        if not self.state()["accepted"]:
            raise ConsentMissing("the safety notice has not been accepted")
