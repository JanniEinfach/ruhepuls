"""Decides what may be deleted. When in doubt: no.

Every path goes through `check`, no matter whether it comes from the window, from the list of
known things or from the elevated helper. Reasons are keys of the text catalogue (`guard.*`).
"""

from __future__ import annotations

import ctypes
import ntpath
import os
import re
import string
import time
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path

from ..core import registry, store
from ..core.paths import (
    FOLDERS,
    HOME,
    LOCAL,
    PROGRAM_DATA,
    PROGRAM_FILES,
    PROGRAM_FILES_X86,
    ROAMING,
    ROOT,
    SYSTEM_DRIVE,
    WINDOWS,
    data_dir,
)

FIXED_DRIVE = 3
RULES_SECONDS = 5


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""


OK = Verdict(True)
CAREFUL = Verdict(True, "careful")

# These folders stay, with everything inside.
SYSTEM_TREES = (
    WINDOWS,
    SYSTEM_DRIVE + "$Recycle.Bin",
    SYSTEM_DRIVE + "System Volume Information",
    SYSTEM_DRIVE + "Recovery",
    SYSTEM_DRIVE + "Boot",
    SYSTEM_DRIVE + "EFI",
    SYSTEM_DRIVE + "Config.Msi",
    SYSTEM_DRIVE + "Documents and Settings",
    PROGRAM_DATA + r"\Microsoft",
    PROGRAM_DATA + r"\Package Cache",
    PROGRAM_DATA + r"\Packages",
    SYSTEM_DRIVE + r"Users\Default",
    SYSTEM_DRIVE + r"Users\All Users",
    LOCAL + r"\Packages",
    LOCAL + r"\Microsoft\Windows",
    LOCAL + r"\Microsoft\WindowsApps",
    ROAMING + r"\Microsoft",
)
PERSONAL_TREES = (HOME + r"\.ssh", HOME + r"\.gnupg")
# Programs are uninstalled, not deleted. Only the list of known things may reach in here.
PROGRAM_HOMES = (PROGRAM_FILES, PROGRAM_FILES_X86, SYSTEM_DRIVE + "Riot Games", PROGRAM_DATA, LOCAL + r"\Programs")
PROGRAMS = (
    *(LOCAL + "\\" + name for name in ("Discord", "FiveM", "GitHubDesktop", "Python", "Roblox", "wsl")),
    ROAMING + r"\npm",
    ROAMING + r"\Spotify",
)
UNINSTALL = (
    ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKCU", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
)
# The folders themselves stay, their content may go.
FIXED_DIRS = (
    SYSTEM_DRIVE,
    SYSTEM_DRIVE + "Users",
    SYSTEM_DRIVE + r"Users\Public",
    HOME,
    HOME + r"\AppData",
    LOCAL,
    LOCAL + r"\Temp",
    HOME + r"\AppData\LocalLow",
    ROAMING,
    HOME + r"\OneDrive",
    HOME + r"\Contacts",
    HOME + r"\Favorites",
    HOME + r"\Links",
    HOME + r"\Searches",
    *(HOME + "\\" + name for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")),
    *(path for path in FOLDERS.values() if path),
)
SYSTEM_FILES = re.compile(
    r"^(pagefile\.sys|hiberfil\.sys|swapfile\.sys|bootmgr|bootnxt|dumpstack\.log(\.tmp)?"
    r"|ntuser\..*|usrclass\.dat.*|desktop\.ini)$",
    re.IGNORECASE,
)


def fold(path: str) -> str:
    """Form for comparing: lower case, without a backslash at the end."""
    return ntpath.normpath(path).rstrip("\\").lower()


def inside(path: str, tree: str) -> bool:
    """True if `path` is the folder `tree` or lies in it."""
    return _within(fold(path), fold(tree))


def _within(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + "\\")


@cache
def drives() -> tuple[str, ...]:
    """Built-in drives, the system drive first. USB sticks and network drives are left alone."""
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    letters = [letter for index, letter in enumerate(string.ascii_uppercase) if mask >> index & 1]
    roots = [f"{letter}:\\" for letter in letters]
    fixed = [root for root in roots if ctypes.windll.kernel32.GetDriveTypeW(root) == FIXED_DRIVE]
    return tuple(sorted(fixed, key=lambda root: (root.upper() != SYSTEM_DRIVE.upper(), root)))


def excluded(data: Path | None = None) -> list[str]:
    """Folders the user wants this program to leave alone."""
    config = store.load((data or data_dir()) / "config.json", {})
    return [path for path in config.get("excluded", []) if isinstance(path, str)]


def stash_dir(path: str = SYSTEM_DRIVE, data: Path | None = None) -> Path:
    """Waiting room for deleted things. It must be on the same drive, so that moving is instant."""
    home = data or data_dir()
    drive = ntpath.splitdrive(path)[0].upper()
    if drive == ntpath.splitdrive(str(home))[0].upper():
        return home / "stash"
    return Path(f"{drive}\\Ruhepuls-Stash")


def shape(path: str) -> Verdict:
    """Checks the spelling: only clean, complete paths on built-in drives."""
    if not isinstance(path, str) or not path or len(path) > 2000:
        return Verdict(False, "invalid")
    if any(ord(char) < 32 for char in path) or any(char in path for char in '/*?"<>|'):
        return Verdict(False, "invalid")
    if not re.match(r"^[A-Za-z]:\\", path) or ":" in path[2:] or path[:3].upper() not in drives():
        return Verdict(False, "other-drive")
    parts = path[3:].split("\\")
    if any(part in (".", "..") for part in parts) or "" in parts[:-1]:
        return Verdict(False, "invalid")
    if any(part != part.rstrip(" .") for part in parts):
        return Verdict(False, "invalid")
    return OK


def _elsewhere(parent: str) -> bool:
    real = os.path.realpath(parent)
    return fold(real.removeprefix("\\\\?\\")) != fold(parent)


_elsewhere_cached = lru_cache(maxsize=4096)(_elsewhere)


def _leads_elsewhere(path: str, fresh: bool = True) -> bool:
    """True if a folder above is a link to another place."""
    return (_elsewhere if fresh else _elsewhere_cached)(ntpath.dirname(ntpath.normpath(path)))


def is_program_data(path: str) -> bool:
    """Data a program has created: AppData and the dot folders of the user."""
    if inside(path, HOME + r"\AppData"):
        return not inside(path, LOCAL + r"\Temp")
    return fold(path).startswith(fold(HOME) + "\\.")


def installed() -> list[str]:
    """Folders of installed programs on every drive, as their uninstall entries name them."""
    found = set()
    for root, path in UNINSTALL:
        for name in registry.subkeys(root, path):
            place = str(registry.value(root, rf"{path}\{name}", "InstallLocation") or "").strip('" ')
            if len(place) > 4 and shape(place.rstrip("\\")).allowed:
                found.add(place)
    return sorted(found)


@dataclass(frozen=True)
class _Rules:
    """All lists in comparable form, so that thousands of files can be judged quickly."""

    fixed: tuple[str, ...]
    system: tuple[str, ...]
    own: tuple[str, ...]
    personal: tuple[str, ...]
    excluded: tuple[str, ...]
    homes: tuple[str, ...]
    programs: tuple[str, ...]


def _folded(*paths: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(fold(path) for path in paths))


def _build_rules() -> _Rules:
    fixed = _folded(*FIXED_DIRS, *drives())
    bins = (root + name for root in drives() for name in ("$Recycle.Bin", "System Volume Information"))
    programs = [place for place in installed() if not any(_within(folder, fold(place)) for folder in fixed)]
    return _Rules(
        fixed=fixed,
        system=_folded(*SYSTEM_TREES, *bins),
        own=_folded(str(ROOT), str(data_dir()), *(str(stash_dir(root)) for root in drives())),
        personal=_folded(*PERSONAL_TREES),
        excluded=_folded(*excluded()),
        homes=_folded(*PROGRAM_HOMES),
        programs=_folded(*PROGRAM_HOMES, *PROGRAMS, *programs),
    )


_rules_cache: dict[str, tuple[float, _Rules]] = {}


def _rules(fresh: bool) -> _Rules:
    """Freshly built before every deletion, a few seconds old at most for mere display."""
    key = str(data_dir())
    made, rules = _rules_cache.get(key, (0.0, None))
    if rules is None or fresh or time.monotonic() - made > RULES_SECONDS:
        rules = _build_rules()
        _rules_cache[key] = (time.monotonic(), rules)
    return rules


def _blocked(path: str, curated: bool, rules: _Rules) -> str:
    """Reason why a well-formed path must stay, or an empty text."""
    place = fold(path)

    def touches(trees: tuple[str, ...]) -> bool:
        return any(_within(place, tree) or _within(tree, place) for tree in trees)

    if SYSTEM_FILES.match(ntpath.basename(ntpath.normpath(path))):
        return "system-file"
    if place in rules.fixed:
        return "fixed"
    for reason in ("system", "own", "personal", "excluded"):
        if touches(getattr(rules, reason)):
            return reason
    if any(_within(folder, place) for folder in rules.fixed + rules.homes):
        return "fixed"
    if not curated and any(_within(place, tree) for tree in rules.programs):
        return "program"
    return ""


def check(path: str, curated: bool = False, fresh: bool = True) -> Verdict:
    """May this path be deleted? `curated` only for entries of the list of known things.

    `fresh=False` is for lists on the screen: links and rules may then be a few seconds old. Right
    before a deletion everything is looked up again.
    """
    form = shape(path)
    if not form.allowed:
        return form
    reason = _blocked(path, curated, _rules(fresh))
    if reason:
        return Verdict(False, reason)
    if _leads_elsewhere(path, fresh):
        return Verdict(False, "link")
    return CAREFUL if not curated and is_program_data(path) else OK


def allowed_at_a_glance(path: str) -> bool:
    """Only the rules, without a look at the drive. For counting long lists."""
    return shape(path).allowed and not _blocked(path, False, _rules(False))


# ------------------------------------------------------------------ caches
# Only these folders may be swept out. They hold nothing of the user's own: programs create their
# content again by themselves.
CACHE_DIRS = (
    LOCAL + r"\Temp",
    LOCAL + r"\CrashDumps",
    LOCAL + r"\D3DSCache",
    LOCAL + r"\NVIDIA\DXCache",
    LOCAL + r"\NVIDIA\GLCache",
    LOCAL + r"\AMD\DxCache",
    LOCAL + r"\AMD\DxcCache",
    LOCAL + r"\Intel\ShaderCache",
    LOCAL + r"\Spotify\Data",
    LOCAL + r"\FiveM\FiveM.app\data\server-cache-priv",
    LOCAL + r"\FiveM\FiveM.app\data\server-cache-priv-cl2",
    LOCAL + r"\pip\cache",
    LOCAL + r"\npm-cache\_cacache",
    LOCAL + r"\Raspberry Pi\Raspberry Pi Imager\cache",
    LOCAL + r"\Ollama\updates_v2",
    WINDOWS + r"\Temp",
    WINDOWS + r"\LiveKernelReports",
    PROGRAM_DATA + r"\NVIDIA Corporation\NVIDIA App\UpdateFramework\ota-artifacts",
)


def check_cache(folder: str) -> Verdict:
    """May this cache be swept out? Only folders from the fixed list."""
    form = shape(folder)
    if not form.allowed:
        return form
    if fold(folder) not in {fold(known) for known in CACHE_DIRS}:
        return Verdict(False, "invalid")
    if _leads_elsewhere(folder) or os.path.islink(folder) or os.path.isjunction(folder):
        return Verdict(False, "link")
    return OK
