"""Plan, apply, verify, roll back, undo. Everything that changes Windows goes through here.

The order is always the same:
1. `plan` reads the present state and shows what would change. The plan carries a fingerprint.
2. `apply` needs that fingerprint. If the PC has changed since the review, nothing is applied.
3. Each step is read back after writing. If one fails, the earlier steps of the same setting
   are put back at once.
4. The states from before are kept in the history, so every change can be undone later.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from . import handlers as default_handlers
from .consent import Consent
from .handlers import Handler
from .history import History
from .model import Setting, Step

APPLIED, FAILED, UNDONE, SKIPPED = "applied", "failed", "undone", "skipped"


class PlanChanged(RuntimeError):
    """The PC is no longer in the state that was shown in the review."""


class Conflict(RuntimeError):
    """Something else has changed the value since we did."""


Elevate = Callable[[dict[str, Any]], dict[str, Any]]


class Engine:
    def __init__(
        self,
        history: History,
        consent: Consent,
        elevate: Elevate,
        handlers: dict[str, Handler] | None = None,
    ) -> None:
        self.history = history
        self.consent = consent
        self.elevate = elevate
        self.handlers = handlers or default_handlers.HANDLERS

    # ------------------------------------------------------------------ review

    def plan(self, settings: Iterable[Setting]) -> dict[str, Any]:
        """What exactly would change? Reads only."""
        items = [self._plan_item(setting) for setting in settings]
        items = [item for item in items if item["steps"]]
        return {
            "items": items,
            "admin": any(item["admin"] for item in items),
            "fingerprint": fingerprint(items),
        }

    def _plan_item(self, setting: Setting) -> dict[str, Any]:
        steps = [step for step in (self._plan_step(step) for step in setting.steps) if step]
        return {
            "id": setting.id,
            "text": setting.text,
            "module": setting.module,
            "risk": setting.risk.value,
            "restart": setting.restart.value,
            "facts": setting.facts,
            "admin": any(self.handlers[step["kind"]].admin(step["target"]) for step in steps),
            "steps": steps,
        }

    def _plan_step(self, step: Step) -> dict[str, Any] | None:
        handler = self.handlers[step.kind]
        before = handler.read(step.target)
        if handler.same(before, step.after):
            return None
        return {"kind": step.kind, "target": step.target, "before": before, "after": step.after}

    def current(self, setting: Setting) -> bool:
        """Is the setting already as the catalogue wants it?"""
        return all(
            self.handlers[step.kind].same(self.handlers[step.kind].read(step.target), step.after)
            for step in setting.steps
        )

    # ------------------------------------------------------------------ apply

    def apply(self, settings: list[Setting], expected: str, restore_point: bool, job: dict[str, Any]) -> dict[str, Any]:
        """Applies reviewed settings. `job` is what the elevated helper needs to build the same plan."""
        self.consent.require()
        plan = self.plan(settings)
        if plan["fingerprint"] != expected:
            raise PlanChanged("the system has changed since the review")
        batch = uuid.uuid4().hex[:12]
        outcome: dict[str, Any] = {"batch": batch, "results": [], "restore_point": None}
        elevated = [item for item in plan["items"] if item["admin"]]
        own = [item for item in plan["items"] if not item["admin"]]
        if elevated or restore_point:
            order = {**job, "action": "apply", "ids": [item["id"] for item in elevated]}
            answer = self.elevate({**order, "fingerprint": fingerprint(elevated), "restore_point": restore_point})
            outcome["restore_point"] = answer.get("restore_point")
            if answer.get("error"):
                return {**outcome, "error": answer["error"], "detail": answer.get("detail")}
            outcome["results"] += answer.get("results", [])
        outcome["results"] += self.perform(own)
        saved = [
            {**result, "change": self.history.add_change(batch, result, outcome["restore_point"])}
            for result in outcome["results"]
        ]
        return {**outcome, "results": saved}

    def perform(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Carries out planned items with the rights of this process."""
        return [self._perform_item(item) for item in items]

    def _perform_item(self, item: dict[str, Any]) -> dict[str, Any]:
        done: list[dict[str, Any]] = []
        try:
            for step in item["steps"]:
                handler = self.handlers[step["kind"]]
                if not handler.same(handler.read(step["target"]), step["before"]):
                    raise PlanChanged("the value has changed since the review")
                done.append(step)  # before writing: a half-written value must be put back as well
                handler.write(step["target"], step["after"])
                if not handler.same(handler.read(step["target"]), step["after"]):
                    raise OSError("Windows did not keep the new value")
        except Exception as error:  # noqa: BLE001 - every reason belongs into the history
            problems = self._put_back(done)
            return {**item, "status": FAILED, "error": _say(error), "rollback_errors": problems}
        return {**item, "status": APPLIED, "error": "", "rollback_errors": []}

    def _put_back(self, steps: list[dict[str, Any]]) -> list[str]:
        problems = []
        for step in reversed(steps):
            handler = self.handlers[step["kind"]]
            try:
                handler.write(step["target"], step["before"])
                if not handler.same(handler.read(step["target"]), step["before"]):
                    problems.append(default_handlers.label(step["kind"], step["target"]))
            except Exception as error:  # noqa: BLE001
                problems.append(f"{default_handlers.label(step['kind'], step['target'])}: {_say(error)}")
        return problems

    # ------------------------------------------------------------------ undo

    def undo(self, change_id: int, job: dict[str, Any], force: bool = False) -> dict[str, Any]:
        """Puts the states from before back."""
        self.consent.require()
        change = self.history.change(change_id)
        if change is None or change["status"] != APPLIED:
            raise LookupError("there is nothing to undo")
        steps = change["steps"]
        if any(self.handlers[step["kind"]].admin(step["target"]) for step in steps):
            answer = self.elevate({**job, "action": "undo", "steps": steps, "force": force})
        else:
            answer = self.revert(steps, force)
        if answer.get("conflict"):
            raise Conflict(answer["conflict"])
        if answer.get("error"):
            return {"status": APPLIED, "error": answer["error"]}
        self.history.mark_undone(change_id)
        return {"status": UNDONE, "error": ""}

    def revert(self, steps: list[dict[str, Any]], force: bool) -> dict[str, Any]:
        """Undo with the rights of this process."""
        for step in steps:
            handler = self.handlers[step["kind"]]
            now = handler.read(step["target"])
            untouched = handler.same(now, step["after"]) or handler.same(now, step["before"])
            if not untouched and not force:
                return {"conflict": default_handlers.label(step["kind"], step["target"])}
        problems = self._put_back(steps)
        return {"error": "; ".join(problems)} if problems else {}


def fingerprint(items: list[dict[str, Any]]) -> str:
    """Identifies a plan: same settings, same places, same values before and after."""
    core = [
        [item["id"], [[step["kind"], step["target"], step["before"], step["after"]] for step in item["steps"]]]
        for item in sorted(items, key=lambda item: item["id"])
    ]
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]


def _say(error: Exception) -> str:
    text = str(error).strip() or type(error).__name__
    return text.splitlines()[0][:300]
