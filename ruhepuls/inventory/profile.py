"""Turns raw readings into a profile the advice can work with.

Every guess is marked: `source` says whether a value was reported by Windows, read from the
module's part number, or is simply not available.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

WIN11_BUILD = 22000
# End of monthly updates from Microsoft's release information and lifecycle pages (read 2026-12-17):
# first Home and Pro, then Enterprise and Education
SUPPORT_END = {
    19045: ("2025-10-14", "2025-10-14"),
    22000: ("2023-10-10", "2024-10-08"),
    22621: ("2024-10-08", "2025-10-14"),
    22631: ("2025-11-11", "2026-11-10"),
    26100: ("2026-10-13", "2027-10-12"),
    26200: ("2027-10-12", "2028-10-10"),
    26300: ("2028-10-10", "2029-10-09"),
    28000: ("2028-03-14", "2029-03-13"),
}
BUSINESS = re.compile(r"^(IoT)?Enterprise|^Education|^ServerRdsh")
OTHER_DATES = re.compile(r"Enterprise(S|SN|SEval)$|^Server(?!Rdsh)")  # LTSC and Windows Server
LAPTOP_CHASSIS = {8, 9, 10, 14, 30, 31, 32}
DESKTOP_CHASSIS = {3, 4, 5, 6, 7, 13, 15, 16, 24, 35, 36}
VIRTUAL = re.compile(r"virtual machine|vmware|virtualbox|innotek|qemu|kvm|parallels|xen|bochs", re.I)
RAM_TYPES = {24: "DDR3", 26: "DDR4", 27: "LPDDR", 28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
SOLDERED = {27, 28, 29, 30, 35}
GPU_VENDORS = {
    "10DE": "nvidia",
    "1002": "amd",
    "8086": "intel",
    "1414": "microsoft",
    "15AD": "virtual",
    "80EE": "virtual",
    "1AF4": "virtual",
}
GPU_ORDER = {"discrete": 0, "integrated": 1}
PART_PATTERNS = (
    (re.compile(r"^F[345]-(\d{4,5})[A-Z]"), 1),  # G.Skill
    (re.compile(r"^CM\w+?M\d[A-Z]?(\d{4})[CZ]\d{2}"), 1),  # Corsair
    (re.compile(r"^(?:BL|CP|CT)\w*?G(\d{2})C\d{2}[US]"), 100),  # Crucial
    (re.compile(r"^(?:KF|HX)\d(\d{2})[CS]"), 100),  # Kingston
    (re.compile(r"UD[345]-?(\d{4})"), 1),  # TeamGroup
    (re.compile(r"^AX[45]U(\d{4})"), 1),  # ADATA
    (re.compile(r"^PV\w*?G(\d{3})C"), 10),  # Patriot
)
WIFI_MEDIA, ETHERNET_MEDIUM = {1, 9}, 14


def build(facts: dict[str, Any]) -> dict[str, Any]:
    """The profile of one PC. Missing blocks become None, never a made-up value."""
    gpus = _gpus(facts)
    main = next((gpu for gpu in gpus if gpu["kind"] == "discrete"), gpus[0] if gpus else None)
    kinds = {gpu["kind"] for gpu in gpus}
    return {
        "at": facts.get("at"),
        "errors": facts.get("errors") or {},
        "os": _os(facts.get("os")),
        "form": _form(facts),
        "virtual": bool(VIRTUAL.search(_words(facts.get("computer"), "maker", "model"))),
        "computer": facts.get("computer"),
        "board": facts.get("board"),
        "bios": facts.get("bios"),
        "cpu": _cpu(facts),
        "ram": _ram(facts.get("ram"), facts.get("computer")),
        "gpus": gpus,
        "gpu": main,
        "hybrid_graphics": {"discrete", "integrated"} <= kinds,
        "screens": _screens(facts),
        "disks": facts.get("disks"),
        "volumes": sorted(facts["volumes"], key=lambda volume: volume["letter"]) if facts.get("volumes") else None,
        "adapters": _adapters(facts.get("adapters")),
        "uplink": facts.get("uplink"),
        "tcp": facts.get("tcp"),
        "audio": facts.get("audio"),
        "power": facts.get("power"),
        "battery": facts.get("battery"),
        "security": facts.get("security"),
        "updates": facts.get("updates"),
        "delivery": facts.get("delivery"),
        "events": facts.get("events"),
    }


def _words(block: dict[str, Any] | None, *names: str) -> str:
    return " ".join(str((block or {}).get(name) or "") for name in names)


def _os(block: dict[str, Any] | None) -> dict[str, Any] | None:
    if not block:
        return None
    build_number = block.get("build") or 0
    edition = str(block.get("edition"))
    dates = SUPPORT_END.get(build_number)
    end = dates[bool(BUSINESS.search(edition))] if dates and not OTHER_DATES.search(edition) else None
    boot = block.get("boot")
    server = "Server" in str(block.get("caption"))
    return {
        **block,
        "win11": build_number >= WIN11_BUILD and not server,
        "server": server,
        "support_end": end,
        "supported": None if end is None else date.fromisoformat(end) >= datetime.now(UTC).date(),
        "uptime_days": _days_since(boot),
    }


def _days_since(moment: str | None) -> float | None:
    if not moment:
        return None
    then = datetime.fromisoformat(re.sub(r"\.(\d{6})\d*", r".\1", moment).replace("Z", "+00:00"))
    return round((datetime.now(UTC) - then).total_seconds() / 86400, 2)


def _form(facts: dict[str, Any]) -> str:
    computer = facts.get("computer") or {}
    chassis = {entry for entry in computer.get("chassis") or [] if isinstance(entry, int)}
    if facts.get("battery") or chassis & LAPTOP_CHASSIS or computer.get("type") == 2:
        return "laptop"
    if chassis & DESKTOP_CHASSIS or computer.get("type") in (1, 3):
        return "desktop"
    return "unknown"


def _cpu(facts: dict[str, Any]) -> dict[str, Any] | None:
    chips = facts.get("cpu")
    if not chips:
        return None
    chip = chips[0]
    maker, name, about = str(chip.get("maker")), str(chip.get("name")), str(chip.get("about"))
    vendor = "amd" if "AMD" in maker else "intel" if "Intel" in maker else "arm" if "ARM" in about.upper() else "other"
    numbers = re.search(r"Family (\d+) Model (\d+)", about)
    classes = facts.get("core_classes") or []
    x3d = "X3D" in name.upper()
    return {
        **chip,
        "vendor": vendor,
        "family": int(numbers[1]) if numbers else None,
        "model": int(numbers[2]) if numbers else None,
        "hybrid": len(classes) > 1,
        "performance_cores": classes[-1]["cores"] if len(classes) > 1 else None,
        "efficiency_cores": sum(entry["cores"] for entry in classes[:-1]) if len(classes) > 1 else None,
        "x3d": x3d,
        "two_dies": x3d and chip.get("cores", 0) > 8,
        "microcode": facts.get("microcode"),
    }


def part_speed(part: str) -> int | None:
    """Rated speed in MT/s hidden in the part number of common brands."""
    for pattern, factor in PART_PATTERNS:
        found = pattern.search(part.upper())
        if found and 1600 <= int(found[1]) * factor <= 12000:
            return int(found[1]) * factor
    return None


def _ram(block: dict[str, Any] | None, computer: dict[str, Any] | None) -> dict[str, Any] | None:
    modules = (block or {}).get("modules") or []
    if not modules:
        total = (computer or {}).get("memory")
        return {"bytes": total, "modules": []} if total else None
    kind = modules[0].get("type")
    printed = [speed for speed in (part_speed(str(module.get("part"))) for module in modules) if speed]
    reported = [module["mts"] for module in modules if module.get("mts")]
    running = [module["running_mts"] for module in modules if module.get("running_mts")]
    rated = min(printed) if len(printed) == len(modules) else max(reported, default=None)
    channels = {letter for letter in map(_channel, modules) if letter}
    return {
        "bytes": sum(module.get("bytes") or 0 for module in modules),
        "modules": modules,
        "slots": block.get("slots"),
        "type": RAM_TYPES.get(kind),
        "soldered": kind in SOLDERED,
        "running": min(running, default=None),
        "rated": max(filter(None, (rated, max(reported, default=0))), default=None),
        "rated_source": "part" if len(printed) == len(modules) else "reported",
        "channels": len(channels) if channels else (1 if len(modules) == 1 and kind not in SOLDERED else None),
        "channels_source": "reported" if channels else "estimated",
    }


def _channel(module: dict[str, Any]) -> str | None:
    text = f"{module.get('bank')} {module.get('slot')}".upper()
    found = re.search(r"CHANNEL\s*-?_?([A-H])", text) or re.search(r"(?:^|[^A-Z])([A-D])_?\d", text)
    return found[1] if found else None


def nvidia_version(driver: str) -> str | None:
    """Windows writes 32.0.16.1714, NVIDIA calls the same driver 617.14."""
    digits = driver.replace(".", "")[-5:]
    return f"{digits[:3]}.{digits[3:]}" if len(digits) == 5 and digits.isdigit() else None


def _gpus(facts: dict[str, Any]) -> list[dict[str, Any]]:
    readings = {str(card.get("name")): card for card in facts.get("nvidia") or []}
    scheduling = {entry["name"]: entry for entry in facts.get("gpu_scheduling") or [] if entry["name"]}
    found = []
    for card in facts.get("gpus") or []:
        name = str(card.get("name"))
        code = re.search(r"VEN_([0-9A-F]{4})", str(card.get("pnp")).upper())
        vendor = GPU_VENDORS.get(code[1], "other") if code else "virtual"
        reading = readings.get(name, {})
        memory, window = reading.get("memory.total"), reading.get("bar1_mb")
        driver = str(card.get("driver") or "")
        found.append(
            {
                **card,
                "vendor": vendor,
                "kind": _gpu_kind(name, vendor),
                "series": _series(name, vendor),
                "driver_shown": (nvidia_version(driver) if vendor == "nvidia" else None) or driver,
                "scheduling": scheduling.get(name),
                "rebar": window >= memory * 0.9 if memory and window else None,
                "reading": reading or None,
            }
        )
    return sorted(found, key=lambda gpu: GPU_ORDER.get(gpu["kind"], 2))


def _gpu_kind(name: str, vendor: str) -> str:
    if vendor == "microsoft":
        return "basic"
    if vendor in ("virtual", "other"):
        return "virtual"
    if vendor == "intel":
        return "discrete" if re.search(r"Arc.*\b[AB]\d{3}", name) else "integrated"
    if vendor == "amd" and not re.search(r"\b(RX|Pro W|VII)\b", name):
        return "integrated"
    return "discrete"


def _series(name: str, vendor: str) -> int | None:
    """Generation as a number: RTX 4070 -> 40, RX 7800 -> 7000."""
    if vendor == "nvidia":
        found = re.search(r"\b(?:RTX|GTX|GT|MX)\s*(\d{3,4})", name)
        return int(found[1]) // 100 if found else None
    if vendor == "amd":
        found = re.search(r"\bRX\s*(\d{3,4})", name)
        return int(found[1]) // 1000 * 1000 or 500 if found else None
    return None


def _screens(facts: dict[str, Any]) -> list[dict[str, Any]]:
    names = {
        str(entry.get("instance")).split("\\")[1]: entry.get("name")
        for entry in facts.get("monitors") or []
        if "\\" in str(entry.get("instance"))
    }
    result = []
    for screen in facts.get("screens") or []:
        parts = screen["monitor_id"].split("#")
        code = parts[1] if len(parts) > 1 else ""
        result.append({**screen, "name": names.get(code) or screen["edid"].get("name") or code or screen["id"]})
    return result


def _adapters(cards: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if cards is None:
        return None
    found = []
    for card in cards:
        medium = card.get("medium")
        kind = "wifi" if medium in WIFI_MEDIA else "ethernet" if medium == ETHERNET_MEDIUM else "other"
        props = {prop["key"]: prop for prop in card.get("props") or []}
        found.append({**card, "kind": kind, "max_bps": _top_speed(card), "props": props})
    return sorted(found, key=lambda card: (not card.get("up"), {"ethernet": 0, "wifi": 1}.get(card["kind"], 2)))


def _top_speed(card: dict[str, Any]) -> int | None:
    """Fastest link the driver offers, read from the choices of the speed setting."""
    prop = next((prop for prop in card.get("props") or [] if prop["key"] == "*SpeedDuplex"), None)
    best = 0.0
    for text in (prop or {}).get("valid_shown") or []:
        found = re.search(r"([\d.,]+)\s*([GM])b", str(text), re.I)
        if found:
            best = max(best, float(found[1].replace(",", ".")) * (1e9 if found[2].upper() == "G" else 1e6))
    return int(best) or None
