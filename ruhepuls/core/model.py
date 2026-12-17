"""The vocabulary every other part shares: risks, steps, settings and advice."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Risk(StrEnum):
    SAFE = "safe"
    ADVANCED = "advanced"
    EXPERIMENTAL = "experimental"


class Restart(StrEnum):
    NONE = "none"
    SIGN_OUT = "signout"
    ADAPTER = "adapter"  # the network connection drops for a few seconds
    REBOOT = "reboot"


class Level(StrEnum):
    """How strongly we suggest a setting on this particular PC."""

    RECOMMENDED = "recommended"
    OPTIONAL = "optional"
    OK = "ok"  # already as we would set it
    UNSUPPORTED = "unsupported"


class Goal(StrEnum):
    COMPETITIVE = "competitive"
    VISUALS = "visuals"
    EVERYDAY = "everyday"
    QUIET = "quiet"


@dataclass(frozen=True)
class Step:
    """One concrete change: which thing, and the state it should have afterwards."""

    kind: str
    target: dict[str, Any]
    after: Any

    def key(self) -> str:
        return f"{self.kind}:" + "|".join(f"{name}={self.target[name]}" for name in sorted(self.target))


@dataclass(frozen=True)
class Advice:
    level: Level
    reason: str = ""  # key in the text catalogue
    facts: dict[str, Any] = field(default_factory=dict)  # values for that text


@dataclass(frozen=True)
class Setting:
    """One entry of the catalogue, already fitted to the hardware of this PC."""

    id: str
    text: str  # key of title, explanation, trade-offs in the text catalogue
    module: str
    risk: Risk
    steps: tuple[Step, ...]
    advice: Advice
    restart: Restart = Restart.NONE
    facts: dict[str, Any] = field(default_factory=dict)  # values for the texts, e.g. adapter name
    sources: tuple[str, ...] = ()
    security: bool = False  # touches a protection; only ever offered to switch protection back on


Catalogue = Callable[[Any, Goal], list[Setting]]
