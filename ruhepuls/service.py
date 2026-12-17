"""The heart of the program, used by the window and by the command line alike."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import APP_NAME, VERSION, catalog, drivers, texts
from .core import elevate, protection, store
from .core.consent import Consent
from .core.engine import Engine
from .core.handlers import label, show
from .core.history import History
from .core.model import Goal, Risk, Setting
from .core.paths import ROOT, data_dir
from .core.powershell import NO_WINDOW
from .inventory import collect, native, profile
from .jobs import JobFailed, Report, Stopped
from .measure import frames, health, network, stats
from .storage.service import Storage
from .trials import Trials

LANGUAGES = ("de", "en")
STALE_SECONDS = 24 * 60 * 60
# Which numbers of a measurement can be compared, and whether a lower one is better
COMPARABLE = {
    "pulse": {"lost_percent": True, "p99_us": True, "longest_us": True},
    "network": {"median_ms": True, "jitter_ms": True, "p95_ms": True},
    "frames": {"average_fps": False, "low_fps": False, "p99_ms": True},
}


def default_language() -> str:
    """Language of the Windows display."""
    import ctypes

    code = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    return "de" if code & 0x3FF == 0x07 else "en"


class Service:
    def __init__(self, data: Path | None = None) -> None:
        self.data = data or data_dir()
        self.data.mkdir(parents=True, exist_ok=True)
        self.consent = Consent(self.data)
        self.history = History(self.data / "history.db")
        self.engine = Engine(self.history, self.consent, self._elevate)
        self.storage = Storage(self.data, self._elevate, lambda: self.config()["language"])
        self.trials = Trials(lambda change: self.undo(change, force=True))
        self.report: Report = lambda _part, _note: None
        self.stopped: Stopped = lambda: False

    def _elevate(self, order: dict[str, Any]) -> dict[str, Any]:
        return elevate.run(order, self.data, self.report, self.stopped)

    @contextmanager
    def _telling(self, report: Report, stopped: Stopped) -> Iterator[None]:
        """Progress of the helper goes to this task, and only as long as it runs."""
        before = self.report, self.stopped
        self.report, self.stopped = report, stopped
        try:
            yield
        finally:
            self.report, self.stopped = before

    def elevated(self, order: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        """Runs an order in the helper and turns its errors into exceptions."""
        answer = elevate.run(order, self.data, report, stopped)
        if answer.get("error"):
            raise _refusal(answer)
        return answer

    # ------------------------------------------------------------------ configuration

    def config(self) -> dict[str, Any]:
        saved = store.load(self.data / "config.json", {})
        saved = saved if isinstance(saved, dict) else {}
        language = saved.get("language")
        goal = saved.get("goal")
        return {
            "language": language if language in LANGUAGES else default_language(),
            "goal": goal if goal in set(Goal) else None,
            "excluded": [path for path in saved.get("excluded", []) if isinstance(path, str)],
        }

    def configure(self, changes: dict[str, Any]) -> dict[str, Any]:
        now = self.config()
        if changes.get("language") in LANGUAGES:
            now["language"] = changes["language"]
        if changes.get("goal") in set(Goal):
            now["goal"] = changes["goal"]
        if isinstance(changes.get("excluded"), list):
            now["excluded"] = sorted({str(path).rstrip("\\") for path in changes["excluded"] if str(path).strip()})
        store.save(self.data / "config.json", now)
        return now

    def goal(self) -> Goal:
        """What matters most to the user; until they say so, a guess from the hardware."""
        chosen = self.config()["goal"]
        if chosen:
            return Goal(chosen)
        machine = self.profile()
        gaming = bool(machine and (machine["gpu"] or {}).get("kind") == "discrete")
        return Goal.COMPETITIVE if gaming else Goal.EVERYDAY

    # ------------------------------------------------------------------ what is there

    def scan(self, report: Report = lambda _part, _note: None, _stopped: Stopped = lambda: False) -> dict[str, Any]:
        collect.refresh(self.data, lambda part, _name: report(part, "scan"))
        return {"at": time.time()}

    def facts(self) -> dict[str, Any] | None:
        """The last readings, with the start time of right now."""
        facts = collect.load(self.data)
        if not facts or not facts.get("os"):
            return facts
        boot = datetime.fromtimestamp(native.boot_time(), UTC).isoformat()
        return {**facts, "os": {**facts["os"], "boot": boot}}

    def stale(self) -> bool:
        """Readings from before the last start, or older than a day, may no longer be true."""
        facts = self.facts()
        return not facts or facts["at"] < max(native.boot_time(), time.time() - STALE_SECONDS)

    def profile(self) -> dict[str, Any] | None:
        facts = self.facts()
        return profile.build(facts) if facts else None

    def health(self) -> list[dict[str, Any]]:
        machine = self.profile()
        return health.run(machine) if machine else []

    def catalogue(self) -> list[Setting]:
        facts = self.facts()
        if not facts:
            return []
        return catalog.build(profile.build(facts), self.goal(), facts.get("switches"))

    def settings(self) -> list[dict[str, Any]]:
        """The catalogue as rows for the window."""
        return [
            {
                "id": setting.id,
                "text": setting.text,
                "module": setting.module,
                "risk": setting.risk.value,
                "restart": setting.restart.value,
                "facts": setting.facts,
                "level": setting.advice.level.value,
                "reason": setting.advice.reason,
                "reason_facts": setting.advice.facts,
                "sources": setting.sources,
                "security": setting.security,
                "admin": any(self.engine.handlers[step.kind].admin(step.target) for step in setting.steps),
            }
            for setting in self.catalogue()
        ]

    # ------------------------------------------------------------------ changes

    def _chosen(self, ids: list[str]) -> list[Setting]:
        wanted = set(ids)
        found = [setting for setting in self.catalogue() if setting.id in wanted]
        if not found or len(found) != len(wanted):
            raise JobFailed("unknown-setting")
        return found

    def plan(self, ids: list[str]) -> dict[str, Any]:
        """The review: every single value with its old and new state."""
        plan = self.engine.plan(self._chosen(ids))
        items = [{**item, "steps": [_readable(step) for step in item["steps"]]} for item in plan["items"]]
        return {**plan, "items": items, "restore": self.restore_state() if plan["admin"] else None}

    def apply(
        self,
        ids: list[str],
        fingerprint: str,
        accepted: list[str],
        restore_point: bool,
        report: Report = lambda _part, _note: None,
        stopped: Stopped = lambda: False,
    ) -> dict[str, Any]:
        """Applies what was reviewed. Everything that is not `safe` must be accepted one by one."""
        self.consent.require()
        chosen = self._chosen(ids)
        missing = [setting.id for setting in chosen if setting.risk != Risk.SAFE and setting.id not in accepted]
        if missing:
            raise JobFailed("not-accepted")
        with self._telling(report, stopped):
            outcome = self.engine.apply(chosen, fingerprint, restore_point, {"goal": self.goal().value})
        kinds = {step["kind"] for result in outcome["results"] for step in result["steps"]}
        collect.refresh_after(self.data, kinds)
        if outcome.get("error"):
            raise _refusal(outcome)
        results = [{**result, "steps": [_readable(step) for step in result["steps"]]} for result in outcome["results"]]
        return {**outcome, "results": results, "trial": self.trials.start(outcome["results"])}

    def undo(
        self,
        change: int,
        force: bool = False,
        report: Report = lambda _part, _note: None,
        stopped: Stopped = lambda: False,
    ) -> dict[str, Any]:
        with self._telling(report, stopped):
            outcome = self.engine.undo(change, {"goal": self.goal().value}, force)
        entry = self.history.change(change) or {"steps": []}
        collect.refresh_after(self.data, {step["kind"] for step in entry["steps"]})
        if outcome["error"]:
            raise _refusal(outcome)
        return outcome

    def changes(self) -> list[dict[str, Any]]:
        waiting = {change["id"] for change in self.waiting_for_reboot()}
        return [
            {**change, "steps": [_readable(step) for step in change["steps"]], "waiting": change["id"] in waiting}
            for change in self.history.changes()
        ]

    def restore_state(self) -> dict[str, Any]:
        saved = store.load(self.data / "restore.json", {})
        return {**protection.state(), "points": saved.get("points"), "seen": saved.get("seen")}

    def restore(self, what: str, report: Report, stopped: Stopped) -> dict[str, Any]:
        """Lists, creates or enables restore points (administrator rights)."""
        if what in ("create", "enable"):
            self.consent.require()
        answer = self.elevated({"action": "restore", "what": what}, report, stopped)
        if what == "list":
            points = answer.get("points") or []
            points = points if isinstance(points, list) else [points]
            store.save(self.data / "restore.json", {"points": points, "seen": time.time()})
        return answer

    def waiting_for_reboot(self) -> list[dict[str, Any]]:
        return self.history.waiting_for_reboot(native.boot_time())

    # ------------------------------------------------------------------ measurements

    def context(self) -> dict[str, Any]:
        """Circumstances that decide whether two measurements may be compared."""
        machine = self.profile() or {}
        applied = [change["setting"] for change in self.history.changes() if change["status"] == "applied"]
        return {
            "goal": self.goal().value,
            "plan": (machine.get("power") or {}).get("plan_name"),
            "driver": (machine.get("gpu") or {}).get("driver_shown"),
            "uplink": (machine.get("uplink") or {}).get("name"),
            "applied": applied,
        }

    def measure(self, kind: str, options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        runner: dict[str, Callable[..., dict[str, Any]]] = {
            "pulse": self._pulse,
            "network": self._network,
            "load": self._load,
            "trace": self._trace,
            "frames": self._frames,
            "boot": self._boot,
        }
        if kind not in runner:
            raise JobFailed("unknown-page")
        result = runner[kind](options, report, stopped)
        if stopped():
            return {"kind": kind, "result": None}
        label_text = str(options.get("label") or "")
        entry = self.history.add_measurement(kind, label_text, self.context(), result)
        return {"id": entry, "kind": kind, "result": result}

    def _pulse(self, options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        seconds = min(120, max(5, int(options.get("seconds", 20))))
        with subprocess.Popen(
            [sys.executable, "-I", str(ROOT / "start.py"), "--pulse", str(seconds)],
            stdout=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        ) as process:
            start = time.monotonic()
            while process.poll() is None:
                report(min(0.99, (time.monotonic() - start) / (seconds + 2.5)), "pulse")
                if stopped():
                    process.kill()
                    return {}
                time.sleep(0.2)
            answer = process.stdout.read() if process.stdout else b""
        try:
            return json.loads(answer.decode())
        except ValueError:
            raise JobFailed("measure-failed") from None

    def _network(self, options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        machine = self.profile() or {}
        cards = machine.get("adapters") or []
        gateway = next((card["gateway"] for card in cards if card.get("up") and card.get("gateway")), None)
        try:
            found = network.run(gateway, report, stopped, extra=str(options.get("host") or ""))
        except (ValueError, OSError):
            raise JobFailed("host-unknown") from None
        uplink = machine.get("uplink") or {}
        return {**found, "vpn": uplink.get("name") if uplink.get("virtual") else None}

    def _load(self, _options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        return network.under_load(report, stopped)

    def _trace(self, options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        return self.elevated({"action": "trace", "seconds": options.get("seconds", 15)}, report, stopped)

    def _frames(self, options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        try:
            if options.get("csv"):
                return frames.parse(str(options["csv"]))
            order = {"action": "frames", "process": options.get("process"), "seconds": options.get("seconds", 60)}
            answer = self.elevated(order, report, stopped)
            return frames.parse(answer["csv"])
        except frames.FrameError as error:
            raise JobFailed(f"frames.{error}") from None

    def _boot(self, _options: dict[str, Any], report: Report, stopped: Stopped) -> dict[str, Any]:
        starts = self.elevated({"action": "boot"}, report, stopped).get("starts") or []
        return {"starts": starts if isinstance(starts, list) else [starts]}

    def compare(self, before: list[int], after: list[int]) -> dict[str, Any]:
        """Compares several runs before with several runs after a change."""
        groups = [[self.history.measurement(entry) for entry in ids] for ids in (before, after)]
        rows = [row for group in groups for row in group]
        kinds = {row["kind"] for row in rows if row}
        if not all(groups) or None in rows or len(kinds) != 1 or not kinds <= set(COMPARABLE):
            raise JobFailed("not-comparable")
        kind = kinds.pop()
        result = []
        for name, lower in COMPARABLE[kind].items():
            values = [[_reading(row, name) for row in group] for group in groups]
            values = [[value for value in group if value is not None] for group in values]
            if all(values):
                result.append({"name": name, **stats.compare(*values, lower_is_better=lower)})
        contexts = {json.dumps({**row["context"], "applied": None}, sort_keys=True) for row in rows}
        return {"kind": kind, "rows": result, "same_conditions": len(contexts) == 1}

    # ------------------------------------------------------------------ drivers and care

    def check_driver(self, _report: Report, _stopped: Stopped) -> dict[str, Any]:
        machine = self.profile()
        if not machine or not machine["gpu"]:
            raise JobFailed("not-scanned")
        answer = drivers.check(machine["gpu"], bool((machine["os"] or {}).get("win11")), machine["form"] == "laptop")
        store.save(self.data / "driver.json", answer)
        return answer

    def driver(self) -> dict[str, Any] | None:
        return store.load(self.data / "driver.json")

    def get_frames_tool(self, _report: Report, _stopped: Stopped) -> dict[str, Any]:
        try:
            frames.download(self.data)
        except frames.FrameError as error:
            raise JobFailed(f"frames.{error}") from None
        return {"ready": True}

    def maintain(self, what: str, report: Report, stopped: Stopped) -> dict[str, Any]:
        if what != "check":
            self.consent.require()
        return self.elevated({"action": "maintain", "what": what}, report, stopped)

    # ------------------------------------------------------------------ report for others

    def export(self) -> dict[str, Any]:
        """Everything useful for a question in a forum, without names, paths or serial numbers."""
        machine = self.profile() or {}
        gpu = machine.get("gpu") or {}
        return {
            "program": f"{APP_NAME} {VERSION}",
            "python": platform.python_version(),
            "os": {key: (machine.get("os") or {}).get(key) for key in ("caption", "release", "build", "ubr")},
            "cpu": (machine.get("cpu") or {}).get("name"),
            "ram": {key: (machine.get("ram") or {}).get(key) for key in ("bytes", "type", "running", "channels")},
            "gpu": {key: gpu.get(key) for key in ("name", "driver_shown", "rebar")},
            "board": machine.get("board"),
            "bios": machine.get("bios"),
            "screens": [
                {key: screen[key] for key in ("width", "height", "hz", "max_hz")}
                for screen in machine.get("screens") or []
            ],
            "health": [{key: row[key] for key in ("state", "reason")} for row in self.health()],
            "settings": [
                {"id": row["id"].split("@")[0], "level": row["level"]}
                for row in self.settings()
                if row["module"] not in ("startup", "devices")
            ],
            "changes": [
                {"setting": change["setting"].split("@")[0], "status": change["status"], "at": change["at"]}
                for change in self.history.changes()
            ],
            "unreadable": sorted(machine.get("errors") or {}),
        }


def _refusal(answer: dict[str, Any]) -> JobFailed:
    """The helper answers with a key of the texts or with the words of Windows."""
    code, detail = str(answer["error"]), answer.get("detail")
    for group in ("helper", "frames"):
        if isinstance(texts.find("en", f"{group}.{code}"), str):
            return JobFailed(f"{group}.{code}", detail=detail or code)
    return JobFailed("helper.other", detail=detail or code)


def _reading(row: dict[str, Any], name: str) -> float | None:
    """One number of a measurement; for the network test that of the first internet server."""
    result = row["result"]
    if row["kind"] == "network":
        result = next((target for target in result.get("targets", []) if target["kind"] == "internet"), {})
    value = result.get(name)
    return float(value) if isinstance(value, int | float) else None


def _readable(step: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": step["kind"],
        "label": label(step["kind"], step["target"]),
        "before": show(step["kind"], step["before"]),
        "after": show(step["kind"], step["after"]),
    }
