"""The window with an invented PC and an invented Windows. Nothing real is read or changed.

    python tests/demo.py                        a gaming PC
    python tests/demo.py --machine office_laptop

For the browser tests and for everybody who works on the window. The invented data exists only
here, the program itself contains none.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import FIXTURES, FakeRegistry

from ruhepuls import server
from ruhepuls.catalog import defaults, devices
from ruhepuls.core import elevate, power, store
from ruhepuls.core.handlers import HANDLERS, Handler
from ruhepuls.inventory import collect
from ruhepuls.service import Service

MACHINES = ("amd_gamer", "intel_hybrid", "two_die_x3d", "office_laptop", "virtual_machine", "nothing")
LEFT_BEHIND = {"SystemResponsiveness": 0, "FeatureSettingsOverride": 3, "TdrDelay": 60}
PROGRAMS = {"Example Chat": True, "Example Launcher": False}


class DemoWindows(FakeRegistry):
    """A Windows that lives in two dictionaries."""

    def __init__(self, facts: dict[str, Any]) -> None:
        spots = {
            (value["root"], value["path"], value["name"]): {"type": "dword", "data": LEFT_BEHIND[value["name"]]}
            for entry in defaults.entries()
            for value in entry.get("values", [])
            if value["name"] in LEFT_BEHIND
        }
        super().__init__(spots)
        self.facts = facts
        self.other: dict[str, Any] = {}

    def __enter__(self) -> DemoWindows:
        super().__enter__()
        commands = {name: f"C:\\Example\\{name}.exe" for name in PROGRAMS}
        more = mock.patch.object(
            devices.registry, "values", lambda root, path: commands if (root, path) == ("HKCU", devices.RUN) else {}
        )
        more.start()
        self.patches.append(more)
        for name, on in PROGRAMS.items():
            self.values[("HKCU", f"{devices.APPROVED}\\Run", name)] = {
                "type": "binary",
                "data": devices.ON if on else devices.OFF,
            }
        return self

    def start_value(self, kind: str, target: dict[str, Any]) -> Any:
        if kind == "refresh-rate":
            return next(screen["hz"] for screen in self.facts["screens"] if screen["id"] == target["display"])
        if kind == "nic":
            props = (prop for card in self.facts["adapters"] for prop in card["props"] if prop["key"] == target["name"])
            return next(props)["value"]
        return {"mouse": [6, 10, 1], "power-scheme": power.BALANCED, "power-value": 1, "tcp-window": "Normal"}.get(
            kind, "True"
        )

    def get(self, kind: str, target: dict[str, Any]) -> Any:
        if kind == "registry":
            return self.read(target)
        return self.other.get(json.dumps([kind, target], sort_keys=True), self.start_value(kind, target))

    def put(self, kind: str, target: dict[str, Any], state: Any) -> None:
        if kind == "registry":
            self.values[(target["root"], target["path"], target["name"])] = state
            return
        self.other[json.dumps([kind, target], sort_keys=True)] = state
        if kind == "refresh-rate":
            for screen in self.facts["screens"]:
                if screen["id"] == target["display"]:
                    screen["hz"] = state

    def handlers(self) -> dict[str, Handler]:
        return {
            kind: Handler(partial(self.get, kind), partial(self.put, kind), real.admin, real.same)
            for kind, real in HANDLERS.items()
        }


def helper(service: Service, order: dict[str, Any]) -> dict[str, Any]:
    """Stands in for the helper with administrator rights."""
    time.sleep(0.2)
    if order["action"] == "apply":
        items = service.engine.plan([entry for entry in service.catalogue() if entry.id in order["ids"]])["items"]
        point = {"number": 7, "label": "Ruhepuls", "at": "2026-12-01T08:00:00Z"} if order["restore_point"] else None
        return {"restore_point": point, "results": service.engine.perform(items)}
    if order["action"] == "undo":
        return service.engine.revert(order["steps"], order["force"])
    return {"error": "denied"}


def pulse() -> dict[str, Any]:
    """A measurement with the shape of a real one."""
    curve = [round(90 + 40 * math.sin(index / 3) ** 2 + (700 if index % 97 == 50 else 0), 1) for index in range(400)]
    levels = [{"us": us, "per_minute": round(60000 / us, 1)} for us in (25, 50, 100, 250, 500, 1000, 2000)]
    return {
        "seconds": 20.0,
        "longest_us": max(curve),
        "p99_us": 150.0,
        "lost_percent": 1.9,
        "levels": levels,
        "curve": curve,
        "bucket_ms": 50,
        "core": 0,
    }


def serve(data: Path, machine: str, port: int = 0) -> tuple[server.Server, DemoWindows]:
    """A server whose Windows is invented. Call it inside `with world`."""
    machines = json.loads((FIXTURES / "pcs.json").read_text(encoding="utf-8"))
    facts = {**machines["common"], **machines[machine], "at": time.time()}
    world = DemoWindows(facts)
    running = server.Server(port, data)
    service = running.service
    service.engine.handlers = world.handlers()
    service.engine.elevate = partial(helper, service)
    service.facts = lambda: world.facts  # type: ignore[method-assign]
    service.stale = lambda: False  # type: ignore[method-assign]
    store.save(data / "inventory.json", facts)
    for kind in ("pulse",):
        service.history.add_measurement(kind, "", {}, pulse())
    for target, value in (
        ((collect, "refresh"), lambda _data, report: report(1.0, "scan")),
        ((collect, "refresh_after"), lambda _data, _kinds: None),
        ((elevate, "run"), lambda order, *_: helper(service, order)),
        ((elevate, "is_admin"), lambda: False),
        ((service.storage, "measure_brooms"), lambda *_: None),
    ):
        mock.patch.object(*target, value).start()
    return running, world


def main() -> None:
    options = argparse.ArgumentParser(description="The window with an invented PC.")
    options.add_argument("--machine", choices=MACHINES, default="amd_gamer")
    options.add_argument("--port", type=int, default=0)
    chosen = options.parse_args()
    with tempfile.TemporaryDirectory(prefix="ruhepuls-demo-", ignore_cleanup_errors=True) as folder:
        running, world = serve(Path(folder), chosen.machine, chosen.port)
        with world:
            print(running.address, folder, flush=True)
            running.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
