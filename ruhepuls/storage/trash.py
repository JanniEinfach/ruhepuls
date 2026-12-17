"""The Windows recycle bin of the system drive: size, content, emptying."""

from __future__ import annotations

import ctypes
import os
import struct
from pathlib import Path

from ..core.paths import SYSTEM_DRIVE
from . import winfs

BIN = Path(SYSTEM_DRIVE + "$Recycle.Bin")
QUIET = 0x1 | 0x2 | 0x4  # no question, no window, no sound


def _own_bins() -> list[Path]:
    """The bins we may read, which is only our own."""
    bins = []
    for folder in BIN.glob("S-1-5-21-*"):
        try:
            os.listdir(folder)
        except OSError:
            continue
        bins.append(folder)
    return bins


def content() -> list[dict]:
    """What is inside? Old place and space used, the biggest first."""
    rows = []
    for folder in _own_bins():
        for note in folder.glob("$I*"):
            body = folder / ("$R" + note.name[2:])
            if not os.path.lexists(body):
                continue
            try:
                name = _old_place(note.read_bytes())
                size = winfs.measure(str(body))
            except (OSError, ValueError, struct.error):
                continue
            rows.append({"path": name, "size": size.bytes, "files": size.files})
    return sorted(rows, key=lambda row: row["size"], reverse=True)


def _old_place(data: bytes) -> str:
    """Reads the old path from the companion file in the bin."""
    (version,) = struct.unpack_from("<q", data, 0)
    if version == 2:
        (length,) = struct.unpack_from("<i", data, 24)
        return data[28 : 28 + length * 2].decode("utf-16-le").rstrip("\0")
    return data[24 : 24 + 520].decode("utf-16-le").split("\0", 1)[0]


def empty() -> None:
    """Empties our own bin through Windows itself."""
    result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, SYSTEM_DRIVE, QUIET)
    if result not in (0, -2147418113):  # second value: was empty already
        raise ctypes.WinError(result)
