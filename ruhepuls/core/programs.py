"""Programs: which ones are running, which ones have a window, and what their makers call them."""

from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes
from functools import cache

PROGRAM = re.compile(r'^\s*"([^"]+\.exe)"|^\s*(.+?\.exe)\b', re.IGNORECASE)
# Launchers that only start something else; their own name would mislead
CARRIERS = {
    *("rundll32", "cmd", "powershell", "pwsh", "wscript", "cscript", "msiexec"),
    *("update", "python", "pythonw", "node", "java", "javaw"),
}


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
LONGEST_PATH = 32768

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_psapi.EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_WindowFound = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_WindowFound, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def _path_of(process: int) -> str:
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process)
    if not handle:
        return ""
    try:
        text = ctypes.create_unicode_buffer(LONGEST_PATH)
        length = wintypes.DWORD(len(text))
        found = _kernel32.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(length))
        return text.value if found else ""
    finally:
        _kernel32.CloseHandle(handle)


def running() -> list[str]:
    """Paths of all running programs, as far as Windows tells."""
    ids = (wintypes.DWORD * 8192)()
    needed = wintypes.DWORD()
    if not _psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(needed)):
        return []
    count = needed.value // ctypes.sizeof(wintypes.DWORD)
    return sorted({path for path in map(_path_of, ids[:count]) if path})


def with_window() -> list[str]:
    """File names of the programs that show a window with a title."""
    owners: set[int] = set()

    def found(window: int, _extra: int) -> bool:
        if _user32.IsWindowVisible(window) and _user32.GetWindowTextLengthW(window):
            process = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(window, ctypes.byref(process))
            owners.add(process.value)
        return True

    _user32.EnumWindows(_WindowFound(found), 0)
    return sorted({os.path.basename(path) for path in map(_path_of, owners) if path}, key=str.lower)


def program_path(command: str) -> str:
    """The .exe of a command line, or nothing."""
    found = PROGRAM.match(os.path.expandvars(command))
    return (found[1] or found[2]) if found else ""


@cache
def program_title(command: str) -> str:
    """What the maker calls the program, for example 'Microsoft Edge'."""
    path = program_path(command)
    if not path or os.path.splitext(os.path.basename(path))[0].lower() in CARRIERS:
        return ""
    found = file_texts(path, {"about": "FileDescription", "product": "ProductName"})
    return found.get("about") or found.get("product") or ""


def file_texts(path: str, names: dict[str, str]) -> dict[str, str]:
    """Texts of the version information of a file, under the keys of `names`."""
    dll = ctypes.WinDLL("version")
    size = dll.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size or 1)
    if not size or not dll.GetFileVersionInfoW(path, 0, size, data):
        return {}
    place, length = ctypes.c_void_p(), wintypes.UINT()

    def ask(block: str) -> bool:
        found = dll.VerQueryValueW(data, block, ctypes.byref(place), ctypes.byref(length))
        return bool(found and length.value and place.value)

    if not ask(r"\VarFileInfo\Translation") or length.value < 4:
        return {}
    language, page = (ctypes.c_uint16 * 2).from_address(place.value or 0)
    texts = {
        key: ctypes.wstring_at(place.value or 0, length.value).split("\0")[0].strip()
        for key, name in names.items()
        if ask(rf"\StringFileInfo\{language:04x}{page:04x}\{name}")
    }
    return {key: text for key, text in texts.items() if text}
