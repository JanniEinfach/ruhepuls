"""Windows' own repair tools, DISM and SFC, with an honest reading of their answers.

Both report success as soon as they have finished, even if they have found damage. That is why the
text decides, not the exit code. SFC answers in the language of Windows; if its sentence is not
known here, the result is called unclear and the output is shown.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Iterator
from typing import Any, BinaryIO

from .core import powershell
from .core.powershell import NO_WINDOW

ACTIONS = ("check", "repair", "cleanup")
PHASES = {"check": 2, "repair": 2, "cleanup": 1}
CLEAN, DAMAGED, REPAIRED, UNCLEAR = "clean", "damaged", "repaired", "unclear"
PROGRESS = re.compile(r"(\d{1,3})(?:[.,]\d+)?\s?%")
NOISE = re.compile(r"^(RESULT |Deployment Image|Version:|Image Version:|\[=)|windir\\|CBS\.log", re.IGNORECASE)
SHOWN_LINES = 14

# DISM always answers in English (/English). SFC does not.
DISM = (
    (re.compile(r"no component store corruption detected", re.I), CLEAN),
    (re.compile(r"component store (is repairable|cannot be repaired)", re.I), DAMAGED),
    (re.compile(r"restore operation completed successfully", re.I), CLEAN),
    (re.compile(r"error: ", re.I), DAMAGED),
)
SFC = (
    (re.compile(r"did not find any integrity violations|keine Integritätsverletzungen", re.I), CLEAN),
    (re.compile(r"successfully repaired|erfolgreich repariert", re.I), REPAIRED),
    (re.compile(r"found integrity violations|found corrupt files", re.I), DAMAGED),
    (re.compile(r"Integritätsverletzungen gefunden|beschädigte Dateien gefunden", re.I), DAMAGED),
    (re.compile(r"could not perform|konnte den angeforderten Vorgang nicht", re.I), UNCLEAR),
)
WORST_FIRST = (DAMAGED, UNCLEAR, REPAIRED, CLEAN)


def _read(text: str, sentences: tuple[tuple[re.Pattern[str], str], ...]) -> str:
    return next((meaning for pattern, meaning in sentences if pattern.search(text)), UNCLEAR)


def verdict(what: str, lines: list[str], codes: list[str]) -> str:
    """What the tools really said: clean, repaired, damaged or unclear."""
    text = " ".join(lines)
    if what == "cleanup":
        return CLEAN if codes[:1] == ["0"] else DAMAGED
    answers = {_read(text, DISM), _read(text, SFC)}
    return next(meaning for meaning in WORST_FIRST if meaning in answers)


def pieces(stream: BinaryIO) -> Iterator[str]:
    """Lines of the output. Progress is written over itself with a carriage return."""
    rest = b""
    while chunk := stream.read1(4096):  # type: ignore[attr-defined]
        *whole, rest = re.split(rb"[\r\n]+", rest + chunk)
        yield from filter(None, map(_text, whole))
    if last := _text(rest):
        yield last


def _text(raw: bytes) -> str:
    """SFC writes UTF-16, DISM the code page of the console. Zero bytes tell them apart."""
    raw = raw.removeprefix(b"\0")  # second half of the line break before
    if b"\0" in raw:
        return raw.replace(b"\0", b"").decode("latin-1").strip()
    try:
        return raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return raw.decode("oem", "replace").strip()


def run(what: str, report: Callable[[float | None, str], None], stopped: Callable[[], bool]) -> dict[str, Any]:
    """Runs one of the tools. Takes minutes and needs administrator rights."""
    if what not in ACTIONS:
        return {"error": "unknown-action"}
    lines: list[str] = []
    phase, last = 0, 0.0
    with subprocess.Popen(
        powershell.command("maintain.ps1", {"Action": what}),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    ) as process:
        assert process.stdout is not None
        for line in pieces(process.stdout):  # type: ignore[arg-type]
            if stopped():
                process.terminate()
                return {"error": "stopped"}
            found = PROGRESS.search(line)
            if not found:
                lines.append(line)
                continue
            part = min(1.0, int(found[1]) / 100)
            if part < last - 0.5:  # the second tool starts at zero again
                phase = min(phase + 1, PHASES[what] - 1)
            last = part
            report((phase + part) / PHASES[what], "maintain")
    codes = next((line.split()[1:] for line in reversed(lines) if line.startswith("RESULT ")), ["?", "?"])
    shown = [line for line in lines if not NOISE.search(line)]
    return {"codes": codes, "verdict": verdict(what, lines, codes), "lines": shown[-SHOWN_LINES:]}
