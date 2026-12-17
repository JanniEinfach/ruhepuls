"""Is something running from inside a folder? What runs is never touched."""

from __future__ import annotations

from ..core import programs
from . import guard


def program_paths() -> list[str]:
    return programs.running()


def running_inside(path: str) -> list[str]:
    """Names of the programs that run from inside this folder."""
    return sorted({program.rsplit("\\", 1)[-1] for program in program_paths() if guard.inside(program, path)})
