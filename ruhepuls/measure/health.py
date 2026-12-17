"""Is this PC healthy? Checks with evidence instead of a score.

Every check returns `good`, `attention`, `problem` or `unknown` together with the facts behind it.
Nothing is added up to a number, because such a number would mean nothing.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from typing import Any

GOOD, ATTENTION, PROBLEM, UNKNOWN = "good", "attention", "problem", "unknown"
GB = 2**30
# Intel's fix for the voltage problem of 13th and 14th generation desktop processors
INTEL_FIXED_MICROCODE = 0x12B
INTEL_AFFECTED = re.compile(r"i[579]-1[34]\d{3}(K|KF|KS|F)?\b")
JEDEC_TOP = {"DDR4": 2666, "DDR5": 5600}
ZEN_SWEET_SPOT = {"DDR4": 3600, "DDR5": 6000}
REBAR_SERIES = 30
OLD_UPDATE_DAYS = 42  # updates come every four to five weeks, a few days of delay are normal

Profile = dict[str, Any]


def check(entry: str, state: str, reason: str, page: str = "", /, **facts: Any) -> dict[str, Any]:
    """`reason` is a key in the text catalogue, `page` the place where something can be done."""
    return {"id": entry, "state": state, "reason": reason, "page": page, "facts": facts}


def run(profile: Profile) -> list[dict[str, Any]]:
    """All checks, the most urgent first."""
    order = {PROBLEM: 0, ATTENTION: 1, UNKNOWN: 2, GOOD: 3}
    found = [row for part in CHECKS for row in part(profile)]
    return sorted(found, key=lambda row: order[row["state"]])


def _windows(profile: Profile) -> Iterator[dict[str, Any]]:
    os = profile["os"]
    if not os:
        yield check("windows", UNKNOWN, "unreadable-windows")
        return
    plain = "Windows 11" if os["win11"] else "Windows 10"
    name = str(os.get("caption")).replace("Microsoft ", "") if os["server"] else plain
    name = f"{name} {os.get('release') or ''}".strip()
    if os["supported"] is False:
        yield check("windows", PROBLEM, "windows-ended", name=name, end=os["support_end"])
    elif os["supported"] is None:
        yield check("windows", UNKNOWN, "windows-unlisted", name=name, build=os.get("build"))
    else:
        yield check("windows", GOOD, "windows-supported", name=name, end=os["support_end"])
    updates = profile["updates"] or {}
    if updates.get("reboot"):
        yield check("reboot", ATTENTION, "reboot-pending")
    latest = updates.get("latest")
    if latest and os["supported"] is not False and _days_since(latest) >= OLD_UPDATE_DAYS:
        yield check("updates", ATTENTION, "updates-old", "care", date=latest)


def _days_since(day: str) -> int:
    return (datetime.now(UTC).date() - date.fromisoformat(day)).days


def _space(profile: Profile) -> Iterator[dict[str, Any]]:
    for volume in profile["volumes"] or []:
        share = volume["free"] / volume["bytes"] if volume["bytes"] else 0
        facts = {"letter": volume["letter"], "free": volume["free"], "bytes": volume["bytes"]}
        if share < 0.05 or volume["free"] < 5 * GB:
            yield check(f"space-{volume['letter']}", PROBLEM, "space-full", "storage", **facts)
        elif share < 0.12:
            yield check(f"space-{volume['letter']}", ATTENTION, "space-low", "storage", **facts)
        else:
            yield check(f"space-{volume['letter']}", GOOD, "space-fine", "storage", **facts)


def _disks(profile: Profile) -> Iterator[dict[str, Any]]:
    for index, disk in enumerate(profile["disks"] or []):
        facts = {"name": disk["name"], "health": disk["health"]}
        if disk["health"] not in ("Healthy", "Unknown", ""):
            yield check(f"disk-{index}", PROBLEM, "disk-failing", **facts)
        elif disk["system"] and disk["media"] == "HDD":
            yield check(f"disk-{index}", ATTENTION, "disk-slow-system", **facts)
        elif disk["system"]:
            yield check(f"disk-{index}", GOOD, "disk-fine", **facts)


def _crashes(profile: Profile) -> Iterator[dict[str, Any]]:
    events = profile["events"]
    if not events:
        yield check("stability", UNKNOWN, "unreadable-events")
        return
    since = events.get("since")

    def count(name: str) -> int:
        return (events.get(name) or {}).get("count") or 0

    rows = (
        ("bluescreen", PROBLEM, 1),
        ("hardware", PROBLEM, 1),
        ("disk", PROBLEM, 3),
        ("display_reset", ATTENTION, 1),
        ("sudden_off", ATTENTION, 2),
    )
    quiet = True
    for name, state, least in rows:
        if count(name) >= least:
            quiet = False
            yield check(f"events-{name}", state, f"events-{name}", count=count(name), since=since)
    if quiet:
        yield check("stability", GOOD, "events-none", since=since)


def _processor(profile: Profile) -> Iterator[dict[str, Any]]:
    cpu = profile["cpu"]
    if not cpu or cpu["vendor"] != "intel" or not INTEL_AFFECTED.search(cpu["name"]):
        return
    facts = {"name": cpu["name"], "bios": (profile["bios"] or {}).get("version")}
    code = cpu.get("microcode")
    if code is None:
        yield check("intel-voltage", UNKNOWN, "intel-unreadable", **facts)
    elif code < INTEL_FIXED_MICROCODE:
        yield check("intel-voltage", PROBLEM, "intel-old", code=f"0x{code:X}", **facts)
    else:
        yield check("intel-voltage", GOOD, "intel-fixed", code=f"0x{code:X}", **facts)


def _memory(profile: Profile) -> Iterator[dict[str, Any]]:
    ram = profile["ram"]
    if not ram or not ram["modules"]:
        yield check("memory", UNKNOWN, "unreadable-memory")
        return
    facts = {name: ram.get(name) for name in ("bytes", "type", "running", "rated", "channels")}
    if ram["soldered"] or not ram["running"]:
        yield check("memory", GOOD, "memory-soldered" if ram["soldered"] else "memory-size", "hardware", **facts)
        return
    yield _memory_speed(profile, ram, facts)
    if ram["channels"] == 1:
        yield check("memory-channel", ATTENTION, "memory-single", "hardware", **facts)


def _memory_speed(profile: Profile, ram: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    running, rated = ram["running"], ram["rated"] or 0
    amd = (profile["cpu"] or {}).get("vendor") == "amd"
    if rated <= running * 1.05:
        return check("memory", GOOD, "memory-full-speed", "hardware", **facts)
    if amd and running >= ZEN_SWEET_SPOT.get(ram["type"], 10**6):
        return check("memory", GOOD, "memory-zen-sweet-spot", "hardware", **facts)
    if running <= JEDEC_TOP.get(ram["type"], 0):
        return check("memory", ATTENTION, "memory-profile-off", "hardware", **facts)
    return check("memory", GOOD, "memory-below-rated", "hardware", **facts)


def _graphics(profile: Profile) -> Iterator[dict[str, Any]]:
    gpu = profile["gpu"]
    if not gpu:
        yield check("graphics", UNKNOWN, "unreadable-graphics")
        return
    facts = {"name": gpu["name"], "driver": gpu["driver_shown"], "date": gpu.get("driver_date")}
    if gpu["kind"] == "basic" and not profile["virtual"]:
        yield check("graphics", PROBLEM, "graphics-no-driver", "graphics", **facts)
        return
    yield check("graphics", GOOD, "graphics-driver", "graphics", **facts)
    reading = gpu.get("reading") or {}
    lanes, most = reading.get("pcie.link.width.current"), reading.get("pcie.link.width.max")
    if lanes and most and lanes < most:
        yield check("graphics-lanes", ATTENTION, "graphics-lanes", "graphics", lanes=lanes, most=most, **facts)
    if gpu["rebar"] is False and (gpu["series"] or 0) >= REBAR_SERIES:
        yield check("graphics-rebar", ATTENTION, "graphics-rebar-off", "graphics", **facts)


def _screens(profile: Profile) -> Iterator[dict[str, Any]]:
    if profile["virtual"]:
        return
    slow = [screen for screen in profile["screens"] if screen["max_hz"] - screen["hz"] > 1]
    for screen in slow:
        facts = {"name": screen["name"], "hz": screen["hz"], "max": screen["max_hz"]}
        yield check(f"screen-{screen['id']}", ATTENTION, "screen-slow", "optimize", **facts)
    if profile["screens"] and not slow:
        best = max(profile["screens"], key=lambda screen: screen["hz"])
        yield check("screens", GOOD, "screens-fast", name=best["name"], hz=best["hz"])


def _line(profile: Profile) -> Iterator[dict[str, Any]]:
    adapters, uplink = profile["adapters"], profile["uplink"]
    if adapters is None:
        yield check("network", UNKNOWN, "unreadable-network")
        return
    for card in adapters:
        slow = card["kind"] == "ethernet" and card["up"] and card["max_bps"] and card["bps"] * 5 < card["max_bps"]
        if slow:
            facts = {"name": card["name"], "bps": card["bps"], "most": card["max_bps"]}
            yield check(f"link-{card['name']}", ATTENTION, "link-slow", "network", **facts)
    if uplink and uplink.get("virtual") and not profile["virtual"]:
        yield check("vpn", ATTENTION, "vpn-active", "network", name=uplink["name"])
    elif any(card["up"] for card in adapters):
        yield check("network", GOOD, "network-up", "network", name=next(c for c in adapters if c["up"])["model"])


def _protection(profile: Profile) -> Iterator[dict[str, Any]]:
    security = profile["security"]
    if not security:
        yield check("protection", UNKNOWN, "unreadable-protection")
        return
    active = [entry["name"] for entry in security.get("antivirus") or [] if entry["active"]]
    if active:
        yield check("protection", GOOD, "protection-on", name=", ".join(active))
    else:
        yield check("protection", PROBLEM, "protection-off")
    if security.get("secure_boot") == 0:
        yield check("secure-boot", ATTENTION, "secure-boot-off")


CHECKS: tuple[Callable[[Profile], Iterator[dict[str, Any]]], ...] = (
    _windows,
    _space,
    _disks,
    _crashes,
    _processor,
    _memory,
    _graphics,
    _screens,
    _line,
    _protection,
)
