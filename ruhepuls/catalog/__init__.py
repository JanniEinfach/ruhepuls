"""The catalogue: everything this program may change, fitted to one PC."""

from __future__ import annotations

import re
from typing import Any

from ..core.model import Goal, Setting
from . import defaults, devices, windows

# What an undo may touch. The helper checks every step against this list, so that a tampered
# history file cannot make it write somewhere else.
DYNAMIC_PLACES = (
    re.compile(
        r"^HKLM\|Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved"
        r"\\(Run|Run32|StartupFolder)\|[^|\\]+$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^HKLM\|SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces"
        r"\\\{[0-9A-F-]{36}\}\|(TcpAckFrequency|TCPNoDelay|TcpDelAckTicks)$",
        re.IGNORECASE,
    ),
)
FIXED_PLACES = {
    ("HKLM", windows.GRAPHICS, "HwSchMode"),
    ("HKLM", windows.SESSION_POWER, "HiberbootEnabled"),
    ("HKLM", windows.DELIVERY, "DODownloadMode"),
}
OTHER_KINDS = {"nic", "device-power", "tcp-window", "power-scheme", "power-value", "refresh-rate", "mouse"}


def build(profile: dict[str, Any], goal: Goal, switches: list[dict[str, Any]] | None = None) -> list[Setting]:
    """All settings that make sense to show on this PC."""
    hardware = [] if profile["virtual"] else [*devices.network(profile, goal), *devices.device_power(switches or [])]
    return [
        *windows.settings(profile, goal),
        *hardware,  # a virtual machine has no cards and switches of its own
        *defaults.settings(profile, goal),
        *devices.startup(),
    ]


def allowed(kind: str, target: dict[str, Any]) -> bool:
    """May the elevated helper write to this place at all?"""
    if kind != "registry":
        return kind in OTHER_KINDS
    spot = (target.get("root"), target.get("path"), target.get("name"))
    if spot[0] != "HKLM":
        return False
    known = {
        (value["root"], value["path"], value["name"])
        for entry in defaults.entries()
        for value in entry.get("values", [])
    }
    text = "|".join(str(part) for part in spot)
    return spot in FIXED_PLACES | known or any(pattern.match(text) for pattern in DYNAMIC_PLACES)
