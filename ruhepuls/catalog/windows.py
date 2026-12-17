"""Gaming, display, power, graphics and Windows settings, judged for the hardware at hand."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ..core import power, registry
from ..core.display import read_mouse
from ..core.model import Advice, Goal, Level, Restart, Risk, Setting, Step

GAMING = (Goal.COMPETITIVE, Goal.VISUALS)
GAMEBAR = r"Software\Microsoft\GameBar"
CAPTURE = r"Software\Microsoft\Windows\CurrentVersion\GameDVR"
GPU_PREFERENCES = r"Software\Microsoft\DirectX\UserGpuPreferences"
GRAPHICS = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
SESSION_POWER = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
DELIVERY = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"
PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
GOOD = Advice(Level.OK, "already")
LONG_UPTIME_DAYS = 14


def place(root: str, path: str, name: str) -> dict[str, str]:
    return {"root": root, "path": path, "name": name}


def settings(profile: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    yield _game_mode(profile)
    yield _background_recording()
    if (profile["os"] or {}).get("win11"):
        yield _windowed_games(goal)
    yield _pointer(goal)
    yield from _refresh_rates(profile, goal)
    yield from _gpu_scheduling(profile, goal)
    if not profile["virtual"]:  # the host decides about power
        yield from _power(profile, goal)
        yield _fast_startup(profile)
    yield from _delivery(profile)
    yield from _transparency(profile)


# ---------------------------------------------------------------------- games


def _game_mode(profile: dict[str, Any]) -> Setting:
    two_dies = (profile["cpu"] or {}).get("two_dies")
    advice = GOOD
    if registry.value("HKCU", GAMEBAR, "AutoGameModeEnabled", 1) == 0:
        advice = Advice(Level.RECOMMENDED, "game-mode-two-dies" if two_dies else "game-mode-off")
    return Setting(
        "game-mode",
        "game-mode",
        "gaming",
        Risk.SAFE,
        (Step("registry", place("HKCU", GAMEBAR, "AutoGameModeEnabled"), registry.dword(1)),),
        advice,
        sources=("https://support.xbox.com/help/games-apps/game-setup-and-play/use-game-mode-gaming-on-pc",),
    )


def _background_recording() -> Setting:
    on = registry.value("HKCU", CAPTURE, "HistoricalCaptureEnabled", 0) == 1
    return Setting(
        "background-recording",
        "background-recording",
        "gaming",
        Risk.SAFE,
        (Step("registry", place("HKCU", CAPTURE, "HistoricalCaptureEnabled"), registry.dword(0)),),
        Advice(Level.RECOMMENDED, "recording-on") if on else GOOD,
    )


def preference_text(text: str, name: str, value: int) -> str:
    """Sets one entry in a list like 'A=1;B=0;' and leaves the others alone."""
    parts = [part for part in text.split(";") if part and not part.startswith(f"{name}=")]
    return ";".join([*parts, f"{name}={value}"]) + ";"


def _windowed_games(goal: Goal) -> Setting:
    name = "DirectXUserGlobalSettings"
    text = registry.value("HKCU", GPU_PREFERENCES, name, "") or ""
    advice = GOOD
    if "SwapEffectUpgradeEnable=0" in text:
        advice = Advice(Level.RECOMMENDED if goal in GAMING else Level.OPTIONAL, "windowed-off")
    elif "SwapEffectUpgradeEnable=1" not in text:
        advice = Advice(Level.OPTIONAL, "windowed-unset")
    wanted = preference_text(text, "SwapEffectUpgradeEnable", 1)
    return Setting(
        "windowed-games",
        "windowed-games",
        "gaming",
        Risk.SAFE,
        (Step("registry", place("HKCU", GPU_PREFERENCES, name), registry.string(wanted)),),
        advice,
        sources=("https://support.microsoft.com/windows/3f006843-2c7e-4ed0-9a5e-f9389e535952",),
    )


def _pointer(goal: Goal) -> Setting:
    plain = read_mouse({}) == [0, 0, 0]
    reason = "pointer-competitive" if goal == Goal.COMPETITIVE else "pointer-taste"
    return Setting(
        "pointer-precision",
        "pointer-precision",
        "gaming",
        Risk.SAFE,
        (Step("mouse", {}, [0, 0, 0]),),
        GOOD if plain else Advice(Level.OPTIONAL, reason),
    )


# ---------------------------------------------------------------------- screens and graphics


def _refresh_rates(profile: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    saving = goal == Goal.QUIET and profile["form"] == "laptop"
    for screen in profile["screens"]:
        facts = {"name": screen["name"], "hz": screen["hz"], "max": screen["max_hz"]}
        slow = screen["max_hz"] - screen["hz"] > 1
        level = Level.OPTIONAL if saving else Level.RECOMMENDED
        yield Setting(
            f"refresh-rate@{screen['id']}",
            "refresh-rate",
            "display",
            Risk.SAFE,
            (Step("refresh-rate", {"display": screen["id"]}, screen["max_hz"]),),
            Advice(level, "refresh-slow", facts) if slow else GOOD,
            facts=facts,
        )


def _gpu_scheduling(profile: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    gpu = profile["gpu"]
    if not gpu or not gpu.get("scheduling"):
        return
    state = gpu["scheduling"]
    wanted = registry.value("HKLM", GRAPHICS, "HwSchMode")
    facts = {"gpu": gpu["name"]}
    if not state["supported"]:
        advice = Advice(Level.UNSUPPORTED, "scheduling-unsupported", facts)
    elif state["enabled"]:
        advice = GOOD
    elif wanted == 2:
        advice = Advice(Level.OK, "scheduling-waiting", facts)
    elif gpu["vendor"] == "nvidia" and (gpu["series"] or 0) >= 40 and goal in GAMING:
        advice = Advice(Level.RECOMMENDED, "scheduling-frame-generation", facts)
    else:
        advice = Advice(Level.OPTIONAL, "scheduling-measure", facts)
    yield Setting(
        "gpu-scheduling",
        "gpu-scheduling",
        "gpu",
        Risk.ADVANCED,
        (Step("registry", place("HKLM", GRAPHICS, "HwSchMode"), registry.dword(2)),),
        advice,
        Restart.REBOOT,
        facts,
        ("https://devblogs.microsoft.com/directx/hardware-accelerated-gpu-scheduling/",),
    )


# ---------------------------------------------------------------------- power


def _plan_advice(profile: dict[str, Any], goal: Goal, facts: dict[str, Any]) -> Advice:
    plan = profile["power"]["plan"]
    if plan == power.BALANCED:
        return GOOD
    if (profile["cpu"] or {}).get("two_dies"):
        return Advice(Level.RECOMMENDED, "plan-two-dies", facts)
    if plan == power.SAVER and profile["form"] == "desktop":
        return Advice(Level.RECOMMENDED, "plan-saver", facts)
    if goal == Goal.QUIET:
        return Advice(Level.RECOMMENDED, "plan-quiet", facts)
    return Advice(Level.OPTIONAL, "plan-compare", facts)


def _power(profile: dict[str, Any], goal: Goal) -> Iterator[Setting]:
    state = profile["power"]
    if not state:
        return
    facts = {"plan": state["plan_name"]}
    desktop = profile["form"] == "desktop"
    if power.BALANCED in state["plans"]:
        yield Setting(
            "plan-balanced",
            "plan-balanced",
            "power",
            Risk.SAFE,
            (Step("power-scheme", {}, power.BALANCED),),
            _plan_advice(profile, goal, facts),
            facts=facts,
        )
    high_fits = desktop and goal in GAMING and not (profile["cpu"] or {}).get("two_dies")
    if high_fits and power.HIGH in state["plans"] and state["plan"] in (power.BALANCED, power.SAVER):
        yield Setting(
            "plan-high",
            "plan-high",
            "power",
            Risk.ADVANCED,
            (Step("power-scheme", {}, power.HIGH),),
            Advice(Level.OPTIONAL, "plan-high-measure", facts),
            facts=facts,
        )
    if desktop:
        yield from _plan_values(state, facts)


def _plan_values(state: dict[str, Any], facts: dict[str, Any]) -> Iterator[Setting]:
    rows = (
        (
            "link-power",
            power.ASPM,
            state["aspm"],
            "https://learn.microsoft.com/windows-hardware/customize/power-settings/"
            "pci-express-settings-link-state-power-management",
        ),
        (
            "usb-suspend",
            power.USB_SUSPEND,
            state["usb_suspend"],
            "https://learn.microsoft.com/windows-hardware/drivers/usbcon/usb-selective-suspend",
        ),
    )
    for name, (group, setting), now, source in rows:
        if now is None:
            continue
        target = {"scheme": state["plan"], "group": group, "setting": setting}
        yield Setting(
            name,
            name,
            "power",
            Risk.ADVANCED,
            (Step("power-value", target, 0),),
            GOOD if now == 0 else Advice(Level.OPTIONAL, f"{name}-on", facts),
            facts=facts,
            sources=(source,),
        )


def _fast_startup(profile: dict[str, Any]) -> Setting:
    on = registry.value("HKLM", SESSION_POWER, "HiberbootEnabled", 0) == 1
    days = round((profile["os"] or {}).get("uptime_days") or 0)
    advice = GOOD
    if on:
        reason = "startup-uptime" if days > LONG_UPTIME_DAYS else "startup-on"
        advice = Advice(Level.OPTIONAL, reason, {"days": days})
    return Setting(
        "fast-startup",
        "fast-startup",
        "power",
        Risk.SAFE,
        (Step("registry", place("HKLM", SESSION_POWER, "HiberbootEnabled"), registry.dword(0)),),
        advice,
    )


# ---------------------------------------------------------------------- Windows


def _delivery(profile: dict[str, Any]) -> Iterator[Setting]:
    mode = (profile["delivery"] or {}).get("mode")
    if not mode:
        return
    yield Setting(
        "delivery",
        "delivery",
        "windows",
        Risk.SAFE,
        (Step("registry", place("HKLM", DELIVERY, "DODownloadMode"), registry.dword(1)),),
        Advice(Level.RECOMMENDED, "delivery-internet") if "Internet" in mode else GOOD,
        sources=("https://learn.microsoft.com/windows/deployment/do/waas-delivery-optimization-reference",),
    )


def _transparency(profile: dict[str, Any]) -> Iterator[Setting]:
    """Only worth mentioning on weak PCs: little memory and no graphics card of its own."""
    memory = (profile["ram"] or {}).get("bytes") or 0
    if memory > 9 * 2**30 or any(gpu["kind"] == "discrete" for gpu in profile["gpus"]):
        return
    on = registry.value("HKCU", PERSONALIZE, "EnableTransparency", 1) == 1
    yield Setting(
        "transparency",
        "transparency",
        "windows",
        Risk.SAFE,
        (Step("registry", place("HKCU", PERSONALIZE, "EnableTransparency"), registry.dword(0)),),
        Advice(Level.OPTIONAL, "transparency-weak") if on else GOOD,
    )
