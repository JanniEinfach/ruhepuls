"""Turns Windows' list of power switches into devices people recognise.

Windows keeps one switch per interface, and calls nearly all of them "USB Input Device". A
keyboard can have five of them. The device tree knows better: the interfaces belong to one
device, and the device has reported its real name over USB.
"""

from __future__ import annotations

import ctypes
import re
import uuid
from ctypes import wintypes
from typing import Any

REPORTED_NAME = ("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4)
FRIENDLY_NAME = ("a45c254e-df1c-4efd-8020-67d146a850e0", 14)
DEVICE_CLASS = ("a45c254e-df1c-4efd-8020-67d146a850e0", 9)
LONGEST = 400
INTERFACE = re.compile(r"&MI_\d\d", re.IGNORECASE)


class _Key(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_byte * 16), ("number", wintypes.ULONG)]


class Tree:
    """The few questions we have for the Configuration Manager of Windows."""

    def __init__(self) -> None:
        self.dll = ctypes.WinDLL("cfgmgr32")

    def find(self, instance: str) -> int | None:
        node = wintypes.DWORD()
        return node.value if not self.dll.CM_Locate_DevNodeW(ctypes.byref(node), instance, 0) else None

    def parent(self, node: int) -> int | None:
        above = wintypes.DWORD()
        return above.value if not self.dll.CM_Get_Parent(ctypes.byref(above), node, 0) else None

    def children(self, node: int) -> list[int]:
        found: list[int] = []
        below = wintypes.DWORD()
        failed = self.dll.CM_Get_Child(ctypes.byref(below), node, 0)
        while not failed:
            found.append(below.value)
            failed = self.dll.CM_Get_Sibling(ctypes.byref(below), found[-1], 0)
        return found

    def instance(self, node: int) -> str:
        text = ctypes.create_unicode_buffer(LONGEST)
        return "" if self.dll.CM_Get_Device_IDW(node, text, LONGEST, 0) else text.value

    def text(self, node: int, name: tuple[str, int]) -> str:
        key = _Key(number=name[1])
        ctypes.memmove(key.guid, uuid.UUID(name[0]).bytes_le, 16)
        kind, size = wintypes.ULONG(), wintypes.ULONG(LONGEST * 2)
        text = ctypes.create_unicode_buffer(LONGEST)
        failed = self.dll.CM_Get_DevNode_PropertyW(
            node, ctypes.byref(key), ctypes.byref(kind), text, ctypes.byref(size), 0
        )
        return "" if failed else text.value.strip()


def devices(switches: list[dict[str, Any]], tree: Tree | None = None) -> list[dict[str, Any]]:
    """One entry per device with all its switches. Devices nobody should touch are left out."""
    tree = tree or Tree()
    found: dict[str, dict[str, Any]] = {}
    for switch in switches:
        node = tree.find(re.sub(r"_\d+$", "", switch["id"]))
        if node is None:
            continue
        whole = _whole(tree, node)
        kind = _kind(tree, whole, switch)
        if not kind:
            continue
        instance = tree.instance(whole)
        entry = found.get(instance) or {
            "id": instance,
            "name": tree.text(whole, FRIENDLY_NAME) or tree.text(whole, REPORTED_NAME) or switch["name"],
            "kind": kind,
            "switches": [],
            "above": _above(tree, whole),
        }
        part = {"id": switch["id"], "enabled": switch["enabled"]}
        found[instance] = {**entry, "switches": [*entry["switches"], part]}
    return [_finish(entry, found) for entry in found.values()]


def _whole(tree: Tree, node: int) -> int:
    """The device an interface belongs to."""
    while INTERFACE.search(tree.instance(node)):
        above = tree.parent(node)
        if above is None:
            break
        node = above
    return node


def _above(tree: Tree, node: int) -> list[str]:
    chain: list[str] = []
    above = tree.parent(node)
    while above is not None and len(chain) < 12:
        chain.append(tree.instance(above))
        above = tree.parent(above)
    return chain


def _kind(tree: Tree, node: int, switch: dict[str, Any]) -> str | None:
    """Only devices where falling asleep can explain dropouts or a slow first reaction."""
    device_class, instance = switch.get("class"), tree.instance(node).upper()
    if device_class == "Net":
        return "net" if instance.startswith(("PCI\\", "USB\\")) else None
    if device_class == "USB":
        return "usb" if "hub" in switch["name"].lower() else None
    real = instance.startswith(("USB\\", "BTH"))  # virtual machines have virtual mice
    if device_class in ("HIDClass", "Mouse", "Keyboard") and real and _is_input(tree, node, 3):
        return "input"
    return None


def _is_input(tree: Tree, node: int, depth: int) -> bool:
    """Is there a keyboard or a mouse below? Lighting controllers are HID devices as well."""
    if tree.text(node, DEVICE_CLASS) in ("Keyboard", "Mouse"):
        return True
    return depth > 0 and any(_is_input(tree, child, depth - 1) for child in tree.children(node))


def _finish(entry: dict[str, Any], found: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Says for a hub which of the other devices hang on it."""
    attached = [other["name"] for other in found.values() if entry["id"] in other["above"] and other["kind"] != "usb"]
    return {**{key: entry[key] for key in ("id", "name", "kind", "switches")}, "attached": sorted(attached)}
