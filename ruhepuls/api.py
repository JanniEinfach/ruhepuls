"""What the window may ask and start. Every answer is JSON, every refusal a key of the texts."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from . import APP_NAME, PROJECT_PAGE, VERSION, drivers
from .core import elevate, store
from .core.consent import ConsentMissing
from .core.engine import Conflict, PlanChanged
from .jobs import Busy, JobFailed, Jobs
from .measure import frames
from .service import Service
from .storage import guard, items, media, worker_process
from .storage.service import Problem

# Windows pages and addresses the window may open. Nothing else is ever started.
WINDOWS_PAGES = {
    "apps": "ms-settings:appsfeatures",
    "display": "ms-settings:display",
    "graphics": "ms-settings:display-advancedgraphics",
    "storage": "ms-settings:storagepolicies",
    "updates": "ms-settings:windowsupdate",
    "security": "windowsdefender:",
    "core-isolation": "windowsdefender://coreisolation",
    "startup": "ms-settings:startupapps",
    "location": "ms-settings:privacy-location",
}
SYSTEM_TOOLS = {"restore": "rstrui.exe", "protection": "SystemPropertiesProtection.exe"}


class Api:
    def __init__(self, service: Service, log: Any = lambda _text: None) -> None:
        self.service = service
        self.storage = service.storage
        self.jobs = Jobs(log)
        self.links = _known_links()

    # ------------------------------------------------------------------ start

    def prepare(self) -> None:
        """Runs in the background when the program starts."""
        self.storage.remover.sweep_leftovers()
        if self.service.stale():
            self.start("scan", {})
        self.storage.measure_brooms()

    def busy(self) -> bool:
        return bool(self.jobs.active() or self.service.trials.state()) or self.storage.change.locked()

    # ------------------------------------------------------------------ questions

    def get(self, name: str, query: dict[str, str]) -> Any:
        service = self.service
        simple = {
            "status": self.status,
            "profile": service.profile,
            "health": service.health,
            "settings": service.settings,
            "changes": service.changes,
            "restore": service.restore_state,
            "driver": self.driver,
            "export": service.export,
            "storage": self.storage.state,
            "storage/todo": self.storage.todo,
            "storage/videos": self.storage.videos,
            "storage/log": self.storage.log.all,
            "frames": self.frames_state,
        }
        if name in simple:
            return simple[name]()
        if name == "job":
            return self.jobs.get(query["id"])
        if name == "measurements":
            return service.history.measurements(query.get("kind", ""))
        if name == "storage/folder":
            return self.storage.folder(query.get("path", ""))
        if name == "storage/area":
            return self.storage.area(query.get("names", "").split(","))
        if name == "storage/files":
            return self.storage.files(query)
        if name == "storage/parts":
            return self.storage.log.parts(int(query["id"]))
        raise Problem("unknown-page")

    def status(self) -> dict[str, Any]:
        facts = self.service.facts()
        config = self.service.config()
        return {
            "app": {"name": APP_NAME, "version": VERSION, "data": str(self.service.data), "page": PROJECT_PAGE},
            "consent": self.service.consent.state(),
            "config": {**config, "goal": self.service.goal().value, "goal_chosen": config["goal"] is not None},
            "admin": elevate.is_admin(),
            "jobs": self.jobs.active(),
            "scanned": facts["at"] if facts else None,
            "reboot": len(self.service.waiting_for_reboot()),
            "trial": self.service.trials.state(),
        }

    def driver(self) -> dict[str, Any]:
        machine = self.service.profile() or {}
        caps = [
            {"name": screen["name"], "hz": screen["hz"], "cap": drivers.frame_cap(screen["hz"])}
            for screen in machine.get("screens") or []
        ]
        return {"check": self.service.driver(), "caps": caps, "tools": drivers.TOOLS}

    def frames_state(self) -> dict[str, Any]:
        last = store.load(self.service.data / "frames.json", {})
        return {"ready": frames.ready(self.service.data), "version": frames.VERSION, "last": last.get("process")}

    # ------------------------------------------------------------------ actions

    def post(self, name: str, body: dict[str, Any]) -> Any:
        try:
            return self._post(name, body)
        except ConsentMissing:
            raise Problem("consent-missing") from None
        except PlanChanged:
            raise Problem("plan-changed") from None
        except Busy:
            raise Problem("busy") from None
        except JobFailed as error:
            raise Problem(error.code, **error.facts) from None

    def _post(self, name: str, body: dict[str, Any]) -> Any:
        service = self.service
        match name:
            case "consent":
                return service.consent.accept(int(body["version"]), str(body.get("language", "en")))
            case "withdraw":
                return service.consent.withdraw()
            case "config":
                return service.configure(body)
            case "plan":
                return service.plan([str(entry) for entry in body["ids"]])
            case "compare":
                return service.compare(_numbers(body["before"]), _numbers(body["after"]))
            case "start":
                return self.start(str(body["kind"]), body)
            case "stop":
                self.jobs.stop(str(body["id"]))
                return {"ok": True}
            case "forget-measurement":
                service.history.delete_measurement(int(body["id"]))
                return {"ok": True}
            case "keep-trial":
                return service.trials.keep()
            case "end-trial":
                return service.trials.give_up()
            case "programs":
                return frames.programs()
            case "open":
                return self.open(body)
            case _ if name.startswith("storage/"):
                return self._storage(name.removeprefix("storage/"), body)
        raise Problem("unknown-page")

    def start(self, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        """Starts a long task and returns its job."""
        service = self.service
        if kind in ("apply", "undo"):
            service.consent.require()
        tasks = {
            "scan": (service.scan, "scan"),
            "apply": (
                lambda report, stopped: service.apply(
                    [str(entry) for entry in body["ids"]],
                    str(body["fingerprint"]),
                    [str(entry) for entry in body.get("accepted", [])],
                    bool(body.get("restore_point")),
                    report,
                    stopped,
                ),
                "change",
            ),
            "undo": (
                lambda report, stopped: self._undo(int(body["id"]), bool(body.get("force")), report, stopped),
                "change",
            ),
            "restore": (lambda report, stopped: service.restore(str(body["what"]), report, stopped), "change"),
            "maintain": (lambda report, stopped: service.maintain(str(body["what"]), report, stopped), "change"),
            "measure": (
                lambda report, stopped: service.measure(str(body["what"]), body, report, stopped),
                "measure",
            ),
            "driver": (service.check_driver, "online"),
            "frames-tool": (service.get_frames_tool, "online"),
            "drive": (lambda report, stopped: self._measure_drive(str(body["drive"]), report, stopped), "drive"),
        }
        if kind not in tasks:
            raise Problem("unknown-page")
        task, group = tasks[kind]
        return self.jobs.start(kind if kind != "measure" else f"measure-{body['what']}", _plain(task), group)

    def _undo(self, change: int, force: bool, report: Any, stopped: Any) -> dict[str, Any]:
        try:
            return self.service.undo(change, force, report, stopped)
        except Conflict as error:
            raise JobFailed("undo-conflict", place=str(error), id=change) from None
        except LookupError:
            raise JobFailed("undo-nothing") from None

    def _measure_drive(self, drive: str, report: Any, stopped: Any) -> dict[str, Any]:
        if drive not in guard.drives():
            raise JobFailed("unknown-page")
        worker_process.run(drive, self.storage.disk.file(drive), report, stopped)
        self.storage.measure_brooms()
        return {"drive": drive}

    # ------------------------------------------------------------------ opening things

    def open(self, body: dict[str, Any]) -> dict[str, Any]:
        """Opens a Windows page, a known address or a place in the Explorer. Never a program."""
        if body.get("page") == "data":
            subprocess.Popen(["explorer.exe", str(self.service.data)])
        elif page := WINDOWS_PAGES.get(str(body.get("page"))):
            os.startfile(page)
        elif tool := SYSTEM_TOOLS.get(str(body.get("page"))):
            subprocess.Popen([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", tool)])
        elif link := str(body.get("link") or ""):
            if not self._known_link(link):
                raise Problem("unknown-page")
            os.startfile(link)
        elif game := str(body.get("steam") or ""):
            if game not in {entry["id"] for entry in items.steam_games()}:
                raise Problem("guard.gone")
            os.startfile(f"steam://uninstall/{game.removeprefix('steam-')}")
        elif path := str(body.get("path") or ""):
            self._show(path, bool(body.get("play")))
        else:
            raise Problem("unknown-page")
        return {"ok": True}

    def _known_link(self, link: str) -> bool:
        """Only addresses from the program itself or from the maker's own driver search."""
        sources = {source for setting in self.service.catalogue() for source in setting.sources}
        checked = self.service.driver() or {}
        pages = {checked.get("page"), *((checked.get(kind) or {}).get("page") for kind in ("game", "studio"))}
        return link in self.links | sources | pages

    @staticmethod
    def _show(path: str, play: bool) -> None:
        if not guard.shape(path).allowed:
            raise Problem("guard.invalid")
        if not os.path.exists(path):
            raise Problem("guard.gone")
        if os.path.isdir(path):
            subprocess.Popen(["explorer.exe", path])
        elif play and os.path.splitext(path)[1].lower() in media.OPENABLE:
            os.startfile(path)
        else:
            subprocess.Popen(f'explorer.exe /select,"{path}"')

    # ------------------------------------------------------------------ storage

    def _storage(self, name: str, body: dict[str, Any]) -> Any:
        if name in ("delete", "empty"):
            self.service.consent.require()
        match name:
            case "delete":
                if "id" in body:
                    return self.storage.delete_item(str(body["id"]))
                return self.storage.delete_paths([str(path) for path in body["paths"]])
            case "restore":
                return self.storage.restore(int(body["id"]))
            case "empty":
                ids = body.get("ids")
                return self.storage.empty_stash(None if ids is None else _numbers(ids))
            case "keep":
                log = self.storage.log
                (log.hide if body["on"] else log.unhide)(str(body["id"])[:80])
                return {"ok": True}
        raise Problem("unknown-page")


def _plain(task: Any) -> Any:
    """Lets service functions raise their own errors inside a job."""

    def run(report: Any, stopped: Any) -> Any:
        try:
            return task(report, stopped)
        except ConsentMissing:
            raise JobFailed("consent-missing") from None
        except PlanChanged:
            raise JobFailed("plan-changed") from None

    return run


def _numbers(values: Any) -> list[int]:
    return [int(value) for value in values]


def _known_links() -> set[str]:
    """Addresses that appear in the texts and lists of the program."""
    package = Path(__file__).parent
    texts = [path.read_text(encoding="utf-8") for path in (package / "texts").glob("*.json")]
    texts += [path.read_text(encoding="utf-8") for path in (package / "catalog").glob("*.json")]
    found = {link for text in texts for link in re.findall(r'https://[^"\s\\]+', json.dumps(json.loads(text)))}
    return found | set(drivers.PAGES.values()) | set(drivers.TOOLS.values()) | {PROJECT_PAGE}
