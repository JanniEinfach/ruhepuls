"""Where things live. Program files and user data are strictly separated."""

from __future__ import annotations

import ctypes
import os
import uuid
from ctypes import wintypes
from pathlib import Path

from .. import APP_NAME

PACKAGE = Path(__file__).resolve().parent.parent
ROOT = PACKAGE.parent
SCRIPTS = PACKAGE / "scripts"

KNOWN_FOLDERS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "saved_games": "4C5C32FF-BB9D-43B0-B5B4-2D72E54EAAA4",
}


def _known_folder(guid: str) -> str:
    """Asks Windows for a personal folder. People move these, for example into OneDrive."""
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    raw = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    pointer = ctypes.c_wchar_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, None, ctypes.byref(pointer)):
        return ""
    path = pointer.value or ""
    ole32.CoTaskMemFree(ctypes.cast(pointer, ctypes.c_void_p))
    return path


SYSTEM_DRIVE = os.environ.get("SystemDrive", "C:") + "\\"
WINDOWS = os.environ.get("SystemRoot", SYSTEM_DRIVE + "Windows")
PROGRAM_DATA = os.environ.get("ProgramData", SYSTEM_DRIVE + "ProgramData")
PROGRAM_FILES = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", SYSTEM_DRIVE + "Program Files")
PROGRAM_FILES_X86 = os.environ.get("ProgramFiles(x86)", SYSTEM_DRIVE + "Program Files (x86)")
HOME = os.path.expanduser("~")
LOCAL = os.environ.get("LOCALAPPDATA", HOME + r"\AppData\Local")
ROAMING = os.environ.get("APPDATA", HOME + r"\AppData\Roaming")
FOLDERS = {name: _known_folder(guid) for name, guid in KNOWN_FOLDERS.items()}


def data_dir() -> Path:
    """Folder for settings, history and measurements of this user.

    A folder `data` next to start.py makes the program portable: everything stays in there.
    """
    if chosen := os.environ.get("RUHEPULS_DATA"):
        return Path(chosen)
    portable = ROOT / "data"
    return portable if portable.is_dir() else Path(LOCAL) / APP_NAME


class _Guid(wintypes.BYTE * 16):
    """16 raw bytes, used where Windows wants a GUID pointer."""


def guid_bytes(text: str) -> _Guid:
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)
