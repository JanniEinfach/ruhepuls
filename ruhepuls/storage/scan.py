"""Measures a drive: which folder takes how much space, and since when?

Only directory entries are read (name, size, date). No file is opened, nothing is changed.
Linked folders (junctions, symlinks) are not entered, so that nothing counts twice.
"""

from __future__ import annotations

import ctypes
import multiprocessing as mp
import os
import sqlite3
import time
from collections import defaultdict
from ctypes import wintypes
from pathlib import Path

BIG_FILE = 20 * 1024 * 1024  # files from this size on are remembered one by one
CHUNK_ENTRIES = 40_000  # entries one process reads before it hands work back
FIRST_SPLIT = 400  # folders in the pot before the work is shared out
LINK_SIZE = 1024 * 1024  # from here on we check whether a file has several names

ATTR_REPARSE = 0x400
ATTR_SPARSE = 0x200
ATTR_COMPRESSED = 0x800
ATTR_OFFLINE = 0x1000
ATTR_RECALL_OPEN = 0x40000
ATTR_RECALL_DATA = 0x400000
ODD_SIZE = ATTR_SPARSE | ATTR_COMPRESSED | ATTR_OFFLINE | ATTR_RECALL_OPEN | ATTR_RECALL_DATA

TAG_SYMLINK = 0xA000000C
TAG_JUNCTION = 0xA0000003

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
_kernel32.GetCompressedFileSizeW.restype = wintypes.DWORD


def long_path(path: str) -> str:
    """Windows path in the form that allows more than 260 characters."""
    if path.startswith("\\\\?\\"):
        return path
    return "\\\\?\\" + path


def plain_path(path: str) -> str:
    return path[4:] if path.startswith("\\\\?\\") else path


def size_on_disk(path: str, fallback: int) -> int:
    """Space really used by compressed, sparse or cloud-only files."""
    high = wintypes.DWORD(0)
    ctypes.set_last_error(0)
    low = _kernel32.GetCompressedFileSizeW(path, ctypes.byref(high))
    if low == 0xFFFFFFFF and ctypes.get_last_error() != 0:
        return fallback
    return (high.value << 32) + low


def is_link(stat: os.stat_result) -> bool:
    """True for links to other places, false for OneDrive placeholders."""
    if not stat.st_file_attributes & ATTR_REPARSE:
        return False
    return stat.st_reparse_tag in (TAG_SYMLINK, TAG_JUNCTION)


def fair_share(path: str, size: int) -> int:
    """Splits the size of a file with several names (hard links) between its names."""
    try:
        return size // max(1, os.stat(path, follow_symlinks=False).st_nlink)
    except OSError:
        return size


def read_dir(path: str) -> tuple[list[str], int, int, float, list[tuple], dict, bool, int]:
    """Reads one folder: subfolders, sums, big files and file types."""
    subdirs: list[str] = []
    total = files = entries = 0
    newest = 0.0
    big: list[tuple] = []
    kinds: dict[str, list[int]] = {}
    try:
        with os.scandir(path) as it:
            for entry in it:
                entries += 1
                try:
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if is_link(stat):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append(entry.path)
                    continue
                size = stat.st_size
                if stat.st_file_attributes & ODD_SIZE:
                    size = size_on_disk(entry.path, size)
                if size >= LINK_SIZE:
                    size = fair_share(entry.path, size)
                total += size
                files += 1
                newest = max(newest, stat.st_mtime)
                suffix = os.path.splitext(entry.name)[1].lower()[:12]
                kind = kinds.setdefault(suffix, [0, 0])
                kind[0] += size
                kind[1] += 1
                if size >= BIG_FILE:
                    big.append((plain_path(entry.path), size, stat.st_mtime, stat.st_ctime))
    except OSError:
        return subdirs, total, files, newest, big, kinds, True, entries
    return subdirs, total, files, newest, big, kinds, False, entries


def scan_branch(roots: list[str]) -> tuple[list[tuple], list[tuple], dict, list[str]]:
    """Works through folders and hands the rest back after a certain amount."""
    stack = list(roots)
    records: list[tuple] = []
    big_files: list[tuple] = []
    kinds: dict[str, list[int]] = {}
    seen = 0
    while stack and seen < CHUNK_ENTRIES:
        path = stack.pop()
        subdirs, size, files, newest, big, dir_kinds, denied, entries = read_dir(path)
        seen += entries + 1
        stack.extend(subdirs)
        records.append((plain_path(path), size, files, newest, denied))
        big_files.extend(big)
        for suffix, (kind_size, kind_count) in dir_kinds.items():
            slot = kinds.setdefault(suffix, [0, 0])
            slot[0] += kind_size
            slot[1] += kind_count
    return records, big_files, kinds, stack


