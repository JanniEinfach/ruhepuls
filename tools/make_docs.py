"""Writes docs/settings.md from the catalogue and the texts, so that both always match.

python tools/make_docs.py            writes the file
python tools/make_docs.py --check    fails if it is out of date (used by the tests)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from helpers import FakeRegistry, pc  # noqa: E402

from ruhepuls import catalog, texts  # noqa: E402
from ruhepuls.catalog import defaults, windows  # noqa: E402
from ruhepuls.core.handlers import HANDLERS, label  # noqa: E402
from ruhepuls.core.model import Goal, Setting  # noqa: E402

TARGET = ROOT / "docs" / "settings.md"
MACHINES = ("amd_gamer", "intel_hybrid", "two_die_x3d", "office_laptop", "virtual_machine")
HEAD = """# Settings

Everything Ruhepuls can change, with the catch and the exact places. This page is made from the
program itself (`tools/make_docs.py`), so it cannot fall behind. What is offered on a PC depends on
its hardware, its state and the goal chosen by the user.

Every change is shown before it is made, the previous value is stored, and each change can be undone
on its own. See [risk and rollback](risk-and-rollback.md).
"""
PLACEHOLDERS = {
    "name": "the display",
    "max": "its highest",
    "list": "the affected properties",
    "device": "a device",
    "program": "A program",
    "command": "its command line",
    "card": "the network card",
}


TITLES = {  # where the title in the window is the name of a device or program
    "startup-off": "Stop a program from starting with Windows",
    "startup-on": "Let a program start with Windows",
    "refresh-rate": "Set a display to its highest refresh rate",
}


def leftovers() -> dict[tuple[str, str, str], dict[str, Any]]:
    """A registry in which every known tweak has left its traces."""
    values = {}
    for entry in defaults.entries():
        for value in entry.get("values", []):
            flag = value.get("flag", {})
            state: dict[str, Any] = {"type": "dword", "data": flag.get("equals", [77])[0]}
            if flag.get("empty"):
                state = {"type": "multi", "data": []}
            if "pattern" in flag:
                state = {"type": "binary", "data": "2" * 48}
            values[(value["root"], value["path"], value["name"])] = state
    return values


def everything() -> dict[str, Setting]:
    """One example of every setting, collected from PCs that differ as much as possible."""
    device = {"id": "X", "name": "x", "kind": "usb", "switches": [{"id": "X_0", "enabled": True}], "attached": []}
    program = {"id": "x", "name": "x", "title": "x", "command": "x", "protection": False}
    switch = {"root": "HKCU", "path": f"{catalog.devices.APPROVED}\\Run", "name": "<program>"}
    found: dict[str, Setting] = {}
    for values in (leftovers(), {}):
        for goal in Goal:
            for name in MACHINES:
                machine = pc(name, tcp={"autotuning": "Disabled"}, delivery={"mode": "Internet"})
                if goal == Goal.QUIET and machine["power"]:
                    machine["power"] = {**machine["power"], "plan": windows.power.SAVER}
                with FakeRegistry(values):
                    for setting in catalog.build(machine, goal, [device]):
                        found.setdefault(setting.text, setting)
    for state in (True, False):
        original = catalog.devices.startup_items
        catalog.devices.startup_items = lambda on=state: [{**program, "enabled": on, "switch": switch}]
        try:
            for setting in catalog.devices.startup():
                found[setting.text] = setting
        finally:
            catalog.devices.startup_items = original
    found["default-tcp-ack"] = next(iter(_acknowledge()))
    return found


def _acknowledge() -> list[Setting]:
    """The per-card TCP values, which only exist where somebody has set them."""
    card = "{network card}"
    spots = {
        ("HKLM", f"{defaults.INTERFACES}\\{card}", name): {"type": "dword", "data": 1} for name in defaults.ACK_NAMES
    }
    registry = defaults.registry
    before = registry.subkeys, registry.read
    registry.subkeys = lambda _root, _path: [card]
    registry.read = lambda target: spots[(target["root"], target["path"], target["name"])]
    try:
        return list(defaults._acknowledge())
    finally:
        registry.subkeys, registry.read = before


def say(key: str) -> str:
    text = texts.find("en", key)
    return texts.PLACE.sub(lambda hit: PLACEHOLDERS.get(hit[1], "…"), text) if isinstance(text, str) else ""


def section(setting: Setting) -> list[str]:
    key = f"settings.{setting.text}"
    admin = any(HANDLERS[step.kind].admin(step.target) for step in setting.steps)
    places = dict.fromkeys(_place(step.kind, step.target) for step in setting.steps)
    traits = [say(f"risk.{setting.risk.value}"), say(f"restart.{setting.restart.value}")]
    traits += ["needs administrator rights"] if admin else []
    title = TITLES.get(setting.text) or say(f"{key}.title")
    lines = [f"### {title}", "", f"*{', '.join(traits)}*", "", say(f"{key}.what"), ""]
    lines += [f"**The catch:** {say(f'{key}.trade')}", "", "Places:", ""]
    lines += [f"- `{place}`" for place in places]
    if setting.sources:
        lines += ["", "Sources: " + ", ".join(f"<{source}>" for source in setting.sources)]
    return [*lines, ""]


def _place(kind: str, target: dict[str, Any]) -> str:
    if kind == "nic":
        return f"advanced property {target['name']} of the network card"
    if kind == "device-power":
        return "MSPower_DeviceEnable of the device (WMI, root\\wmi)"
    if kind == "refresh-rate":
        return "ChangeDisplaySettingsEx, refresh rate of the display"
    if kind == "power-value":
        return f"powercfg, active plan, {target['group']} / {target['setting']}, on mains"
    return label(kind, target)


def document() -> str:
    found = everything()
    missing = set(texts.find("en", "settings")) - set(found)
    if missing:
        raise SystemExit(f"no example for: {', '.join(sorted(missing))}")
    lines = [HEAD]
    for module in texts.find("en", "module"):
        group = [setting for setting in found.values() if setting.module == module]
        if group:
            name = say(f"module.{module}")
            lines += [f"## {name}{' (tweak leftovers)' if module.startswith('defaults-') else ''}", ""]
            for setting in sorted(group, key=lambda setting: setting.text):
                lines += section(setting)
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    text = document()
    if "--check" in sys.argv:
        sys.exit(0 if TARGET.read_text(encoding="utf-8") == text else "docs/settings.md is out of date")
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"{TARGET.relative_to(ROOT)}: {text.count('### ')} settings")
