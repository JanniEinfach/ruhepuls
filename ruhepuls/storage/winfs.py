"""Small Windows tools: delete exactly, measure exactly, switch rights on.

`unlink` deletes exactly one entry. Of a link only the link disappears, never its target. Read-only
files are no obstacle. With backup rights (only in the elevated helper) it also works for files of
other owners, without changing any permissions.
"""

from __future__ import annotations

import ctypes
import os
import stat as stat_flags
from collections.abc import Iterator
from ctypes import wintypes
from dataclasses import dataclass

from .scan import ODD_SIZE, is_link, long_path, plain_path, size_on_disk

DELETE = 0x00010000
SHARE_ALL = 0x7
OPEN_EXISTING = 3
BACKUP_SEMANTICS = 0x02000000
OPEN_REPARSE_POINT = 0x00200000
DISPOSITION_INFO_EX = 21
DISPOSITION_FLAGS = 0x1 | 0x2 | 0x10  # delete, at once, ignore the read-only flag
INVALID_HANDLE = wintypes.HANDLE(-1).value
LINK_CHECK_SIZE = 64 * 1024  # hard links do not matter for smaller files

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.SetFileInformationByHandle.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]


@dataclass(frozen=True)
class Size:
    """Space that really becomes free when deleted, and the number of files."""

    bytes: int
    files: int
    newest: float


def open_for_delete(path: str) -> int | None:
    """Opens an entry with the right to delete it. Links are opened themselves, not their target."""
    handle = _kernel32.CreateFileW(
        long_path(path),
        DELETE,
        SHARE_ALL,
        None,
        OPEN_EXISTING,
        BACKUP_SEMANTICS | OPEN_REPARSE_POINT,
        None,
    )
    return None if handle is None or handle == INVALID_HANDLE else handle


def close(handle: int) -> None:
    _kernel32.CloseHandle(handle)


def unlink(path: str) -> None:
    """Deletes a file, an empty folder or a link."""
    handle = open_for_delete(path)
    if handle is None:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        flags = wintypes.DWORD(DISPOSITION_FLAGS)
        if not _kernel32.SetFileInformationByHandle(
            handle, DISPOSITION_INFO_EX, ctypes.byref(flags), ctypes.sizeof(flags)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _kernel32.CloseHandle(handle)


def is_real_dir(entry: os.DirEntry) -> bool:
    """True for real folders only, not for links to folders."""
    info = entry.stat(follow_symlinks=False)
    return stat_flags.S_ISDIR(info.st_mode) and not is_link(info)


def walk_files(root: str) -> Iterator[os.DirEntry]:
    """All files below `root`, without following links."""
    stack = [long_path(root)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                entries = list(it)
        except OSError:
            continue
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if is_link(info):
                continue
            if stat_flags.S_ISDIR(info.st_mode):
                stack.append(entry.path)
            else:
                yield entry


def measure(path: str) -> Size:
    """Measures a file or folder.

    Files with several names (hard links) count once, and only if all their names are in here.
    Otherwise deleting would free no space. `newest` is the latest date of all files inside.
    """
    info = os.stat(long_path(path), follow_symlinks=False)
    if is_link(info):
        return Size(0, 1, info.st_mtime)
    if not stat_flags.S_ISDIR(info.st_mode):
        size = info.st_size
        if info.st_file_attributes & ODD_SIZE:
            size = size_on_disk(long_path(path), size)
        return Size(size if info.st_nlink <= 1 else 0, 1, max(info.st_mtime, info.st_ctime))

    total = files = 0
    newest = 0.0
    linked: dict[tuple[int, int], list[int]] = {}
    for entry in walk_files(path):
        files += 1
        try:
            light = entry.stat(follow_symlinks=False)
            size = light.st_size
            newest = max(newest, light.st_mtime, light.st_ctime)
            if light.st_file_attributes & ODD_SIZE:
                size = size_on_disk(entry.path, size)
            if size >= LINK_CHECK_SIZE:
                full = os.stat(entry.path, follow_symlinks=False)
                if full.st_nlink > 1:
                    slot = linked.setdefault((full.st_dev, full.st_ino), [0, full.st_nlink, size])
                    slot[0] += 1
                    continue
        except OSError:
            continue
        total += size
    total += sum(size for seen, links, size in linked.values() if seen >= links)
    return Size(total, files, newest or info.st_mtime)


def delete_tree(path: str) -> list[tuple[str, str]]:
    """Deletes `path` with everything inside. Returns what did not work: (path, reason)."""
    failures: list[tuple[str, str]] = []
    info = os.stat(long_path(path), follow_symlinks=False)
    if is_link(info) or not stat_flags.S_ISDIR(info.st_mode):
        _try_unlink(path, failures)
        return failures

    folders = [long_path(path)]
    order: list[str] = []
    while folders:
        folder = folders.pop()
        order.append(folder)
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError as error:
            failures.append((plain_path(folder), _reason(error)))
            continue
        for entry in entries:
            try:
                real_dir = is_real_dir(entry)
            except OSError:
                real_dir = False
            if real_dir:
                folders.append(entry.path)
            else:
                _try_unlink(entry.path, failures)
    for folder in reversed(order):
        _try_unlink(folder, failures)
    return failures


def _try_unlink(path: str, failures: list[tuple[str, str]]) -> None:
    try:
        unlink(path)
    except OSError as error:
        failures.append((plain_path(path), _reason(error)))


def _reason(error: OSError) -> str:
    known = {5: "no access or in use", 32: "in use", 33: "in use", 145: "folder is not empty"}
    return known.get(error.winerror or 0, f"Windows error {error.winerror or error.errno}")


def stay_in_background() -> None:
    """Lowers our own priority, so that a running game does not notice."""
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.SetPriorityClass(_kernel32.GetCurrentProcess(), 0x00100000)


# ---------------------------------------------------------------- rights for the helper


class _Luid(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]


class _Privilege(ctypes.Structure):
    _fields_ = [("count", wintypes.DWORD), ("luid", _Luid), ("attributes", wintypes.DWORD)]


def is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def enable_backup_rights() -> None:
    """Switches on the backup rights of an administrator for this process."""
    token = wintypes.HANDLE()
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), 0x20 | 0x8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        for name in ("SeBackupPrivilege", "SeRestorePrivilege"):
            wish = _Privilege(1, _Luid(), 0x2)
            if not _advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(wish.luid)):
                raise ctypes.WinError(ctypes.get_last_error())
            _advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(wish), 0, None, None)
            if ctypes.get_last_error():
                raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _kernel32.CloseHandle(token)