def parent_of(path: str) -> str | None:
    """Parent folder, None at the root of the drive."""
    parent = os.path.dirname(path)
    return None if parent == path else parent


def roll_up(records: list[tuple]) -> dict[str, list]:
    """Adds every folder to all folders above it."""
    totals: dict[str, list] = {
        path: [size, files, newest, size, files, denied] for path, size, files, newest, denied in records
    }
    for path in sorted(totals, key=lambda item: item.count("\\"), reverse=True):
        parent = parent_of(path)
        if parent is None or parent not in totals or parent == path:
            continue
        mine, above = totals[path], totals[parent]
        above[0] += mine[0]
        above[1] += mine[1]
        above[2] = max(above[2], mine[2])
    return totals


def collect(root: str, workers: int, say=lambda folders: None) -> tuple[list[tuple], list[tuple], dict]:
    """Shares the drive between several processes and gathers the results."""
    records: list[tuple] = []
    big_files: list[tuple] = []
    kinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    todo = [long_path(root)]
    while todo and len(todo) < FIRST_SPLIT:
        next_level: list[str] = []
        for path in todo:
            subdirs, size, files, newest, big, dir_kinds, denied, _ = read_dir(path)
            next_level.extend(subdirs)
            records.append((plain_path(path), size, files, newest, denied))
            big_files.extend(big)
            for suffix, (kind_size, kind_count) in dir_kinds.items():
                kinds[suffix][0] += kind_size
                kinds[suffix][1] += kind_count
        todo = next_level

    last = time.monotonic()
    with mp.Pool(workers) as pool:
        running = []
        while todo or running:
            while todo and len(running) < workers * 4:
                batch, todo = todo[:40], todo[40:]
                running.append(pool.apply_async(scan_branch, (batch,)))
            done = [job for job in running if job.ready()]
            if not done:
                time.sleep(0.02)
                continue
            running = [job for job in running if not job.ready() or job in done]
            for job in done:
                running.remove(job)
                part, part_big, part_kinds, rest = job.get()
                records.extend(part)
                big_files.extend(part_big)
                todo.extend(rest)
                for suffix, (kind_size, kind_count) in part_kinds.items():
                    kinds[suffix][0] += kind_size
                    kinds[suffix][1] += kind_count
            if time.monotonic() - last > 1:
                last = time.monotonic()
                say(len(records))
    return records, big_files, dict(kinds)


def write_db(target: Path, root: str, totals: dict, big_files: list, kinds: dict) -> None:
    """Writes a new database and swaps it in only when it is complete."""
    fresh = target.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    con = sqlite3.connect(fresh)
    con.executescript(
        """
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE dirs(path TEXT PRIMARY KEY, parent TEXT, size INTEGER, files INTEGER,
                          newest REAL, own_size INTEGER, own_files INTEGER, denied INTEGER)
                          WITHOUT ROWID;
        CREATE TABLE files(path TEXT PRIMARY KEY, size INTEGER, mtime REAL, ctime REAL)
                          WITHOUT ROWID;
        CREATE TABLE kinds(ext TEXT PRIMARY KEY, size INTEGER, files INTEGER) WITHOUT ROWID;
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
        """
    )
    con.executemany(
        "INSERT OR REPLACE INTO dirs VALUES(?,?,?,?,?,?,?,?)",
        ((path, parent_of(path), row[0], row[1], row[2], row[3], row[4], int(row[5])) for path, row in totals.items()),
    )
    con.executemany("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", big_files)
    con.executemany(
        "INSERT OR REPLACE INTO kinds VALUES(?,?,?)",
        ((ext, size, count) for ext, (size, count) in kinds.items()),
    )
    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES(?,?)",
        [("root", root), ("scanned_at", str(time.time()))],
    )
    con.execute("CREATE INDEX dirs_parent ON dirs(parent, size DESC)")
    con.execute("CREATE INDEX files_size ON files(size DESC)")
    con.commit()
    con.close()
    os.replace(fresh, target)


def scan(root: str, target: Path, workers: int | None = None, say=lambda folders: None) -> dict:
    """Complete run. Returns the key figures."""
    started = time.monotonic()
    count = workers or max(2, min(12, (os.cpu_count() or 4) - 2))
    records, big_files, kinds = collect(root, count, say)
    totals = roll_up(records)
    write_db(target, root, totals, big_files, kinds)
    top = totals.get(root) or totals[plain_path(long_path(root))]
    return {
        "seconds": round(time.monotonic() - started, 1),
        "dirs": len(totals),
        "files": top[1],
        "size": top[0],
        "denied": sum(1 for row in totals.values() if row[5]),
        "big_files": len(big_files),
    }
