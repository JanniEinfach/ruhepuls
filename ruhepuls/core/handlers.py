"""One handler per kind of step. Undo is always the same: write back the state from before."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import display, power, powershell, registry

State = Any
Target = dict[str, Any]


@dataclass(frozen=True)
class Handler:
    read: Callable[[Target], State]
    write: Callable[[Target, State], None]
    admin: Callable[[Target], bool]
    same: Callable[[State, State], bool] = lambda first, second: first == second


def _device(action: str, target: Target, state: State = None) -> State:
    """Network cards and device power switches are only reachable through PowerShell cmdlets."""
    order = {"action": action, "id": target.get("id", ""), "name": target.get("name", "")}
    if state is not None:
        order["value"] = str(state)
    answer = powershell.devices.ask(order)
    if answer.get("error"):
        raise OSError(answer["error"])
    return answer.get("value")


HANDLERS: dict[str, Handler] = {
    "registry": Handler(registry.read, registry.write, lambda target: target["root"] != "HKCU", registry.same),
    "power-scheme": Handler(
        lambda _target: power.active(), lambda _target, state: power.activate(state), lambda _target: False
    ),
    "power-value": Handler(power.read_value, power.write_value, lambda _target: False),
    "refresh-rate": Handler(display.read_rate, display.write_rate, lambda _target: False),
    "mouse": Handler(display.read_mouse, display.write_mouse, lambda _target: False),
    "nic": Handler(
        lambda target: _device("nic-get", target),
        lambda target, state: _device("nic-set", target, state),
        lambda _target: True,
    ),
    "tcp-window": Handler(
        lambda target: _device("tcp-get", target),
        lambda target, state: _device("tcp-set", target, state),
        lambda _target: True,
    ),
    "device-power": Handler(
        lambda target: _device("power-get", target),
        lambda target, state: _device("power-set", target, state),
        lambda _target: True,
    ),
}


def label(kind: str, target: Target) -> str:
    """Technical name of the place that changes, shown in the review and in the history."""
    match kind:
        case "registry":
            return f"{target['root']}\\{target['path']}\\{target['name']}"
        case "power-value":
            return f"powercfg {target['scheme']} {target['group']} {target['setting']} (AC)"
        case "power-scheme":
            return "powercfg /setactive"
        case "refresh-rate":
            return target["display"]
        case "mouse":
            return "SystemParametersInfo SPI_SETMOUSE"
        case "nic":
            return f"{target.get('label', target['id'])}: {target['name']}"
        case "tcp-window":
            return "netsh interface tcp set global autotuninglevel"
        case "device-power":
            return f"{target.get('label', target['id'])}: MSPower_DeviceEnable"
    return kind


def show(kind: str, state: State) -> str:
    """A state in the short form people can compare."""
    if kind == "registry":
        if state.get("absent"):
            return "—"
        return f"0x{state['data']:X} ({state['data']})" if isinstance(state["data"], int) else str(state["data"])
    if kind == "power-scheme":
        return power.schemes().get(state, state)
    if kind == "refresh-rate":
        return f"{state} Hz"
    if kind == "mouse":
        return " / ".join(str(part) for part in state)
    return str(state)
