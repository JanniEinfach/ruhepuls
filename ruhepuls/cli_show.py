"""Turns data into lines for the console. Uses the same texts as the window."""

from __future__ import annotations

import textwrap
from datetime import datetime
from typing import TYPE_CHECKING, Any

from . import APP_NAME, VERSION, texts

if TYPE_CHECKING:
    from .cli import Shell

WIDTH = 96
SIGNS = {"good": "+", "attention": "!", "problem": "X", "unknown": "?"}
MARKS = {"applied": "+", "failed": "X", "undone": "<"}
Lines = list[str]


def wrap(text: str, indent: int) -> Lines:
    return textwrap.wrap(text, WIDTH, initial_indent=" " * indent, subsequent_indent=" " * indent) or [""]


def moment(when: float | str) -> str:
    """Local time of seconds since 1970 or of an ISO text."""
    local = datetime.fromisoformat(when) if isinstance(when, str) else datetime.fromtimestamp(when)
    return local.astimezone().strftime("%Y-%m-%d %H:%M")


def title(shell: Shell, row: dict[str, Any]) -> str:
    return shell.say(f"settings.{row['text']}.title", **row["facts"])


def _pairs(rows: list[tuple[str, Any]], shell: Shell) -> Lines:
    wide = max(len(name) for name, _ in rows) + 2
    return [f"{name:<{wide}}{shell.say('ui.unknown') if value in (None, '') else value}" for name, value in rows]


# ---------------------------------------------------------------------- reading


def status(shell: Shell, data: dict[str, Any]) -> Lines:
    say = shell.say
    restore = data["restore_points"]
    ready = restore["enabled"] and not restore["blocked"] and restore["services_ready"]
    consent = data["consent"]
    waiting = data["waiting_for_restart"]
    return [
        f"{APP_NAME} {VERSION}",
        say("overview.scanned", when=moment(data["scanned"])) if data["scanned"] else say("overview.never"),
        say("notice.accepted", **consent) if consent["accepted"] else say("notice.missing"),
        say("overview.restore_on" if ready else "overview.restore_off"),
        *([say("top.reboot_text", count=waiting)] if waiting else []),
    ]


def info(shell: Shell, profile: dict[str, Any]) -> Lines:
    say = shell.say
    size = texts.FORMATS["size"]
    cpu, ram, system, board = (profile.get(name) or {} for name in ("cpu", "ram", "os", "board"))
    memory = (
        f"{size(ram['bytes'], shell.language)} {ram.get('type') or ''} {ram.get('running') or ''}".strip()
        if ram
        else None
    )
    rows = [
        (say("hardware.processor"), cpu.get("name")),
        *((say("hardware.graphics"), f"{gpu['name']} ({gpu['driver_shown']})") for gpu in profile.get("gpus") or []),
        (say("hardware.memory"), memory),
        (say("hardware.board"), f"{board.get('maker') or ''} {board.get('model') or ''}".strip()),
        (say("hardware.windows"), f"{system.get('caption') or ''} {system.get('release') or ''}".strip()),
        *(
            (say("hardware.screens"), f"{screen['name']}: {say('hardware.screen_value', **screen)}")
            for screen in profile.get("screens") or []
        ),
        *(
            (say("hardware.disks"), f"{disk['name']}, {size(disk['bytes'], shell.language)}")
            for disk in profile.get("disks") or []
        ),
        *((say("hardware.network"), f"{card['name']}: {card['model']}") for card in profile.get("adapters") or []),
        (say("hardware.plan"), (profile.get("power") or {}).get("plan_name")),
    ]
    return _pairs(rows, shell)


def health(shell: Shell, rows: list[dict[str, Any]]) -> Lines:
    lines: Lines = []
    for row in rows:
        key = f"health.{row['reason']}"
        lines.append(f"[{SIGNS[row['state']]}] {shell.say(f'{key}.title', **row['facts'])}")
        if row["state"] != "good":
            lines += wrap(shell.say(f"{key}.text", **row["facts"]), 4)
    return lines


def suggestions(shell: Shell, rows: list[dict[str, Any]]) -> Lines:
    if not rows:
        return [shell.say("overview.suggestions_none")]
    lines: Lines = []
    for level in ("recommended", "optional", "ok", "unsupported"):
        group = [row for row in rows if row["level"] == level]
        if group:
            lines += ["", shell.say(f"level.{level}")]
        for row in group:
            marks = [shell.say(f"risk.{row['risk']}")]
            marks += [shell.say("optimize.needs_admin")] if row["admin"] else []
            marks += [shell.say(f"restart.{row['restart']}")] if row["restart"] != "none" else []
            lines += [f"  {row['short']}", f"      {title(shell, row)} ({', '.join(marks)})"]
            why = shell.say(f"advice.{row['reason']}", **row["reason_facts"]) if row["reason"] else ""
            lines += wrap(why, 6) if why else []
    return lines[1:]


def history(shell: Shell, rows: list[dict[str, Any]]) -> Lines:
    if not rows:
        return [shell.say("history.none")]
    lines: Lines = []
    for row in rows:
        state = shell.say(f"history.{row['status']}")
        lines.append(
            f"{row['id']:>4}  {moment(row['at'])}  [{MARKS.get(row['status'], ' ')}] {title(shell, row)} ({state})"
        )
        lines += [f"        {step['label']}: {step['before']} -> {step['after']}" for step in row["steps"]]
    return lines


