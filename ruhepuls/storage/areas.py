"""Splits the system drive into areas people understand: games, videos, Windows and so on.

Every folder counts for the nearest entry above it. What belongs to no area (system folders,
restore points, bookkeeping) counts as Windows, so the sum is always exactly the used space.
"""

from __future__ import annotations

import os
from typing import Any

from ..core.paths import (
    FOLDERS,
    HOME,
    LOCAL,
    PROGRAM_DATA,
    PROGRAM_FILES,
    PROGRAM_FILES_X86,
    ROAMING,
    SYSTEM_DRIVE,
)
from . import guard
from .disk import Disk
from .items import steam_libraries
from .scan import parent_of

STASH, WINDOWS_AREA = "stash", "windows"
SYSTEM_FILES = ("pagefile.sys", "hiberfil.sys", "swapfile.sys")
LEAST_PART = 50 * 1024 * 1024  # smaller parts of an area are summed up


def _personal(name: str) -> str:
    return FOLDERS.get(name) or f"{HOME}\\{name.capitalize()}"


def _steam_homes() -> list[str]:
    return [os.path.dirname(library) for library in steam_libraries()]


def places(more: dict[str, list[str]] | None = None) -> dict[str, tuple[str, ...]]:
    """Area -> folders. Built on every call, because Steam libraries come and go. `more` holds
    the folders from the user's own list."""
    known = _known_places()
    return {area: (*folders, *(more or {}).get(area, ())) for area, folders in known.items()}


def _known_places() -> dict[str, tuple[str, ...]]:
    return {
        "games": (
            *_steam_homes(),
            PROGRAM_FILES + r"\Epic Games",
            PROGRAM_FILES + r"\Rockstar Games",
            PROGRAM_FILES + r"\EA Games",
            PROGRAM_FILES_X86 + r"\Ubisoft\Ubisoft Game Launcher\games",
            PROGRAM_FILES_X86 + r"\GOG Galaxy\Games",
            PROGRAM_FILES_X86 + r"\Battle.net",
            SYSTEM_DRIVE + "Riot Games",
            SYSTEM_DRIVE + "XboxGames",
            SYSTEM_DRIVE + "Games",
            LOCAL + r"\FiveM",
            LOCAL + r"\FortniteGame",
            LOCAL + r"\Roblox",
            LOCAL + r"\VALORANT",
            LOCAL + r"\NVIDIA",
            _personal("documents") + r"\My Games",
            _personal("documents") + r"\Rockstar Games",
            _personal("saved_games") if FOLDERS.get("saved_games") else HOME + r"\Saved Games",
        ),
        "videos": (_personal("videos"),),
        "ai": (
            HOME + r"\.ollama",
            HOME + r"\.cache",
            HOME + r"\.lmstudio",
            LOCAL + r"\Ollama",
            LOCAL + r"\Programs\Ollama",
        ),
        "programs": (
            PROGRAM_FILES,
            PROGRAM_FILES_X86,
            PROGRAM_DATA,
            LOCAL + r"\Programs",
            LOCAL + r"\Docker",
            LOCAL + r"\wsl",
        ),
        "appdata": (HOME + r"\AppData", *(HOME + "\\" + name for name in (".vscode", ".nuget", ".cargo", ".rustup"))),
        "documents": (
            *(_personal(name) for name in ("documents", "desktop", "downloads", "pictures")),
            HOME + r"\OneDrive",
        ),
        "music": (_personal("music"),),
        "bin": (SYSTEM_DRIVE + "$Recycle.Bin",),
        "other": (HOME,),
    }


def owners(stash: str, more: dict[str, list[str]] | None = None) -> dict[str, str]:
    """Which folder belongs to which area?"""
    return {**{place: area for area, group in places(more).items() for place in group}, stash: STASH}


