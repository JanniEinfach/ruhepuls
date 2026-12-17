"""Everything the helper may do with administrator rights. Nothing else is possible.

Orders come from a file the normal user can write, so they are never trusted: settings are looked
up in the catalogue again, undo steps must point to known places, names are checked.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import care, catalog
from .core import handlers, powershell
from .core.consent import Consent
from .core.engine import Engine, fingerprint
from .core.history import History
from .core.model import Goal
from .inventory import collect, profile
from .measure import drivertrace, frames
from .storage import work

Order = dict[str, Any]
Report = Callable[[float | None, str], None]
Stopped = Callable[[], bool]


def execute(order: Order, data: Path, report: Report, stopped: Stopped) -> dict[str, Any]:
    action = ACTIONS.get(str(order.get("action")))
    if action is None:
        return {"error": "unknown-action"}
    return action(order, data, report, stopped)


# ---------------------------------------------------------------------- settings


def settings_for(data: Path, goal: str, ids: list[str]) -> list:
    """Builds the catalogue afresh and picks the wanted entries."""
    facts = collect.load(data)
    if not facts:
        return []
    wanted = set(ids)
    found = catalog.build(profile.build(facts), Goal(goal), facts.get("switches"))
    return [setting for setting in found if setting.id in wanted]


def _engine(data: Path) -> Engine:
    def nobody(_order: Order) -> dict[str, Any]:
        raise RuntimeError("the helper does not start another helper")

    return Engine(History(data / "history.db"), Consent(data), nobody)


def _apply(order: Order, data: Path, report: Report, _stopped: Stopped) -> dict[str, Any]:
    answer: dict[str, Any] = {"restore_point": None, "results": []}
    engine = _engine(data)
    engine.consent.require()
    ids = [str(entry) for entry in order.get("ids", [])]
    items = engine.plan(settings_for(data, order["goal"], ids))["items"] if ids else []
    if fingerprint(items) != order["fingerprint"]:
        return {**answer, "error": "plan-changed"}
    if any(not catalog.allowed(step["kind"], step["target"]) for item in items for step in item["steps"]):
        return {**answer, "error": "not-allowed"}
    if order.get("restore_point"):
        report(None, "restore-point")
        created = powershell.run("restore.ps1", {"Action": "create", "Label": "Ruhepuls"}, timeout=300)
        if created.get("error"):
            return {**answer, "error": "restore-point-failed", "detail": created["error"]}
        answer["restore_point"] = created["point"]
    report(None, "apply")
    return {**answer, "results": engine.perform(items)}


def _undo(order: Order, data: Path, report: Report, _stopped: Stopped) -> dict[str, Any]:
    steps = order["steps"]
    for step in steps:
        if step["kind"] not in handlers.HANDLERS or not catalog.allowed(step["kind"], step["target"]):
            return {"error": "not-allowed"}
    report(None, "undo")
    return _engine(data).revert(steps, bool(order.get("force")))


def _restore(order: Order, _data: Path, report: Report, _stopped: Stopped) -> dict[str, Any]:
    action = str(order.get("what"))
    if action not in ("create", "enable", "list"):
        return {"error": "unknown-action"}
    report(None, "restore-point")
    arguments = {"Action": action, **({"Label": "Ruhepuls"} if action == "create" else {})}
    return powershell.run("restore.ps1", arguments, timeout=300)


# ---------------------------------------------------------------------- measurements


def _trace(order: Order, data: Path, report: Report, stopped: Stopped) -> dict[str, Any]:
    seconds = min(120, max(5, int(order.get("seconds", drivertrace.SECONDS))))
    return drivertrace.run(data / "jobs", report, stopped, seconds)


def _frames(order: Order, data: Path, report: Report, _stopped: Stopped) -> dict[str, Any]:
    report(None, "frames")
    try:
        seconds = min(600, max(10, int(order.get("seconds", frames.SECONDS))))
        return {"csv": frames.record(data, str(order.get("process")), seconds)}
    except frames.FrameError as error:
        return {"error": str(error)}


def _boot(_order: Order, _data: Path, _report: Report, _stopped: Stopped) -> dict[str, Any]:
    return powershell.run("boot.ps1", timeout=60)


# ---------------------------------------------------------------------- maintenance


def _maintain(order: Order, _data: Path, report: Report, stopped: Stopped) -> dict[str, Any]:
    return care.run(str(order.get("what")), report, stopped)


def _storage(order: Order, _data: Path, report: Report, _stopped: Stopped) -> dict[str, Any]:
    report(None, "storage")
    return work.elevated(str(order.get("item")))


ACTIONS: dict[str, Callable[[Order, Path, Report, Stopped], dict[str, Any]]] = {
    "apply": _apply,
    "undo": _undo,
    "restore": _restore,
    "trace": _trace,
    "frames": _frames,
    "boot": _boot,
    "maintain": _maintain,
    "storage": _storage,
}
