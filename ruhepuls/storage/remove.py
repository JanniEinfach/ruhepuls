"""Deleting, putting aside, bringing back, sweeping out - always checked, always logged."""

from __future__ import annotations

import contextlib
import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from . import guard, journal, running, winfs
from .scan import long_path, plain_path

DAY = 86_400
MAX_PARTS = 400  # so many single items the log keeps per action


class Refused(Exception):
    """This must not be deleted. The text is a key of the text catalogue."""


class InUse(Exception):
    """This is in use right now. The text names the program or is a key."""


class NeedsAdmin(Exception):
    """This takes administrator rights."""


@dataclass(frozen=True)
class Broom:
    """An order to sweep out a cache.

    `level` says what counts as one item: 1 = direct entries, 2 = one level deeper. An item only
    goes if even its latest content is older than `days`.
    """

    folder: str
    days: int = 0
    level: int = 1
    skip: tuple[str, ...] = ()


@dataclass
class Swept:
    freed: int = 0
    files: int = 0
    parts: list[tuple[str, int]] = field(default_factory=list)
    left: int = 0


class Remover:
    def __init__(self, log: journal.Journal, data: Path) -> None:
        self.log = log
        self.data = data

    def _stash(self, path: str) -> Path:
        return guard.stash_dir(path, self.data)

    # ------------------------------------------------------------------ checks

    def _inspect(self, path: str, curated: bool) -> None:
        verdict = guard.check(path, curated)
        if not verdict.allowed:
            raise Refused(verdict.reason)
        if not os.path.lexists(long_path(path)):
            raise Refused("gone")
        programs = running.running_inside(path)
        if programs:
            raise InUse(", ".join(programs[:3]))

    def _move(self, source: str, target: str) -> None:
        """Moves in one go. If that fails, everything stays as it was."""
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(long_path(source), long_path(target))
        except OSError as error:
            _remove_empty(Path(target).parent)
            if error.winerror == 5 and not may_delete(source):
                raise NeedsAdmin(source) from error
            if error.winerror in (5, 32, 33):
                raise InUse("") from error
            raise

    # ------------------------------------------------------------------ single things

    def stash(self, path: str, title: str, actor: str, reason: str = "", curated: bool = False) -> dict:
        """Puts something aside. It can be brought back."""
        self._inspect(path, curated)
        size = winfs.measure(path)
        name = os.path.basename(path.rstrip("\\"))
        slot = self._stash(path) / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        store = str(slot / name)
        self._move(path, store)
        action = self.log.add(
            actor=actor,
            title=title,
            path=path,
            size=size.bytes,
            files=size.files,
            state=journal.STASHED,
            reason=reason,
            store=store,
        )
        return self.log.get(action) or {}

    def purge(self, path: str, title: str, actor: str, reason: str = "", curated: bool = False) -> dict:
        """Deletes at once and for good."""
        self._inspect(path, curated)
        size = winfs.measure(path)
        staging = str(self._stash(path) / "_gone" / uuid.uuid4().hex)
        self._move(path, staging)
        failures = winfs.delete_tree(staging)
        action = self.log.add(
            actor=actor,
            title=title,
            path=path,
            size=size.bytes,
            files=size.files,
            state=journal.GONE,
            reason=reason,
            left=len(failures),
        )
        return self.log.get(action) or {}

    # ------------------------------------------------------------------ waiting room

    def restore(self, action_id: int) -> dict:
        """Brings something back to its old place."""
        entry = self._stashed(action_id)
        if os.path.lexists(long_path(entry["path"])):
            raise Refused("place-taken")
        os.makedirs(long_path(os.path.dirname(entry["path"])), exist_ok=True)
        os.rename(long_path(entry["store"]), long_path(entry["path"]))
        _remove_empty(Path(entry["store"]).parent)
        self.log.set_state(action_id, journal.RESTORED)
        return self.log.get(action_id) or {}

    def empty(self, action_ids: list[int] | None = None) -> dict:
        """Empties the waiting room completely or in part. After that the space is free."""
        wanted = None if action_ids is None else set(action_ids)
        freed = count = 0
        for entry in self.log.stashed():
            if wanted is not None and entry["id"] not in wanted:
                continue
            store = self._stashed(entry["id"])["store"]
            failures = winfs.delete_tree(store) if os.path.lexists(long_path(store)) else []
            _remove_empty(Path(store).parent)
            self.log.set_state(entry["id"], journal.GONE, len(failures))
            freed += entry["size"]
            count += 1
        return {"freed": freed, "count": count}

    def _stashed(self, action_id: int) -> dict:
        entry = self.log.get(action_id)
        if not entry or entry["state"] != journal.STASHED:
            raise Refused("not-stashed")
        if not guard.inside(entry["store"], str(self._stash(entry["store"]))):
            raise Refused("not-stashed")
        return entry

    def sweep_leftovers(self) -> None:
        """Clears away what an interrupted deletion left behind."""
        for drive in guard.drives():
            folder = self._stash(drive) / "_gone"
            if folder.is_dir():
                winfs.delete_tree(str(folder))


