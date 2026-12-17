"""Gathers everything about this PC and keeps the last result on disk."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ..core import powershell, store
from . import device_tree, native

PARTS = ("machine", "network", "state")


def switches() -> list[dict[str, Any]]:
    """Devices that Windows may switch off to save power."""
    found = powershell.devices.ask({"action": "power-list"}).get("value") or []
    return device_tree.devices([found] if isinstance(found, dict) else found)


NATIVE: dict[str, Callable[[], Any]] = {
    "core_classes": native.core_classes,
    "microcode": native.microcode,
    "gpu_scheduling": native.gpu_scheduling,
    "nvidia": native.nvidia,
    "screens": native.screens,
    "power": native.power_state,
    "switches": switches,
}
# What has to be read again after a change of this kind
TOUCHED = {
    "nic": "network",
    "tcp-window": "network",
    "refresh-rate": "screens",
    "power-scheme": "power",
    "power-value": "power",
    "device-power": "switches",
}
LISTS = ("battery", "cpu", "gpus", "disks", "volumes", "adapters", "audio", "monitors")
FORMAT = 1


def collect(report: Callable[[float, str], None] = lambda _part, _note: None) -> dict[str, Any]:
    """Asks Windows. Whatever fails ends up in `errors`, never as an invented value."""
    facts: dict[str, Any] = {"format": FORMAT, "at": time.time(), "errors": {}}
    done = 0
    total = len(PARTS) + len(NATIVE)
    with ThreadPoolExecutor(max_workers=total) as pool:
        scripts = {part: pool.submit(powershell.run, "inventory.ps1", {"Part": part}, 120) for part in PARTS}
        natives = {name: pool.submit(read) for name, read in NATIVE.items()}
        for name, future in {**natives, **scripts}.items():
            try:
                answer = future.result()
            except (OSError, powershell.ScriptError, ValueError, KeyError) as error:
                facts["errors"][name] = str(error)
                answer = {} if name in scripts else None
            if name in scripts:
                facts["errors"].update(answer.pop("errors", None) or {})
                facts.update({key: _shape(key, _clean(value)) for key, value in answer.items()})
            else:
                facts[name] = answer
            done += 1
            report(done / total, name)
    return facts


def _shape(key: str, value: Any) -> Any:
    """PowerShell turns a list with one entry into the entry itself. Undo that."""
    if key not in LISTS or isinstance(value, list):
        return value
    return [value] if value else ([] if key == "battery" else None)


def _clean(value: Any) -> Any:
    """PowerShell writes an empty result as {}. For us that means: not available."""
    if isinstance(value, dict):
        return {key: _clean(entry) for key, entry in value.items()} or None
    if isinstance(value, list):
        return [_clean(entry) for entry in value]
    return value


def load(data: Path) -> dict[str, Any] | None:
    saved = store.load(data / "inventory.json")
    return saved if isinstance(saved, dict) and saved.get("format") == FORMAT else None


def refresh_after(data: Path, kinds: set[str]) -> None:
    """Reads only those parts again that a change has touched."""
    facts = load(data)
    parts = {TOUCHED[kind] for kind in kinds if kind in TOUCHED}
    if not facts or not parts:
        return
    for part in parts:
        try:
            if part in PARTS:
                answer = powershell.run("inventory.ps1", {"Part": part}, 120)
                answer.pop("errors", None)
                facts = {**facts, **{key: _shape(key, _clean(value)) for key, value in answer.items()}}
            else:
                facts = {**facts, part: NATIVE[part]()}
        except (OSError, powershell.ScriptError):
            continue
    store.save(data / "inventory.json", facts)


def refresh(data: Path, report: Callable[[float, str], None] = lambda _part, _note: None) -> dict[str, Any]:
    facts = collect(report)
    store.save(data / "inventory.json", facts)
    return facts