def driver(shell: Shell, answer: dict[str, Any]) -> Lines:
    state = answer["state"]
    facts = {**(answer.get("game") or {}), "vendor": str(answer["vendor"]).upper()}
    lines = [shell.say(f"graphics.{state}", **facts)]
    page = (answer.get("game") or {}).get("page") or answer.get("page")
    return [*lines, page] if page and state != "current" else lines


# ---------------------------------------------------------------------- measurements


def _reading(shell: Shell, kind: str, result: dict[str, Any]) -> Lines:
    say, number, micro = shell.say, texts.FORMATS["number"], texts.FORMATS["micro"]
    language = shell.language

    def ms(value: float | None) -> str:
        return say("ui.unknown") if value is None else f"{number(value, language)} ms"

    if kind == "pulse":
        return [
            f"{say('overview.longest')}: {micro(result['longest_us'], language)}",
            f"{say('overview.lost')}: {number(result['lost_percent'], language)} %",
        ]
    if kind == "network":
        return [
            f"{say(f'network.{row["kind"]}', address=row['address'])}: {ms(row['median_ms'])}"
            f" ({say('network.jitter')} {ms(row['jitter_ms'])}, {say('network.loss')} {number(row['loss_percent'], language)} %)"
            for row in result["targets"]
        ]
    if kind == "load":
        return [f"{say(f'network.{name}')}: {ms(result[name]['median_ms'])}" for name in ("calm", "download", "upload")]
    if kind == "trace":
        return [
            f"{row['file']:<28}{number(row['percent_of_core'] or 0, language):>6} %  {micro(row['longest_us'], language):>9}"
            f"  {row.get('about', '')}"
            for row in result["drivers"][:12]
        ]
    if kind == "boot":
        return [f"{moment(start['at'])}  {number(start['main_ms'] / 1000, language)} s" for start in result["starts"]]
    return [f"{result.get('program') or ''} {say('measure.frames_fps', value=result['average_fps'])}".strip()]


def measurement(shell: Shell, answer: dict[str, Any]) -> Lines:
    return [*_reading(shell, answer["kind"], answer["result"]), f"#{answer['id']}"]


def measurements(shell: Shell, rows: list[dict[str, Any]]) -> Lines:
    if not rows:
        return [shell.say("ui.not_measured")]
    lines: Lines = []
    for row in rows:
        first = next(iter(_reading(shell, row["kind"], row["result"])), "")
        lines.append(f"{row['id']:>4}  {moment(row['at'])}  {row['kind']:<8} {first}  {row['label']}".rstrip())
    return lines


def comparison(shell: Shell, answer: dict[str, Any]) -> Lines:
    lines = [] if answer["same_conditions"] else [shell.say("measure.conditions")]
    for row in answer["rows"]:
        lines.append(f"{shell.say(f'measure.name.{row["name"]}')}: {row['before']} -> {row['after']}")
        lines += wrap(shell.say(f"measure.{row['verdict']}"), 4)
    return lines


# ---------------------------------------------------------------------- notice and changes


def notice(shell: Shell) -> Lines:
    lines = [shell.say("notice.title"), "", *wrap(shell.say("notice.intro"), 0), ""]
    for point in texts.find(shell.language, "notice.points"):
        first, *rest = wrap(point, 4)
        lines += [f"  - {first.strip()}", *rest]
    return [*lines, "", *wrap(shell.say("notice.responsibility"), 0)]


def plan(shell: Shell, plan: dict[str, Any]) -> Lines:
    if not plan["items"]:
        return [shell.say("review.nothing")]
    lines = [shell.say("review.title", count=len(plan["items"])), ""]
    for item in plan["items"]:
        marks = f"{shell.say(f'risk.{item["risk"]}')}, {shell.say(f'restart.{item["restart"]}')}"
        lines.append(f"{title(shell, item)} ({marks})")
        lines += wrap(
            f"{shell.say('optimize.trade')}: {shell.say(f'settings.{item["text"]}.trade', **item['facts'])}", 4
        )
        lines += [f"    {step['label']}: {step['before']} -> {step['after']}" for step in item["steps"]]
        lines.append("")
    return lines


def outcome(shell: Shell, answer: dict[str, Any]) -> Lines:
    lines: Lines = []
    for result in answer["results"]:
        fine = result["status"] == "applied"
        text = shell.say(f"restart.{result['restart']}") if fine else result["error"]
        lines.append(f"[{MARKS[result['status']]}] #{result['change']} {title(shell, result)}: {text}")
    return lines


def restore(shell: Shell, what: str, answer: dict[str, Any]) -> Lines:
    if what == "list":
        points = answer.get("points") or []
        points = points if isinstance(points, list) else [points]
        rows = [f"{point['number']:>5}  {moment(point['at'])}  {point['label']}" for point in points]
        return rows or [shell.say("history.list_none")]
    if what == "status":
        ready = answer["enabled"] and not answer["blocked"] and answer["services_ready"]
        return [shell.say("overview.restore_on" if ready else "overview.restore_off")]
    return [shell.say("history.created" if what == "create" else "history.enabled")]
