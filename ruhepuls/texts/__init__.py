"""The text catalogue for Python. The window has the same formatter in web/texts.js.

A text may contain {name} or {name:kind}. The kinds turn raw numbers into the notation of the
language: size, gb, number, count, micro, bits and day. If `count` is 1 and the catalogue has the
same key with `_one` at the end, that text is used.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent
PLACE = re.compile(r"\{(\w+)(?::(\w+))?\}")
GB, MB = 2**30, 2**20


@cache
def catalogue(language: str) -> dict[str, Any]:
    name = language if (FOLDER / f"{language}.json").is_file() else "en"
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def find(language: str, key: str) -> Any:
    """Looks up a key such as 'health.space-low.title'."""
    node: Any = catalogue(language)
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def say(language: str, key: str, facts: dict[str, Any] | None = None) -> str:
    """The finished sentence. An unknown key comes back as it is, so that gaps are visible."""
    values = facts or {}
    text = find(language, f"{key}_one") if values.get("count") == 1 else None
    text = text or find(language, key)
    if not isinstance(text, str):
        return key

    def fill(found: re.Match[str]) -> str:
        value = values.get(found[1])
        if value is None:
            return find(language, "ui.unknown")
        return FORMATS[found[2]](value, language) if found[2] else str(value)

    return PLACE.sub(fill, text)


def number(value: float, language: str, places: int = 0) -> str:
    text = f"{value:,.{places}f}"
    return text.translate(str.maketrans(",.", ".,")) if language == "de" else text


def _size(value: float, language: str) -> str:
    if value >= 1000 * GB:
        return f"{number(value / GB, language)} GB"
    if value >= GB:
        return f"{number(value / GB, language, 1)} GB"
    return f"{number(value / MB, language)} MB"


def _free(value: float, language: str) -> str:
    """As many digits as make sense: 102, 4.3, 0.05."""
    places = 0 if abs(value) >= 100 or value == int(value) else 1 if abs(value) >= 1 else 2
    return number(value, language, places)


def _micro(value: float, language: str) -> str:
    return f"{_free(value / 1000, language)} ms" if value >= 1000 else f"{_free(value, language)} µs"


def _bits(value: float, language: str) -> str:
    return f"{_free(value / 1e9, language)} Gbit/s" if value >= 1e9 else f"{_free(value / 1e6, language)} Mbit/s"


def _day(value: Any, language: str) -> str:
    """Accepts seconds since 1970 or an ISO date."""
    if isinstance(value, int | float):
        moment = datetime.fromtimestamp(value)
    else:
        moment = datetime.fromisoformat(str(value)[:10])
    return moment.strftime("%d.%m.%Y" if language == "de" else "%Y-%m-%d")


FORMATS: dict[str, Callable[[Any, str], str]] = {
    "size": _size,
    "gb": lambda value, language: number(value / GB, language),
    "number": _free,
    "count": number,
    "micro": _micro,
    "bits": _bits,
    "day": _day,
}
