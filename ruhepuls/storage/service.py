"""Everything the storage pages ask for and can start."""

from __future__ import annotations

import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core.paths import SYSTEM_DRIVE
from . import areas, explorer, guard, items, journal, media, trash, winfs
from .disk import Disk
from .remove import Broom, InUse, NeedsAdmin, Refused, Remover, sweep
from .work import Elevate, Worker

GAME_IDLE_DAYS = 30  # not played for so long: the list asks about it
STALE_HOURS = 12
SMALL = 50 * 1024 * 1024  # less is not worth a line
BROWSER_USER = "user"


class Problem(Exception):
    """Something the window may show. `code` is a key of the text catalogue."""

    def __init__(self, code: str, **facts: Any) -> None:
        super().__init__(code)
        self.code = code
        self.facts = facts


class Storage:
    def __init__(self, data: Path, elevate: Elevate, language: Callable[[], str]) -> None:
        self.data = data
        folder = data / "storage"
        self.log = journal.Journal(folder / "deletions.db")
        self.remover = Remover(self.log, data)
        self.disk = Disk(folder)
        self.previews = media.Previews(folder / "previews")
        self.elevate = elevate
        self.language = language
        self.change = threading.Lock()  # one change at a time
        self.brooms: dict[str, int] = {}  # measured caches, by entry

    # ------------------------------------------------------------------ overview

    def state(self) -> dict[str, Any]:
        stash = self.log.stashed()
        waiting = sum(entry["size"] for entry in stash)
        rows = []
        for drive in guard.drives():
            try:
                usage = shutil.disk_usage(drive)
            except OSError:
                continue
            rows.append(
                {
                    "drive": drive,
                    "total": usage.total,
                    "free": usage.free,
                    "scanned": self.disk.scanned_at(drive),
                    "system": drive.upper() == SYSTEM_DRIVE.upper(),
                }
            )
        system = next((row for row in rows if row["system"]), None)
        shares: list[dict[str, Any]] = []
        if system and self.disk.ready(SYSTEM_DRIVE):
            here = sum(entry["size"] for entry in stash if areas.in_system_drive(entry["path"]))
            used = system["total"] - system["free"]
            stash_dir = str(guard.stash_dir(data=self.data))
            with self.disk.reading(SYSTEM_DRIVE):
                shares = areas.overview(self.disk, used, stash_dir, here, items.own_places(self.data))
        return {
            "drives": rows,
            "areas": shares,
            "stash": {"size": waiting, "count": len(stash)},
            "deleted": sum(entry["size"] for entry in self.log.all(5000) if entry["state"] == journal.GONE),
        }

    def stale(self) -> bool:
        return time.time() - self.disk.scanned_at(SYSTEM_DRIVE) > STALE_HOURS * 3600

    # ------------------------------------------------------------------ list

    def todo(self) -> dict[str, Any]:
        hidden = self.log.hidden()
        rows = [self._row(item) for item in items.load(self.data)]
        rows += [self._game(game) for game in items.steam_games()]
        rows = [{**row, "hidden": row["id"] in hidden} for row in rows if row["size"] is None or row["size"] >= SMALL]
        rows.sort(key=lambda row: row["size"] or 0, reverse=True)
        return {"rows": rows, "counting": any(row["size"] is None for row in rows)}

    def _row(self, item: dict[str, Any]) -> dict[str, Any]:
        found = items.paths(item)
        if item["kind"] in ("broom", "trash"):
            size = self.brooms.get(item["id"])
            places = [broom["folder"] for broom in items.brooms(item)] or [SYSTEM_DRIVE + "$Recycle.Bin"]
        else:
            size = self._size(found)
            places = found
        final = item["kind"] in ("broom", "trash") or bool(item.get("final"))
        return {
            **{key: item.get(key) for key in ("id", "kind", "verdict", "title", "what", "after", "advice", "command")},
            "action": item.get("action"),
            "recommended": bool(item.get("recommended")) and not final,
            "final": final,
            "size": size,
            "paths": places,
        }

    def _game(self, game: dict[str, Any]) -> dict[str, Any]:
        recent = game["played"] and time.time() - game["played"] < GAME_IDLE_DAYS * 86_400
        return {
            "id": game["id"],
            "kind": "steam",
            "verdict": "keep" if recent else "ask",
            "title": game["name"],
            "played": game["played"],
            "final": False,
            "recommended": False,
            "size": self._size(game["paths"]),
            "paths": game["paths"],
        }

    def _size(self, paths: list[str]) -> int:
        """Size from the measurement; single files fresh from the drive."""
        measured = self.disk.sizes(paths)
        total = 0
        for path in paths:
            if path in measured:
                total += measured[path]["size"]
            elif os.path.isfile(path):
                total += winfs.measure(path).bytes
        return total

    def measure_brooms(self, only: str = "") -> None:
        """Works out what the caches and the recycle bin would free right now."""
        for item in items.load(self.data):
            if only and item["id"] != only:
                continue
            if item["kind"] == "trash":
                size = sum(row["size"] for row in trash.content())
            elif item["kind"] == "broom":
                size = sweep([Broom(**broom) for broom in items.brooms(item)], dry_run=True).freed
            else:
                continue
            self.brooms = {**self.brooms, item["id"]: size}

    # ------------------------------------------------------------------ views

    def folder(self, path: str) -> dict[str, Any]:
        try:
            view = explorer.list_folder(path or SYSTEM_DRIVE, self.disk, self.data)
        except explorer.Unreadable as error:
            raise Problem(f"guard.{error}") from None
        return {**view, "rows": self._with_steam(view["rows"])}

    @staticmethod
    def _with_steam(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        games = {guard.fold(path): game["id"] for game in items.steam_games() for path in game["paths"]}
        return [{**row, "steam": games.get(guard.fold(row["path"]))} for row in rows]

    def area(self, names: list[str]) -> dict[str, Any]:
        """Everything that belongs to one or more areas, the biggest first."""
        with self.disk.reading(SYSTEM_DRIVE):
            return self._area(names)

    def _area(self, names: list[str]) -> dict[str, Any]:
        chosen = [row for row in self.state()["areas"] if row["area"] in names]
        if not chosen:
            raise Problem("unknown-page")
        known = items.hints(self.data)
        rows: list[dict[str, Any]] = []
        small = listed = 0
        stash = str(guard.stash_dir(data=self.data))
        for area in chosen:
            parts, rest = areas.parts_of(self.disk, area["area"], stash, items.own_places(self.data))
            small += rest
            listed += sum(part["size"] for part in parts)
            for part in parts:
                path = part["path"]
                if os.path.exists(path):
                    hint = known.get(guard.fold(path))
                    row = explorer.describe(
                        path, part["size"], part["files"], part["newest"], os.path.isdir(path), hint
                    )
                    rows.append({**row, "place": os.path.dirname(path)})
        rows.sort(key=lambda row: row["size"], reverse=True)
        total = sum(area["size"] for area in chosen)
        return {
            "areas": [area["area"] for area in chosen],
            "size": total,
            "rows": self._with_steam(rows),
            "small": small,
            "invisible": max(0, total - small - listed),
        }

    def files(self, query: dict[str, str]) -> dict[str, Any]:
        return explorer.big_files(
            self.disk,
            self.data,
            drive=query.get("drive") or SYSTEM_DRIVE,
            kind=query.get("kind", ""),
            days=max(0, int(query.get("days", "0") or 0)),
            locked=query.get("locked") == "1",
            text=query.get("text", "")[:200],
            now=time.time(),
        )

    def videos(self) -> list[dict[str, Any]]:
        return explorer.videos(self.previews, self.data)

    # ------------------------------------------------------------------ changes

    def _alone(self, action: Callable[[], Any]) -> Any:
        with self.change:
            try:
                return action()
            except Refused as error:
                raise Problem(f"guard.{error}") from error
            except InUse as error:
                raise Problem("guard.in-use", program=str(error)) from error
            except NeedsAdmin as error:
                raise Problem("guard.needs-admin") from error

    def delete_item(self, item_id: str) -> dict[str, Any]:
        item = items.find(item_id, self.data)
        if item is None:
            raise Problem("guard.gone")

        def action() -> list[dict[str, Any]]:
            if item["kind"] == "trash":
                return [self._empty_trash(item)]
            worker = Worker(self.remover, self.disk, self.elevate, self.language())
            return worker.clean(item, BROWSER_USER)

        done = self._alone(action)
        if item["kind"] in ("broom", "trash"):
            self.measure_brooms(item_id)
        return {"done": done, "failed": []}

    def delete_paths(self, paths: list[str]) -> dict[str, Any]:
        if not 0 < len(paths) <= 500:
            raise Problem("nothing-chosen")
        done: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        for path in paths:
            try:
                entry = self._alone(lambda path=path: self.remover.stash(path, os.path.basename(path), BROWSER_USER))
            except Problem as problem:
                failed.append({"path": path, "code": problem.code, "facts": problem.facts})
            else:
                self.disk.forget(path, entry["size"], entry["files"])
                done.append(entry)
        if failed and not done:
            raise Problem(failed[0]["code"], **failed[0]["facts"])
        return {"done": done, "failed": failed}

    def _empty_trash(self, item: dict[str, Any]) -> dict[str, Any]:
        from .work import text

        rows = trash.content()
        trash.empty()
        action = self.log.add(
            actor=BROWSER_USER,
            title=text(item["title"], self.language()),
            path=SYSTEM_DRIVE + "$Recycle.Bin",
            size=sum(row["size"] for row in rows),
            files=sum(row["files"] for row in rows),
            state=journal.GONE,
            reason=text(item["what"], self.language()),
            parts=[(row["path"], row["size"]) for row in rows[:400]],
        )
        return self.log.get(action) or {}

    def restore(self, action_id: int) -> dict[str, Any]:
        entry = self._alone(lambda: self.remover.restore(action_id))
        self.disk.remember(entry["path"], entry["size"], entry["files"], time.time())
        return entry

    def empty_stash(self, ids: list[int] | None) -> dict[str, Any]:
        return self._alone(lambda: self.remover.empty(ids))
