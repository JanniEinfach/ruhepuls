"""The list of known things: what they are, what happens when they go, and the Steam games.

`known.json` ships with the program and fits every PC. The user's own additions live in
`storage/own.json` in the data folder and look exactly the same.
"""

from __future__ import annotations

import glob
import json
import os
import re
from pathlib import Path
from typing import Any

from ..core import registry, store
from ..core.paths import (
    FOLDERS,
    HOME,
    LOCAL,
    PROGRAM_DATA,
    PROGRAM_FILES,
    PROGRAM_FILES_X86,
    ROAMING,
    SYSTEM_DRIVE,
    WINDOWS,
)
from . import guard
from .scan import plain_path

KNOWN = Path(__file__).with_name("known.json")
OLLAMA = HOME + r"\.ollama\models"
STEAM_FIELD = re.compile(r'^\s*"(\w+)"\s+"([^"]*)"', re.MULTILINE)
STEAM_TOOLS = {"228980"}  # shared runtime files, not a game
PLACES = {
    "%SystemDrive%": SYSTEM_DRIVE.rstrip("\\"),
    "%SystemRoot%": WINDOWS,
    "%ProgramFiles(x86)%": PROGRAM_FILES_X86,
    "%ProgramFiles%": PROGRAM_FILES,
    "%ProgramData%": PROGRAM_DATA,
    "%USERPROFILE%": HOME,
    "%LOCALAPPDATA%": LOCAL,
    "%APPDATA%": ROAMING,
    "~": HOME,
}


def expand(path: str) -> str:
    """Replaces the placeholder at the start. `@videos` is the folder Windows knows as Videos."""
    if path.startswith("@"):
        name, _, rest = path[1:].partition("\\")
        base = FOLDERS.get(name) or f"{HOME}\\{name.capitalize()}"
        return f"{base}\\{rest}" if rest else base
    for mark, place in PLACES.items():
        if path.startswith(mark):
            return place + path[len(mark) :]
    return path


def own_file(data: Path) -> Path:
    return data / "storage" / "own.json"


def _lists(data: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    own = store.load(own_file(data), {})
    return json.loads(KNOWN.read_text(encoding="utf-8")), own if isinstance(own, dict) else {}


def load(data: Path) -> list[dict[str, Any]]:
    """Own entries replace built-in ones with the same id."""
    known, own = _lists(data)
    mine = [item for item in own.get("items", []) if isinstance(item, dict) and item.get("id")]
    taken = {item["id"] for item in mine}
    return [*(item for item in known["items"] if item["id"] not in taken), *mine]


def hints(data: Path) -> dict[str, dict[str, str]]:
    """Explanations for known folders, by comparable path."""
    known, own = _lists(data)
    both = {**known["folders"], **own.get("folders", {})}
    return {guard.fold(expand(path)): text for path, text in both.items()}


def own_places(data: Path) -> dict[str, list[str]]:
    """Folders the user has assigned to an area, for example {"ai": ["%APPDATA%\\MyModels"]}."""
    _, own = _lists(data)
    return {area: [expand(path) for path in paths] for area, paths in own.get("areas", {}).items()}


def find(item_id: str, data: Path) -> dict[str, Any] | None:
    return next((item for item in load(data) if item["id"] == item_id), None)


def shipped(item_id: str) -> dict[str, Any] | None:
    """An entry of the list that comes with the program. The helper trusts nothing else."""
    known = json.loads(KNOWN.read_text(encoding="utf-8"))
    return next((item for item in known["items"] if item["id"] == item_id), None)


def paths(item: dict[str, Any]) -> list[str]:
    """All paths of an entry that really exist."""
    found: list[str] = []
    for pattern in item.get("paths", []):
        full = expand(pattern)
        if "*" in full:
            found += sorted(glob.glob(full))
        elif os.path.lexists(full):
            found.append(full)
    if item.get("ollama"):
        found += ollama_files(item["ollama"])
    return found


def brooms(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {**broom, "folder": expand(broom["folder"]), "skip": tuple(broom.get("skip", ()))}
        for broom in item.get("brooms", [])
    ]


def ollama_files(model: str, root: str = OLLAMA) -> list[str]:
    """Files that belong to this Ollama model only, not to another one."""
    library = Path(root) / "manifests" / "registry.ollama.ai" / "library"
    wanted = library / model
    if not wanted.is_file():
        return []
    own, others = set(), set()
    for manifest in library.glob("*/*"):
        (own if manifest == wanted else others).update(_digests(manifest))
    blobs = [Path(root) / "blobs" / digest.replace(":", "-") for digest in sorted(own - others)]
    return [str(wanted), *(str(blob) for blob in blobs if blob.is_file())]


def _digests(manifest: Path) -> set[str]:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    layers = [*data.get("layers", []), data.get("config", {})]
    return {layer["digest"] for layer in layers if layer.get("digest")}


# ---------------------------------------------------------------------- Steam


def steam_libraries() -> list[str]:
    """All folders in which Steam keeps games, on every drive."""
    home = registry.value("HKCU", r"Software\Valve\Steam", "SteamPath")
    if not home:
        return []
    first = os.path.join(os.path.normpath(home), "steamapps")
    try:
        listing = Path(first, "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        listing = ""
    more = [
        os.path.join(value.replace("\\\\", "\\"), "steamapps")
        for key, value in STEAM_FIELD.findall(listing)
        if key == "path"
    ]
    unique = {guard.fold(folder): os.path.normpath(folder) for folder in [first, *more]}
    return [folder for folder in unique.values() if os.path.isdir(folder)]


def steam_games(libraries: list[str] | None = None) -> list[dict[str, Any]]:
    """Installed Steam games with the day they were last played."""
    games = []
    for root in steam_libraries() if libraries is None else libraries:
        for manifest in glob.glob(os.path.join(glob.escape(root), "appmanifest_*.acf")):
            game = _steam_game(root, manifest)
            if game:
                games.append(game)
    return games


def _steam_game(root: str, manifest: str) -> dict[str, Any] | None:
    try:
        text = Path(manifest).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fields: dict[str, str] = {}
    for key, value in STEAM_FIELD.findall(text):
        fields.setdefault(key.lower(), value)
    app = fields.get("appid", "")
    if not app.isdigit() or app in STEAM_TOOLS:
        return None
    folders = [
        os.path.join(root, "common", fields.get("installdir", "")),
        os.path.join(root, "downloading", app),
        os.path.join(root, "workshop", "content", app),
    ]
    return {
        "id": f"steam-{app}",
        "name": fields.get("name", "?"),
        "played": int(fields.get("lastplayed", "0") or 0),
        "paths": [plain_path(folder) for folder in folders if os.path.isdir(folder)],
    }