# ------------------------------------------------------------------------ sweeping


def items_of(broom: Broom) -> Iterator[str]:
    """All items of a broom, without the names to skip."""
    skip = {name.lower() for name in broom.skip}
    folders = [broom.folder]
    for _ in range(broom.level - 1):
        folders = [child for folder in folders for child in _children(folder, skip, True)]
    for folder in folders:
        yield from _children(folder, skip, False)


def _children(folder: str, skip: set[str], only_dirs: bool) -> list[str]:
    try:
        with os.scandir(long_path(folder)) as it:
            return [
                plain_path(entry.path)
                for entry in it
                if entry.name.lower() not in skip and (not only_dirs or winfs.is_real_dir(entry))
            ]
    except OSError:
        return []


def old_items(broom: Broom, now: float | None = None) -> Iterator[tuple[str, winfs.Size]]:
    """Items whose latest content is old enough."""
    limit = (now or time.time()) - broom.days * DAY
    for path in items_of(broom):
        try:
            size = winfs.measure(path)
        except OSError:
            continue
        if broom.days == 0 or size.newest < limit:
            yield path, size


def sweep(brooms: list[Broom], dry_run: bool = False) -> Swept:
    """Sweeps caches out. What is in use stays."""
    result = Swept()
    for broom in brooms:
        verdict = guard.check_cache(broom.folder)
        if not verdict.allowed:
            raise Refused(verdict.reason)
        if not os.path.isdir(broom.folder):
            continue
        for path, size in old_items(broom):
            gone, clean = (size, True) if dry_run else _sweep_item(path, size)
            result.left += 0 if clean else 1
            if gone:
                result.freed += gone.bytes
                result.files += gone.files
                result.parts.append((path, gone.bytes))
    result.parts.sort(key=lambda part: part[1], reverse=True)
    del result.parts[MAX_PARTS:]
    return result


def _sweep_item(path: str, size: winfs.Size) -> tuple[winfs.Size | None, bool]:
    """Deletes one item. Returns what is really gone, and whether nothing was left behind."""
    if running.running_inside(path):
        return None, False
    if not winfs.delete_tree(path):
        return size, True
    if not os.path.lexists(long_path(path)):
        return size, False
    rest = winfs.measure(path)
    gone = winfs.Size(max(0, size.bytes - rest.bytes), max(0, size.files - rest.files), size.newest)
    return gone, False


# ------------------------------------------------------------------------ small things


def may_delete(path: str) -> bool:
    """Do we have the right to delete this entry? Opens it for a moment only."""
    handle = winfs.open_for_delete(path)
    if handle is None:
        return False
    winfs.close(handle)
    return True


def _remove_empty(folder: Path) -> None:
    with contextlib.suppress(OSError):
        folder.rmdir()
