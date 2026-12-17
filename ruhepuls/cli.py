"""The command line: the same functions as the window, for people who like to type or automate.

Reading works at once and without administrator rights. Changes need the accepted notice, show
every value first and ask. `--json` prints plain data for scripts.
"""

from __future__ import annotations

import argparse
import codecs
import ctypes
import io
import json
import msvcrt
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from . import APP_NAME, VERSION, cli_show, texts
from .core.consent import ConsentMissing
from .core.engine import Conflict, PlanChanged
from .core.model import Risk
from .jobs import JobFailed
from .service import LANGUAGES, Service

MEASUREMENTS = ("pulse", "network", "load", "trace", "boot")
POINTS = ("status", "list", "create", "enable")
TRIAL_PAUSE = 0.1


class Aborted(Exception):
    """The user said no."""


class Shell:
    """One call of the command line."""

    def __init__(self, options: argparse.Namespace, service: Service) -> None:
        self.options = options
        self.service = service
        self.language = options.lang or service.config()["language"]
        self.width = 0

    # ------------------------------------------------------------------ talking

    def say(self, key: str, **facts: Any) -> str:
        return texts.say(self.language, key, facts)

    def out(self, data: Any, lines: Callable[[], list[str]]) -> None:
        """Prints data as JSON or as text. JSON stays ASCII, so that no code page can break it."""
        if self.options.json:
            print(json.dumps(data, indent=2))
        else:
            print("\n".join(lines()))

    def progress(self, part: float | None, note: str) -> None:
        if self.options.json or not sys.stderr.isatty():
            return
        name = texts.find(self.language, f"notes.{note}") or self.say("top.working")
        text = f"{name} … {round(part * 100)} %" if part is not None else f"{name} …"
        print(f"\r{text:<{self.width}}", end="", file=sys.stderr, flush=True)
        self.width = len(text)

    def clear(self) -> None:
        if self.width:
            print("\r" + " " * self.width + "\r", end="", file=sys.stderr, flush=True)
            self.width = 0

    def ask(self, key: str, **facts: Any) -> bool:
        """A question for a person. Without one the answer is no."""
        if self.options.json or not sys.stdin.isatty():
            return False
        answer = input(f"{self.say(key, **facts)} [{self.say('cli.yes')}/{self.say('cli.no')}] ")
        return answer.strip().lower()[:1] == self.say("cli.yes")

    # ------------------------------------------------------------------ reading

    def status(self) -> None:
        service = self.service
        facts = service.facts()
        data = {
            "version": VERSION,
            "data": str(service.data),
            "scanned": facts["at"] if facts else None,
            "consent": service.consent.state(),
            "goal": service.goal().value,
            "waiting_for_restart": len(service.waiting_for_reboot()),
            "restore_points": service.restore_state(),
        }
        self.out(data, lambda: cli_show.status(self, data))

    def scan(self) -> None:
        self.service.scan(self.progress)
        self.clear()
        self.health()

    def _need_scan(self) -> None:
        if not self.service.facts():
            self.service.scan(self.progress)
            self.clear()

    def info(self) -> None:
        self._need_scan()
        profile = self.service.profile() or {}
        self.out(profile, lambda: cli_show.info(self, profile))

    def health(self) -> None:
        self._need_scan()
        rows = self.service.health()
        self.out(rows, lambda: cli_show.health(self, rows))

    def list(self) -> None:
        self._need_scan()
        rows = [
            {**row, "short": short}
            for short, row in short_names(self.service.settings()).items()
            if (self.options.all or row["level"] in ("recommended", "optional"))
            and (not self.options.module or row["module"] == self.options.module)
            and (not self.options.risk or row["risk"] == self.options.risk)
        ]
        self.out(rows, lambda: cli_show.suggestions(self, rows))

    def history(self) -> None:
        rows = self.service.changes()
        self.out(rows, lambda: cli_show.history(self, rows))

    def driver(self) -> None:
        self._need_scan()
        answer = self.service.check_driver(self.progress, lambda: False)
        self.out(answer, lambda: cli_show.driver(self, answer))

    def measure(self) -> None:
        self._need_scan()
        options = {"seconds": self.options.seconds, "host": self.options.host, "label": self.options.label}
        wanted = {name: value for name, value in options.items() if value}
        answer = self.service.measure(self.options.what, wanted, self.progress, lambda: False)
        self.clear()
        self.out(answer, lambda: cli_show.measurement(self, answer))

    def measurements(self) -> None:
        rows = self.service.history.measurements(self.options.what or "")
        self.out(rows, lambda: cli_show.measurements(self, rows))

    def compare(self) -> None:
        answer = self.service.compare(self.options.before, self.options.after)
        self.out(answer, lambda: cli_show.comparison(self, answer))

    # ------------------------------------------------------------------ notice

    def notice(self) -> None:
        state = self.service.consent.state()
        if not self.options.json:
            print("\n".join(cli_show.notice(self)))
        if self.options.withdraw:
            state = self.service.consent.withdraw()
        elif not state["accepted"] and (self.options.accept or self.ask("cli.accept_notice")):
            state = self.service.consent.accept(state["version"], self.language)
        key = "notice.accepted" if state["accepted"] else "notice.missing"
        self.out(state, lambda: ["", self.say(key, **state)])

    # ------------------------------------------------------------------ changing

    def _chosen(self) -> list[str]:
        self._need_scan()
        known = short_names(self.service.settings())
        full = {row["id"]: row["id"] for row in known.values()} | {short: row["id"] for short, row in known.items()}
        missing = [name for name in self.options.ids if name not in full]
        if missing:
            raise JobFailed("cli.unknown-id", names=", ".join(missing))
        return [full[name] for name in self.options.ids]

    def plan(self) -> None:
        plan = self.service.plan(self._chosen())
        self.out(plan, lambda: cli_show.plan(self, plan))

    def apply(self) -> None:
        self.service.consent.require()
        ids = self._chosen()
        plan = self.service.plan(ids)
        if not self.options.json:
            print("\n".join(cli_show.plan(self, plan)))
        if not plan["items"]:
            if self.options.json:
                print(json.dumps({"results": []}))
            return
        accepted = self._accept_risks(plan)
        if not self.options.yes and not self.ask("cli.confirm"):
            raise Aborted
        point = bool(self.options.restore_point)
        outcome = self.service.apply(ids, plan["fingerprint"], accepted, point, self.progress, lambda: False)
        self.clear()
        self.out(outcome, lambda: cli_show.outcome(self, outcome))
        if outcome.get("trial"):
            self._trial(outcome["trial"]["seconds"])
        if any(result["status"] != "applied" for result in outcome["results"]):
            raise SystemExit(1)

    def _accept_risks(self, plan: dict[str, Any]) -> list[str]:
        """Everything that is not safe is confirmed on its own."""
        named = set(self._resolve(self.options.accept_risk))
        accepted = []
        for item in plan["items"]:
            if item["risk"] == Risk.SAFE.value:
                continue
            title = self.say(f"settings.{item['text']}.title", **item["facts"])
            if item["id"] not in named and not self.ask("cli.accept_risk", title=title):
                raise Aborted
            accepted.append(item["id"])
        return accepted

    def _resolve(self, names: list[str]) -> list[str]:
        known = short_names(self.service.settings())
        return [known[name]["id"] if name in known else name for name in names]

    def _trial(self, seconds: float) -> None:
        """A new refresh rate only stays if somebody can read this question."""
        if self.options.yes:
            self.service.trials.keep()
            return
        print(f"{self.say('review.keep_screen')} [{self.say('cli.yes')}/{self.say('cli.no')}]", file=sys.stderr)
        deadline = time.monotonic() + seconds - 1
        while time.monotonic() < deadline:
            if msvcrt.kbhit():
                if msvcrt.getwch().lower() == self.say("cli.yes"):
                    self.service.trials.keep()
                    return
                break
            time.sleep(TRIAL_PAUSE)
        self.service.trials.give_up()
        print(self.say("history.undone_message"), file=sys.stderr)

    def undo(self) -> None:
        try:
            self.service.undo(self.options.change, self.options.force, self.progress, lambda: False)
        except Conflict as error:
            raise JobFailed("cli.conflict", place=str(error)) from None
        except LookupError:
            raise JobFailed("undo-nothing") from None
        self.clear()
        self.out({"undone": self.options.change}, lambda: [self.say("history.undone_message")])

    def restore_point(self) -> None:
        if self.options.what == "status":
            answer = self.service.restore_state()
        else:
            answer = self.service.restore(self.options.what, self.progress, lambda: False)
            self.clear()
        self.out(answer, lambda: cli_show.restore(self, self.options.what, answer))


