"""Monitors, their modes and the mouse setting, read and set through user32."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

ENUM_CURRENT = -1
DM_BITSPERPEL, DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY = 0x40000, 0x80000, 0x100000, 0x400000
CDS_UPDATEREGISTRY, CDS_TEST = 0x1, 0x2
ATTACHED, PRIMARY = 0x1, 0x4
DM_INTERLACED = 0x2
SPI_GETMOUSE, SPI_SETMOUSE = 0x3, 0x4
SPIF_SAVE_AND_TELL = 0x1 | 0x2

_user32 = ctypes.WinDLL("user32", use_last_error=True)


class _Mode(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", wintypes.LONG),
        ("dmPositionY", wintypes.LONG),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", wintypes.SHORT),
        ("dmDuplex", wintypes.SHORT),
        ("dmYResolution", wintypes.SHORT),
        ("dmTTOption", wintypes.SHORT),
        ("dmCollate", wintypes.SHORT),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmReserved", wintypes.DWORD * 8),
    ]


class _Device(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


def _devices(adapter: str | None = None) -> list[_Device]:
    found, index = [], 0
    while True:
        device = _Device(cb=ctypes.sizeof(_Device))
        if not _user32.EnumDisplayDevicesW(adapter, index, ctypes.byref(device), 1 if adapter else 0):
            return found
        found.append(device)
        index += 1


def _mode(name: str, index: int) -> _Mode | None:
    mode = _Mode(dmSize=ctypes.sizeof(_Mode))
    return mode if _user32.EnumDisplaySettingsExW(name, index, ctypes.byref(mode), 0) else None


def _modes(name: str) -> list[_Mode]:
    found, index = [], 0
    while (mode := _mode(name, index)) is not None:
        found.append(mode)
        index += 1
    return found


def monitors() -> list[dict[str, Any]]:
    """Connected screens with the mode in use and the best refresh rate at that resolution."""
    result = []
    for adapter in _devices():
        current = _mode(adapter.DeviceName, ENUM_CURRENT) if adapter.StateFlags & ATTACHED else None
        if current is None:
            continue
        same_size = [
            mode.dmDisplayFrequency
            for mode in _modes(adapter.DeviceName)
            if (mode.dmPelsWidth, mode.dmPelsHeight, mode.dmBitsPerPel)
            == (current.dmPelsWidth, current.dmPelsHeight, current.dmBitsPerPel)
            and not mode.dmDisplayFlags & DM_INTERLACED
        ]
        panels = _devices(adapter.DeviceName)
        result.append(
            {
                "id": adapter.DeviceName,
                "monitor_id": panels[0].DeviceID if panels else "",
                "gpu": adapter.DeviceString,
                "primary": bool(adapter.StateFlags & PRIMARY),
                "width": current.dmPelsWidth,
                "height": current.dmPelsHeight,
                "hz": current.dmDisplayFrequency,
                "max_hz": max(same_size, default=current.dmDisplayFrequency),
                "rates": sorted(set(same_size)),
            }
        )
    return result


def read_rate(target: dict[str, str]) -> int:
    mode = _mode(target["display"], ENUM_CURRENT)
    if mode is None:
        raise OSError("display not found")
    return mode.dmDisplayFrequency


def write_rate(target: dict[str, str], rate: int) -> None:
    """Sets the refresh rate after Windows has confirmed that the mode is possible."""
    mode = _mode(target["display"], ENUM_CURRENT)
    if mode is None:
        raise OSError("display not found")
    mode.dmDisplayFrequency = rate
    mode.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL | DM_DISPLAYFREQUENCY
    for flags in (CDS_TEST, CDS_UPDATEREGISTRY):
        code = _user32.ChangeDisplaySettingsExW(target["display"], ctypes.byref(mode), None, flags, None)
        if code:
            raise OSError(f"Windows refused {rate} Hz (code {code})")


def read_mouse(_target: dict[str, str]) -> list[int]:
    """Two thresholds and the acceleration switch of the pointer."""
    values = (ctypes.c_int * 3)()
    if not _user32.SystemParametersInfoW(SPI_GETMOUSE, 0, values, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return list(values)


def write_mouse(_target: dict[str, str], state: list[int]) -> None:
    values = (ctypes.c_int * 3)(*state)
    if not _user32.SystemParametersInfoW(SPI_SETMOUSE, 0, values, SPIF_SAVE_AND_TELL):
        raise ctypes.WinError(ctypes.get_last_error())