def opened() -> set[str]:
    """Collective folders. An area lists their subfolders instead of the folders themselves."""
    steam = [home + tail for home in _steam_homes() for tail in ("", r"\steamapps", r"\steamapps\common")]
    return {
        *steam,
        PROGRAM_FILES,
        PROGRAM_FILES_X86,
        PROGRAM_FILES + r"\Epic Games",
        PROGRAM_DATA,
        SYSTEM_DRIVE + "Riot Games",
        SYSTEM_DRIVE + "XboxGames",
        HOME,
        HOME + r"\AppData",
        LOCAL,
        LOCAL + r"\Programs",
        ROAMING,
        *(_personal(name) for name in ("documents", "desktop", "music")),
    }


def overview(
    disk: Disk, used: int, stash_dir: str, stash: int, more: dict[str, list[str]] | None = None
) -> list[dict[str, Any]]:
    """Size of every area. Windows gets what is left of the used space."""
    owner = owners(stash_dir, more)
    sizes = {path: facts["size"] for path, facts in disk.sizes(list(owner)).items()}
    exact = dict(sizes)
    for path, size in sizes.items():
        above = parent_of(path)
        while above and above not in sizes:
            above = parent_of(above)
        if above:
            exact[above] -= size
    totals = {STASH: 0, **dict.fromkeys(places(), 0)}
    for path, size in exact.items():
        totals[owner[path]] += max(0, size)
    del totals[STASH]
    rows = [{"area": area, "size": size} for area, size in totals.items() if size > 0]
    rest = max(0, used - stash - sum(totals.values()))
    rows.append({"area": WINDOWS_AREA, "size": rest})
    return sorted(rows, key=lambda row: row["size"], reverse=True)


def parts_of(
    disk: Disk, area: str, stash_dir: str, more: dict[str, list[str]] | None = None
) -> tuple[list[dict[str, Any]], int]:
    """The single parts of an area and the sum of the small ones."""
    owner, collective = owners(stash_dir, more), opened()
    sizes = {path: facts["size"] for path, facts in disk.sizes(list(owner)).items()}
    if area == WINDOWS_AREA:
        return _windows_parts(disk, owner), 0
    parts: list[dict[str, Any]] = []
    small = 0
    todo = [path for path, name in owner.items() if name == area and path in sizes]
    while todo:
        path = todo.pop()
        facts = disk.entry(path)
        if not facts:
            continue
        if path in collective:
            todo += [child for child in disk.children(path) if child not in owner]
            loose = disk.files_in(path, LEAST_PART)
            parts += loose
            small += max(0, facts["own_size"] - sum(file["size"] for file in loose))
            continue
        foreign = _topmost([other for other in sizes if other.startswith(path + "\\")])
        size = max(0, facts["size"] - sum(sizes[other] for other in foreign))
        if size >= LEAST_PART:
            parts.append({**facts, "size": size})
        else:
            small += size
    return sorted(parts, key=lambda part: part["size"], reverse=True), small


def _topmost(paths: list[str]) -> list[str]:
    """Only folders that are not already inside another one of the list."""
    return [path for path in paths if not any(path.startswith(other + "\\") for other in paths)]


def _windows_parts(disk: Disk, owner: dict[str, str]) -> list[dict[str, Any]]:
    """Windows itself, the big system files and whatever else lies directly on the drive."""
    taken = {parent for path in owner for parent in _lineage(path)}
    rows = [facts for path, facts in disk.children(SYSTEM_DRIVE).items() if path not in taken]
    for name in SYSTEM_FILES:
        path = SYSTEM_DRIVE + name
        if os.path.exists(path):
            info = os.stat(path)
            rows.append({"path": path, "size": info.st_size, "files": 1, "newest": info.st_mtime})
    rows = [row for row in rows if row["size"] >= LEAST_PART]
    return sorted(rows, key=lambda row: row["size"], reverse=True)


def _lineage(path: str | None) -> list[str]:
    folders = []
    while path:
        folders.append(path)
        path = parent_of(path)
    return folders


def in_system_drive(path: str) -> bool:
    return guard.fold(path).startswith(guard.fold(SYSTEM_DRIVE))
