"""Graphics drivers: what is installed, what the maker offers for exactly this card.

Only official addresses are used. The check runs when the user asks for it; nothing is downloaded
or installed. For NVIDIA the maker's own driver search answers, which also knows the last version
for older cards. AMD and Intel have no such search, so the program opens their support page.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any
from xml.etree import ElementTree

PRODUCTS = "https://www.nvidia.com/Download/API/lookupValueSearch.aspx?TypeID=3"
SEARCH = "https://gfwsl.geforce.com/services_toolkit/services/com/nvidia/services/AjaxDriverService.php"
NVIDIA_FILES = ("https://us.download.nvidia.com/", "https://international.download.nvidia.com/")
WIN10_64, WIN11 = "57", "135"
PAGES = {
    "nvidia": "https://www.nvidia.com/en-us/drivers/",
    "amd": "https://www.amd.com/en/support/download/drivers.html",
    "intel": "https://www.intel.com/content/www/us/en/support/detect.html",
}
TOOLS = {
    "nvcleanstall": "https://www.techpowerup.com/download/techpowerup-nvcleanstall/",
    "ddu": "https://www.wagnardsoft.com/display-driver-uninstaller-DDU-",
}


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return answer.read(5_000_000)


def product(name: str, laptop: bool, listing: bytes) -> tuple[str, str] | None:
    """Finds (series, product) numbers for a card name in NVIDIA's product list."""
    wanted = _plain(name)
    choices = {}
    # The list comes from NVIDIA over https, and Python's parser loads no external entities
    for entry in ElementTree.fromstring(listing).iter("LookupValue"):  # noqa: S314
        series, text, number = entry.get("ParentID"), entry.findtext("Name"), entry.findtext("Value")
        if series and text and number:
            choices.setdefault(_plain(text), (series, number))
    if laptop and f"{wanted} laptop gpu" in choices:
        return choices[f"{wanted} laptop gpu"]
    return choices.get(wanted)


def _plain(name: str) -> str:
    return re.sub(r"\s+", " ", name.lower().replace("nvidia", "").replace("(tm)", "").replace("(r)", "")).strip()


def _latest(series: str, number: str, win11: bool, studio: bool) -> dict[str, Any] | None:
    query = {
        "func": "DriverManualLookup",
        "psfid": series,
        "pfid": number,
        "osID": WIN11 if win11 else WIN10_64,
        "languageCode": "1033",
        "beta": "0",
        "isWHQL": "0" if studio else "1",
        "dltype": "-1",
        "dch": "1",
        "upCRD": "1" if studio else "0",
        "qnf": "0",
        "sort1": "0",
        "numberOfResults": "1",
    }
    answer = json.loads(_get(f"{SEARCH}?{urllib.parse.urlencode(query)}"))
    info = ((answer.get("IDS") or [{}])[0]).get("downloadInfo") or {}
    if not info.get("Version"):
        return None
    page, file = str(info.get("DetailsURL") or ""), str(info.get("DownloadURL") or "")
    return {
        "version": info["Version"],
        "date": _day(info.get("ReleaseDateTime")),
        "size": info.get("DownloadURLFileSize"),
        "page": page if page.startswith("https://www.nvidia.com/") else PAGES["nvidia"],
        "file": file if file.startswith(NVIDIA_FILES) else None,
    }


def _day(text: str | None) -> str | None:
    for pattern in ("%a %b %d, %Y", "%A %B %d, %Y"):
        try:
            return time.strftime("%Y-%m-%d", time.strptime(text or "", pattern))
        except ValueError:
            continue
    return None


def check(gpu: dict[str, Any], win11: bool, laptop: bool) -> dict[str, Any]:
    """Asks the maker. `state`: current, newer, unknown or manual (no search available)."""
    vendor = gpu["vendor"]
    base = {"vendor": vendor, "installed": gpu["driver_shown"], "page": PAGES.get(vendor), "at": time.time()}
    if vendor != "nvidia":
        return {**base, "state": "manual"}
    try:
        found = product(gpu["name"], laptop, _get(PRODUCTS))
        if not found:
            return {**base, "state": "unknown"}
        game = _latest(*found, win11, studio=False)
        studio = _latest(*found, win11, studio=True)
    except (OSError, ValueError, ElementTree.ParseError) as error:
        return {**base, "state": "unknown", "error": type(error).__name__}
    if not game:
        return {**base, "state": "unknown"}
    newer = _order(game["version"]) > _order(gpu["driver_shown"])
    return {**base, "state": "newer" if newer else "current", "game": game, "studio": studio}


def _order(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def frame_cap(hz: int) -> int:
    """Highest frame rate that stays inside the range of a variable refresh rate screen.

    NVIDIA's low-latency mode uses the same rule: refresh rate minus refresh rate squared / 3600.
    """
    return int(hz - hz * hz / 3600)
