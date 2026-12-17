"""Registry values as plain states that can be read, written and put back."""

from __future__ import annotations

import contextlib
import winreg
from typing import Any

ROOTS = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
TYPES = {
    "string": winreg.REG_SZ,
    "expand": winreg.REG_EXPAND_SZ,
    "multi": winreg.REG_MULTI_SZ,
    "binary": winreg.REG_BINARY,
    "dword": winreg.REG_DWORD,
    "qword": winreg.REG_QWORD,
}
NAMES = {number: name for name, number in TYPES.items()}
VIEW = winreg.KEY_WOW64_64KEY
ABSENT = {"absent": True}


def dword(value: int) -> dict[str, Any]:
    return {"type": "dword", "data": value}


def string(value: str) -> dict[str, Any]:
    return {"type": "string", "data": value}


def read(target: dict[str, str]) -> dict[str, Any]:
    """State of one value. Binary data is written as hex text so it fits into JSON."""
    try:
        key = winreg.OpenKey(ROOTS[target["root"]], target["path"], 0, winreg.KEY_QUERY_VALUE | VIEW)
    except FileNotFoundError:
        return {**ABSENT, "key": False}
    with key:
        try:
            data, kind = winreg.QueryValueEx(key, target["name"])
        except FileNotFoundError:
            return {**ABSENT, "key": True}
    name = NAMES.get(kind, "")
    if not name:
        raise OSError(f"unsupported registry type {kind}")
    return {"type": name, "data": bytes(data or b"").hex() if name == "binary" else data}


def write(target: dict[str, str], state: dict[str, Any]) -> None:
    root, path, name = ROOTS[target["root"]], target["path"], target["name"]
    if state.get("absent"):
        _delete(root, path, name, remove_key=state.get("key") is False)
        return
    data = bytes.fromhex(state["data"]) if state["type"] == "binary" else state["data"]
    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE | VIEW) as key:
        winreg.SetValueEx(key, name, 0, TYPES[state["type"]], data)


def _delete(root: int, path: str, name: str, remove_key: bool) -> None:
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE | VIEW) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        return
    if remove_key:  # the key did not exist before us: take it away again if nothing else is in it
        with contextlib.suppress(OSError):
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | VIEW) as key:
                subkeys, values, _ = winreg.QueryInfoKey(key)
            if not subkeys and not values:
                winreg.DeleteKeyEx(root, path, VIEW)


def same(first: dict[str, Any], second: dict[str, Any]) -> bool:
    if first.get("absent") or second.get("absent"):
        return bool(first.get("absent")) == bool(second.get("absent"))
    return first == second


def value(root: str, path: str, name: str, fallback: Any = None) -> Any:
    """Shortcut for detection code: the bare value or a fallback."""
    try:
        state = read({"root": root, "path": path, "name": name})
    except OSError:
        return fallback
    return state.get("data", fallback)


def subkeys(root: str, path: str) -> list[str]:
    try:
        with winreg.OpenKey(ROOTS[root], path, 0, winreg.KEY_READ | VIEW) as key:
            return [winreg.EnumKey(key, index) for index in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def values(root: str, path: str) -> dict[str, Any]:
    try:
        with winreg.OpenKey(ROOTS[root], path, 0, winreg.KEY_READ | VIEW) as key:
            rows = [winreg.EnumValue(key, index) for index in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        return {}
    return {name: data for name, data, _ in rows}
