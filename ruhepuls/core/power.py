"""Windows power plans through powrprof.dll, the same interface the control panel uses."""

from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes

from .paths import guid_bytes

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
ASPM = ("501a4d13-42af-4429-9fd1-a8218c268e20", "ee12f906-d277-404b-b6da-e5fa1a576df5")
USB_SUSPEND = ("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226")

_dll = ctypes.WinDLL("powrprof")
_kernel32 = ctypes.windll.kernel32
ACCESS_SCHEME = 16


def _check(code: int) -> None:
    if code:
        raise ctypes.WinError(code)


def active() -> str:
    pointer = ctypes.c_void_p()
    _check(_dll.PowerGetActiveScheme(None, ctypes.byref(pointer)))
    raw = ctypes.string_at(pointer, 16)
    _kernel32.LocalFree(pointer)
    return str(uuid.UUID(bytes_le=raw))


def activate(scheme: str) -> None:
    _check(_dll.PowerSetActiveScheme(None, ctypes.byref(guid_bytes(scheme))))


def schemes() -> dict[str, str]:
    """All installed plans: id -> name."""
    found: dict[str, str] = {}
    index = 0
    while True:
        raw = (ctypes.c_byte * 16)()
        size = wintypes.DWORD(16)
        if _dll.PowerEnumerate(None, None, None, ACCESS_SCHEME, index, ctypes.byref(raw), ctypes.byref(size)):
            return found
        scheme = str(uuid.UUID(bytes_le=bytes(raw)))
        found[scheme] = _name(scheme)
        index += 1


def _name(scheme: str) -> str:
    size = wintypes.DWORD(0)
    guid = guid_bytes(scheme)
    _dll.PowerReadFriendlyName(None, ctypes.byref(guid), None, None, None, ctypes.byref(size))
    if not size.value:
        return scheme
    buffer = ctypes.create_string_buffer(size.value)
    if _dll.PowerReadFriendlyName(None, ctypes.byref(guid), None, None, buffer, ctypes.byref(size)):
        return scheme
    return buffer.raw.decode("utf-16-le").rstrip("\0")


def _path(target: dict[str, str]) -> tuple:
    return tuple(ctypes.byref(guid_bytes(target[name])) for name in ("scheme", "group", "setting"))


def read_value(target: dict[str, str]) -> int:
    """Mains value of one plan setting."""
    number = wintypes.DWORD()
    _check(_dll.PowerReadACValueIndex(None, *_path(target), ctypes.byref(number)))
    return number.value


def write_value(target: dict[str, str], number: int) -> None:
    _check(_dll.PowerWriteACValueIndex(None, *_path(target), number))
    if active() == target["scheme"]:
        activate(target["scheme"])  # Windows takes over changed values only when the plan is set again


def duplicate(source: str) -> str:
    """Copies a plan. Used by tests, so that they never touch a plan that is in use."""
    pointer = ctypes.c_void_p()
    _check(_dll.PowerDuplicateScheme(None, ctypes.byref(guid_bytes(source)), ctypes.byref(pointer)))
    raw = ctypes.string_at(pointer, 16)
    _kernel32.LocalFree(pointer)
    return str(uuid.UUID(bytes_le=raw))


def delete(scheme: str) -> None:
    _check(_dll.PowerDeleteScheme(None, ctypes.byref(guid_bytes(scheme))))
