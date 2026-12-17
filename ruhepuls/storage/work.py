"""Carries out entries of the list of known things: check, delete, log."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import guard, items, journal, running, winfs
from .disk import Disk
from .remove import Broom, InUse, Refused, Remover, sweep

Elevate = Callable[[dict[str, Any]], dict[str, Any]]


def text(value: Any, language: str) -> str:
    """Picks one language from {'de': ..., 'en': ...}; plain text stays as it is."""
    if isinstance(value, dict):
        return str(value.get(language) or value.get("en") or next(iter(value.values()), ""))
    return str(value or "")


def check_blockers(item: dict[str, Any]) -> None:
    """Stops if the program that owns the files is running."""
    names = {path.rsplit("\\", 1)[-1].lower() for path in running.program_paths()}
    for blocker in item.get("blockers", []):
        hit = next((name for name in sorted(names) if name.startswith(blocker)), None)
        if hit:
            raise InUse(item.get("program") or hit)


class Worker:
    def __init__(self, remover: Remover, disk: Disk, elevate: Elevate, language: str) -> None:
        self.remover = remover
        self.disk = disk
        self.elevate = elevate
        self.language = language

    def clean(self, item: dict[str, Any], actor: str) -> list[dict[str, Any]]:
        """Works one entry off and returns the log rows."""
        if item["verdict"] == "keep" or item["kind"] not in ("folder", "broom"):
            raise Refused("not-deletable")
        check_blockers(item)
        if item.get("admin"):
            answer = self.elevate({"action": "storage", "item": item["id"]})
            if answer.get("error"):
                raise Refused(answer["error"])
            return [self._log(item, actor, answer)]
        if item["kind"] == "broom":
            swept = sweep([Broom(**broom) for broom in items.brooms(item)])
            result = {"freed": swept.freed, "files": swept.files, "parts": swept.parts, "left": swept.left}
            return [self._log(item, actor, result)]
        return self._folders(item, actor)

    def _folders(self, item: dict[str, Any], actor: str) -> list[dict[str, Any]]:
        found = items.paths(item)
        if not found:
            raise Refused("gone")
        title, reason = text(item["title"], self.language), text(item["what"], self.language)
        entries = []
        for path in found:
            act = self.remover.purge if item.get("final") else self.remover.stash
            entry = act(path, title, actor, reason, curated=True)
            self.disk.forget(path, entry["size"], entry["files"])
            entries.append(entry)
        return entries

    def _log(self, item: dict[str, Any], actor: str, result: dict[str, Any]) -> dict[str, Any]:
        """Writes the result of a broom or of the helper into the log."""
        parts = [(path, size) for path, size in result["parts"]]
        places = [broom["folder"] for broom in items.brooms(item)] or [path for path, _ in parts]
        action = self.remover.log.add(
            actor=actor,
            title=text(item["title"], self.language),
            path=" · ".join(places),
            size=result["freed"],
            files=result["files"],
            state=journal.GONE,
            reason=text(item["what"], self.language),
            left=result["left"],
            parts=parts,
        )
        for path, size in parts:
            self.disk.forget(path, size, 1)
        return self.remover.log.get(action) or {}


def elevated(item_id: str) -> dict[str, Any]:
    """The same with administrator rights. Runs in the helper and accepts only shipped entries
    that are marked for it: the user's own list could have been written by any program."""
    item = items.shipped(item_id)
    if item is None or not item.get("admin") or item["verdict"] == "keep":
        return {"error": "not-allowed"}
    winfs.enable_backup_rights()
    if item["kind"] == "broom":
        swept = sweep([Broom(**broom) for broom in items.brooms(item)])
        return {"freed": swept.freed, "files": swept.files, "parts": swept.parts, "left": swept.left}
    found = items.paths(item)
    for path in found:
        verdict = guard.check(path, curated=True)
        if not verdict.allowed:
            return {"error": verdict.reason}
        if running.running_inside(path):
            return {"error": "in-use"}
    answer: dict[str, Any] = {"freed": 0, "files": 0, "parts": [], "left": 0}
    for path in found:
        size = winfs.measure(path)
        answer["left"] += len(winfs.delete_tree(path))
        answer["freed"] += size.bytes
        answer["files"] += size.files
        answer["parts"].append((path, size.bytes))
    return answer