def short_names(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Names without device numbers: `nic-energy`, or `startup:3` if there are several."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row["id"].split("@")[0], []).append(row)
    return {
        name if len(group) == 1 else f"{name}:{number}": row
        for name, group in groups.items()
        for number, row in enumerate(group, 1)
    }


# ---------------------------------------------------------------------- arguments


def _numbers(text: str) -> list[int]:
    return [int(part) for part in text.split(",")]


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(
        prog="ruhepuls",
        description=f"{APP_NAME} inspects this PC and changes settings you have reviewed. "
        "Without a command the window opens.",
    )
    main.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print data for scripts")
    common.add_argument("--lang", choices=LANGUAGES, help="language of this call")
    commands = main.add_subparsers(dest="command", metavar="command", required=True)

    def add(name: str, text: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=text, description=text, parents=[common])

    add("status", "version, last check, restart needed")
    add("scan", "read hardware and settings again")
    add("info", "hardware of this PC")
    add("health", "checks with their findings")
    listing = add("list", "suggestions for this PC")
    listing.add_argument("--all", action="store_true", help="also settings that are already fine")
    listing.add_argument("--module", help="only one area, for example power")
    listing.add_argument("--risk", choices=[risk.value for risk in Risk])
    plan = add("plan", "show the exact changes without making them")
    plan.add_argument("ids", nargs="+", metavar="ID")
    apply = add("apply", "make reviewed changes")
    apply.add_argument("ids", nargs="+", metavar="ID")
    apply.add_argument("--yes", action="store_true", help="do not ask for the safe changes")
    apply.add_argument("--accept-risk", nargs="+", default=[], metavar="ID", help="advanced changes you accept")
    apply.add_argument("--restore-point", action="store_true", help="create a restore point first")
    add("history", "changes and their numbers")
    undo = add("undo", "take one change back")
    undo.add_argument("change", type=int, metavar="NUMBER")
    undo.add_argument("--force", action="store_true", help="even if something else has changed the value")
    measure = add("measure", "measure something")
    measure.add_argument("what", choices=MEASUREMENTS)
    measure.add_argument("--seconds", type=int)
    measure.add_argument("--host", help="a server of your own for the network test")
    measure.add_argument("--label", help="a note for later, for example: before")
    results = add("measurements", "earlier measurements and their numbers")
    results.add_argument("what", nargs="?", choices=(*MEASUREMENTS, "frames"))
    compare = add("compare", "compare measurements before and after a change")
    compare.add_argument("--before", type=_numbers, required=True, metavar="1,2,3")
    compare.add_argument("--after", type=_numbers, required=True, metavar="4,5,6")
    point = add("restore-point", "restore points of Windows")
    point.add_argument("what", nargs="?", choices=POINTS, default="status")
    add("driver", "ask the maker for a newer graphics driver")
    notice = add("notice", "read and accept the safety notice")
    notice.add_argument("--accept", action="store_true", help="accept it after reading")
    notice.add_argument("--withdraw", action="store_true", help="take the acceptance back")
    return main


# ---------------------------------------------------------------------- start


PLAIN = {"„": '"', "“": '"', "”": '"', "’": "'", "…": "...", "→": "->", "×": "x", "µ": "u", "–": "-"}


def _plain(error: UnicodeError) -> tuple[str, int]:
    """Old code pages know no typographic quotes. Write the plain sign instead of a question mark."""
    if not isinstance(error, UnicodeEncodeError):
        raise error
    return "".join(PLAIN.get(sign, "?") for sign in error.object[error.start : error.end]), error.end


def _prepare_output() -> None:
    """Text for a pipe is written in the code page the other side expects."""
    codecs.register_error("plain", _plain)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            page = ctypes.windll.kernel32.GetConsoleOutputCP()
            stream.reconfigure(encoding=f"cp{page}" if page else "utf-8", errors="plain")


def _refuse(shell: Shell, code: str, facts: dict[str, Any]) -> int:
    shell.clear()
    key = code if "." in code else f"errors.{code}"
    if shell.options.json:
        print(json.dumps({"error": code, "message": texts.say("en", key, facts)}))
    else:
        print(texts.say(shell.language, key, facts), file=sys.stderr)
    return 1


def main(arguments: list[str], service: Service | None = None) -> int:
    _prepare_output()
    options = parser().parse_args(arguments)
    shell = Shell(options, service or Service())
    try:
        getattr(shell, options.command.replace("-", "_"))()
    except Aborted:
        shell.clear()
        print(shell.say("cli.aborted"), file=sys.stderr)
        return 1
    except ConsentMissing:
        return _refuse(shell, "cli.needs-notice", {})
    except PlanChanged:
        return _refuse(shell, "plan-changed", {})
    except JobFailed as error:
        return _refuse(shell, error.code, error.facts)
    except KeyboardInterrupt:
        shell.clear()
        return 130
    finally:
        _wait_for_trial(shell.service)
    return 0


def _wait_for_trial(service: Service) -> None:
    """Never leave while a refresh rate is still on probation."""
    while service.trials.state() and threading.active_count() > 1:
        time.sleep(TRIAL_PAUSE)
