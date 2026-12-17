"""Network cards, device power switches and programs that start with Windows."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from typing import Any

from ..core import registry
from ..core.model import Advice, Goal, Level, Restart, Risk, Setting, Step
from ..core.paths import PROGRAM_DATA, ROAMING
from ..core.programs import program_title

NIC_SOURCES = (
    "https://learn.microsoft.com/windows-server/networking/technologies/network-subsystem/"
    "net-sub-performance-tuning-nics",
    "https://learn.microsoft.com/windows-hardware/drivers/network/standardized-inf-keywords-for-network-devices",
)
ENERGY = (
    "*EEE",
    "AdvancedEEE",
    "EEELinkAdvertisement",
    "EnableGreenEthernet",
    "PowerSavingMode",
    "ULPMode",
    "AutoPowerSaveModeEnabled",
)
MODERATION = "*InterruptModeration"
OFFLOADS = re.compile(r"^\*(TCP|UDP|IP)ChecksumOffload|^\*LsoV2")
# Deliberate choices of the owner, not signs of a tweak
PERSONAL = re.compile(
    r"^\*(WakeOn|JumboPacket|SpeedDuplex|PriorityVLANTag|PMARP|PMNS)"
    r"|^(NetworkAddress|RegVlanid|VlanID|S5WakeOnLan|WolShutdown)",
    re.IGNORECASE,
)
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
ON, OFF = "020000000000000000000000", "030000000000000000000000"
PROTECTION = re.compile(
    r"SecurityHealth|defender|malwarebytes|avast|kaspersky|bitdefender|norton|mcafee|sophos"
    r"|vgtray|vanguard|\bavg|\beset\b|\begui\b",  # short names only as whole words: OneDriveSetup
    re.IGNORECASE,
)


# ---------------------------------------------------------------------- network cards


def network(profile: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    for card in profile["adapters"] or []:
        if card["kind"] in ("ethernet", "wifi") and card["up"] and card["props"]:
            yield from _card(card, goal)


def _card(card: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    props = card["props"]
    offloads = [
        key
        for key, prop in props.items()
        if OFFLOADS.match(key) and prop["value"] == "0" and prop["default"] not in (None, "", "0")
    ]
    saving = [
        key
        for key in ENERGY
        if key in props and props[key]["value"] not in ("0", "", None) and "0" in props[key]["valid"]
    ]
    changed = [
        key
        for key, prop in props.items()
        if prop["default"] not in (None, "")
        and prop["value"] != prop["default"]
        and not PERSONAL.match(key)
        and key not in offloads
    ]
    if _offers(props, "*RSS", now="0", choice="1"):
        yield _nic(card, "nic-rss", ["*RSS"], "1", Level.RECOMMENDED)
    if offloads:
        yield _nic(card, "nic-offload", offloads, None, Level.RECOMMENDED)
    if saving:
        yield _nic(card, "nic-energy", saving, "0", Level.OPTIONAL)
    if goal == Goal.COMPETITIVE and _offers(props, MODERATION, now="1", choice="0"):
        yield _nic(card, "nic-moderation", [MODERATION], "0", Level.OPTIONAL)
    if changed:
        yield _nic(card, "nic-defaults", changed, None, Level.OPTIONAL)


def _offers(props: dict[str, Any], key: str, now: str, choice: str) -> bool:
    return key in props and props[key]["value"] == now and choice in props[key]["valid"]


def _nic(card: dict[str, Any], name: str, keys: list[str], value: str | None, level: Level) -> Setting:
    """A change of one network card. Without `value` the driver's own default is used."""
    props = card["props"]
    facts = {
        "card": card["model"],
        "name": card["name"],
        "count": len(keys),
        "list": ", ".join(props[key]["label"] for key in keys),
    }
    steps = tuple(
        Step(
            "nic",
            {"id": card["id"], "name": key, "label": card["name"]},
            props[key]["default"] if value is None else value,
        )
        for key in keys
    )
    return Setting(
        f"{name}@{card['id']}",
        name,
        "network",
        Risk.ADVANCED,
        steps,
        Advice(level, name, facts),
        Restart.ADAPTER,
        facts,
        NIC_SOURCES,
    )


# ---------------------------------------------------------------------- device power


def device_power(found: list[dict[str, Any]]) -> Iterator[Setting]:
    """One entry per device. Never a blanket change: some devices need their power saving."""
    for device in found:
        steps = tuple(
            Step("device-power", {"id": switch["id"], "label": device["name"]}, "False")
            for switch in device["switches"]
            if switch["enabled"]
        )
        if not steps:
            continue
        attached = ", ".join(device["attached"])
        facts = {"device": device["name"], "kind": device["kind"], "attached": attached}
        reason = "device-power-hub" if attached else f"device-power-{device['kind']}"
        yield Setting(
            f"device-power@{device['id']}",
            "device-power",
            "devices",
            Risk.ADVANCED,
            steps,
            Advice(Level.OPTIONAL, reason, facts),
            facts=facts,
        )


# ---------------------------------------------------------------------- startup programs


def startup() -> Iterator[Setting]:
    for item in startup_items():
        on = item["enabled"]
        facts = {
            "program": item["title"],
            "entry": item["name"],
            "command": item["command"],
            "enabled": on,
            "protection": item["protection"],
        }
        yield Setting(
            f"startup@{item['id']}",
            "startup-off" if on else "startup-on",
            "startup",
            Risk.SAFE,
            (Step("registry", item["switch"], {"type": "binary", "data": OFF if on else ON}),),
            Advice(Level.OPTIONAL, "startup-protection" if item["protection"] else "startup-entry", facts),
            facts=facts,
        )


def startup_items() -> list[dict[str, Any]]:
    """Programs from the Run keys and the two startup folders, with the switch Task Manager uses."""
    found = [
        _item(root, list_name, name, str(command))
        for root, path, list_name in (("HKCU", RUN, "Run"), ("HKLM", RUN, "Run"), ("HKLM", RUN32, "Run32"))
        for name, command in registry.values(root, path).items()
        if name and command
    ]
    for root, base in (("HKCU", ROAMING), ("HKLM", PROGRAM_DATA)):
        folder = os.path.join(base, r"Microsoft\Windows\Start Menu\Programs\Startup")
        found += [_item(root, "StartupFolder", name, os.path.join(folder, name)) for name in startup_files(folder)]
    return sorted(found, key=lambda item: item["title"].lower())


def startup_files(folder: str) -> list[str]:
    """Files of a startup folder. Folders inside do not start anything."""
    try:
        with os.scandir(folder) as entries:
            return [entry.name for entry in entries if entry.is_file() and entry.name.lower() != "desktop.ini"]
    except OSError:
        return []


def _item(root: str, list_name: str, name: str, command: str) -> dict[str, Any]:
    switch = {"root": root, "path": f"{APPROVED}\\{list_name}", "name": name}
    state = registry.value(root, switch["path"], name)
    short = re.sub(r"\.(lnk|exe|vbs|cmd|bat)$", "", name, flags=re.IGNORECASE)
    return {
        "id": f"{root}-{list_name}:{name}",
        "name": short,
        "title": program_title(command) or short,
        "command": command,
        "enabled": not (isinstance(state, str) and len(state) >= 2 and int(state[:2], 16) & 1),
        "protection": bool(PROTECTION.search(name) or PROTECTION.search(command)),
        "switch": switch,
    }
