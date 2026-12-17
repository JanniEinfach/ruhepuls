"""Finds values that tweak packs have changed and offers the way back to the Windows default.

Nothing here makes a PC "faster than Windows". It removes changes whose effect is unproven,
harmful or a loss of protection.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..core import registry
from ..core.model import Advice, Goal, Level, Restart, Risk, Setting, Step

LIST = Path(__file__).with_name("defaults.json")
INTERFACES = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
ACK_NAMES = ("TcpAckFrequency", "TCPNoDelay", "TcpDelAckTicks")


def entries() -> list[dict[str, Any]]:
    return json.loads(LIST.read_text(encoding="utf-8"))


def target(value: dict[str, Any]) -> dict[str, str]:
    return {name: value[name] for name in ("root", "path", "name")}


def deviates(state: dict[str, Any], flag: dict[str, Any]) -> bool:
    """Is this value one that tweak packs leave behind? Missing values never are."""
    if state.get("absent"):
        return False
    data = state.get("data")
    if flag.get("present"):
        return True
    if flag.get("empty"):
        return not [entry for entry in data or [] if entry]
    if "equals" in flag:
        return data in flag["equals"]
    if "not" in flag:
        return data not in flag["not"]
    return bool(re.match(flag["pattern"], str(data)))


def settings(profile: dict[str, Any], _goal: Goal) -> Iterator[Setting]:
    saves_energy = profile["form"] == "laptop" or (profile["cpu"] or {}).get("hybrid")
    for entry in entries():
        if entry["group"] == "services" and (profile["os"] or {}).get("server"):
            continue  # Windows Server starts other services by default
        steps = _tcp_steps(profile) if entry.get("tcp") else _registry_steps(entry)
        if not steps:
            continue
        level = Level(entry["level"])
        if entry["id"] == "power-throttling" and saves_energy:
            level = Level.RECOMMENDED
        yield Setting(
            id=f"default-{entry['id']}",
            text=f"default-{entry['id']}",
            module=f"defaults-{entry['group']}",
            risk=Risk.SAFE if entry.get("security") or entry.get("tcp") else Risk.ADVANCED,
            steps=tuple(steps),
            advice=Advice(level, _reason(entry["id"], profile), {"count": len(steps)}),
            restart=Restart(entry.get("restart", "reboot")),
            sources=tuple(entry["sources"]),
            security=bool(entry.get("security")),
        )
    yield from _acknowledge()


def _reason(name: str, profile: dict[str, Any]) -> str:
    """The block on virtualization-based security can be a leftover without any effect."""
    if name == "vbs-policy" and (profile.get("security") or {}).get("vbs") == 2:
        return "default-vbs-policy-idle"
    return f"default-{name}"


def _registry_steps(entry: dict[str, Any]) -> list[Step]:
    steps, companions = [], []
    for value in entry["values"]:
        state = registry.read(target(value))
        step = Step("registry", target(value), value["default"] or dict(registry.ABSENT))
        if value.get("with"):  # only meaningful together with a value that was found
            if not state.get("absent"):
                companions.append(step)
        elif deviates(state, value["flag"]):
            steps.append(step)
    return steps + companions if steps else []


def _tcp_steps(profile: dict[str, Any]) -> list[Step]:
    level = (profile.get("tcp") or {}).get("autotuning")
    return [Step("tcp-window", {"scope": "global"}, "Normal")] if level and level != "Normal" else []


def _acknowledge() -> Iterator[Setting]:
    """Per-adapter TCP values that only concern TCP, while most games talk over UDP."""
    places = [
        {"root": "HKLM", "path": f"{INTERFACES}\\{card}", "name": name}
        for card in registry.subkeys("HKLM", INTERFACES)
        for name in ACK_NAMES
    ]
    steps = [
        Step("registry", place, dict(registry.ABSENT)) for place in places if not registry.read(place).get("absent")
    ]
    if steps:
        yield Setting(
            id="default-tcp-ack",
            text="default-tcp-ack",
            module="defaults-network",
            risk=Risk.ADVANCED,
            steps=tuple(steps),
            advice=Advice(Level.OPTIONAL, "default-tcp-ack", {"count": len(steps)}),
            restart=Restart.REBOOT,
            sources=("https://learn.microsoft.com/windows/win32/winsock/ipproto-tcp-socket-options",),
        )
