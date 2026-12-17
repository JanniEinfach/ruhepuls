"""Folder view, big files and videos: what is here, how big is it, may it go?"""

from __future__ import annotations

import os
import stat as stat_flags
from pathlib import Path
from typing import Any

from ..core.paths import FOLDERS, HOME
from . import guard, items, media
from .disk import Disk
from .scan import ODD_SIZE, is_link, long_path, parent_of, size_on_disk

MAX_ROWS = 400
BIG_FILE = 20 * 1024 * 1024
KINDS = {
    "videos": media.VIDEO,
    "archives": {".zip", ".rar", ".7z", ".gz", ".tar", ".iso", ".img", ".vhdx", ".vhd", ".xz"},
    "programs": {".exe", ".msi", ".apk", ".msix"},
    "ai": {".safetensors", ".ckpt", ".pt", ".pth", ".onnx", ".gguf", ".incomplete"},
    "music": media.SOUND,
}
# Too general to explain a single file
VAGUE_PLACES = (
    "%SystemDrive%\\",
    "%SystemDrive%\\Users",
    "%USERPROFILE%",
    "%USERPROFILE%\\AppData",
    "%USERPROFILE%\\AppData\\LocalLow",
    "%LOCALAPPDATA%",
    "%LOCALAPPDATA%\\Programs",
    "%APPDATA%",
    "%ProgramFiles%",
    "%ProgramFiles(x86)%",
    "%ProgramData%",
    "@desktop",
    "@documents",
    "@downloads",
    "@pictures",
    "@music",
    "@videos",
)


class Unreadable(Exception):
    """The folder cannot be shown. The text is a key of the text catalogue."""


def describe(path: str, size: int, files: int, newest: float, is_dir: bool, hint: Any) -> dict[str, Any]:
    """One row of the folder and file views."""
    verdict = guard.check(path, fresh=False)
    return {
        "path": path,
        "name": os.path.basename(path) or path,
        "size": size,
        "files": files,
        "changed": newest,
        "folder": is_dir,
        "hint": hint,
        "allowed": verdict.allowed,
        "careful": verdict.allowed and verdict.reason == "careful",
        "reason": verdict.reason,
    }


def clean(path: str) -> str:
    """Brings a path into proper form or refuses it."""
    full = path if path.endswith("\\") or len(path) > 3 else path + "\\"
    if not guard.shape(full).allowed:
        raise Unreadable("invalid")
    short = full.rstrip("\\")
    return short + "\\" if len(short) == 2 else short


def list_folder(path: str, disk: Disk, data: Path) -> dict[str, Any]:
    """Content of a folder, the biggest first."""
    folder = clean(path)
    known = items.hints(data)
    measured = disk.children(folder)
    rows: list[dict[str, Any]] = []
    try:
        with os.scandir(long_path(folder)) as it:
            entries = list(it)
    except FileNotFoundError:
        raise Unreadable("gone") from None
    except OSError:
        raise Unreadable("no-access") from None
    for entry in entries:
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if is_link(info):
            continue
        full = os.path.join(folder, entry.name)
        hint = known.get(guard.fold(full))
        if stat_flags.S_ISDIR(info.st_mode):
            facts = measured.get(full, {"size": 0, "files": 0, "newest": info.st_mtime})
            rows.append(describe(full, facts["size"], facts["files"], facts["newest"], True, hint))
        else:
            size = info.st_size
            if info.st_file_attributes & ODD_SIZE:
                size = size_on_disk(entry.path, size)
            rows.append(describe(full, size, 1, info.st_mtime, False, hint))
    rows.sort(key=lambda row: (-row["size"], row["name"].lower()))
    own = disk.entry(folder) or {"size": sum(row["size"] for row in rows), "files": len(rows)}
    return {
        "path": folder,
        "parent": parent_of(folder),
        "size": own["size"],
        "files": own["files"],
        "measured": disk.ready(folder),
        "hint": known.get(guard.fold(folder)),
        "rows": rows[:MAX_ROWS],
        "hidden": max(0, len(rows) - MAX_ROWS),
    }


def belongs_to(path: str, known: dict[str, Any]) -> Any:
    """Explanation of the nearest known folder above a file."""
    vague = {guard.fold(items.expand(place)) for place in VAGUE_PLACES}
    folder = parent_of(path)
    while folder:
        place = guard.fold(folder)
        if place in vague:
            return None
        if place in known:
            return known[place]
        folder = parent_of(folder)
    return None


def big_files(
    disk: Disk, data: Path, *, drive: str, kind: str, days: int, locked: bool, text: str, now: float
) -> dict[str, Any]:
    """Big files, filtered by kind, age and search word."""
    wanted = KINDS.get(kind)
    needle = text.strip().lower()
    known = items.hints(data)
    rows: list[dict[str, Any]] = []
    count = size = 0
    for facts in disk.big_files(drive, BIG_FILE):
        path = facts["path"]
        if needle and needle not in path.lower():
            continue
        if wanted and os.path.splitext(path)[1].lower() not in wanted:
            continue
        if days and now - max(facts["mtime"], facts["ctime"]) < days * 86_400:
            continue
        if not locked and not guard.allowed_at_a_glance(path):
            continue
        if len(rows) < MAX_ROWS:
            if not os.path.lexists(long_path(path)):
                continue
            rows.append(describe(path, facts["size"], 1, facts["mtime"], False, belongs_to(path, known)))
        count += 1
        size += facts["size"]
    return {"rows": rows, "count": count, "size": size}


def video_places(data: Path) -> list[str]:
    """The Videos folder and the galleries from the user's own list."""
    places = [FOLDERS.get("videos") or HOME + r"\Videos"]
    for item in items.load(data):
        if item.get("kind") == "gallery":
            places += [path for path in items.paths(item) if path not in places]
    return places


def videos(previews: media.Previews, data: Path) -> list[dict[str, Any]]:
    """All videos from these folders, the biggest first."""
    rows = []
    for root in video_places(data):
        for folder, _, names in os.walk(root):
            for name in names:
                if os.path.splitext(name)[1].lower() not in media.VIDEO:
                    continue
                path = os.path.join(folder, name)
                try:
                    info = os.stat(path)
                except OSError:
                    continue
                inner = os.path.relpath(folder, root)
                key = previews.key(path, info.st_size, info.st_mtime)
                rows.append(
                    {
                        "path": path,
                        "name": name,
                        "source": root,
                        "group": "" if inner == "." else inner.split("\\")[0],
                        "size": info.st_size,
                        "changed": info.st_mtime,
                        "seconds": previews.seconds(key),
                    }
                )
    return sorted(rows, key=lambda row: row["size"], reverse=True)
