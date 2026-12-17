"""Shared test tools: a throw-away folder, invented PCs and handlers that only write to a dict."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ruhepuls.catalog import devices, windows  # noqa: E402
from ruhepuls.core import registry  # noqa: E402
from ruhepuls.core.handlers import Handler  # noqa: E402
from ruhepuls.core.model import Advice, Level, Restart, Risk, Setting, Step  # noqa: E402
from ruhepuls.inventory import profile  # noqa: E402

FIXTURES = Path(__file__).with_name("fixtures")


class Folder(unittest.TestCase):
    """Every test gets its own data folder and can never touch the real one."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory(prefix="ruhepuls-test-", ignore_cleanup_errors=True)
        self.addCleanup(holder.cleanup)
        self.root = Path(os.path.realpath(holder.name))
        self.data = self.root / "data"
        self.data.mkdir()
        before = os.environ.get("RUHEPULS_DATA")
        os.environ["RUHEPULS_DATA"] = str(self.data)
        self.addCleanup(self._put_back, before)

    @staticmethod
    def _put_back(before: str | None) -> None:
        if before is None:
            os.environ.pop("RUHEPULS_DATA", None)
        else:
            os.environ["RUHEPULS_DATA"] = before

    def make(self, name: str, size: int = 10) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path


def pc(name: str, **changes: Any) -> dict[str, Any]:
    """Profile of an invented PC from `fixtures/pcs.json`, with changes to the raw readings."""
    machines = json.loads((FIXTURES / "pcs.json").read_text(encoding="utf-8"))
    return profile.build({**machines["common"], **machines[name], **changes})


class FakeRegistry:
    """Answers registry questions from a dict {(root, path, name): state}."""

    def __init__(self, values=None):
        self.values = values or {}

    def read(self, target):
        return self.values.get((target["root"], target["path"], target["name"]), {"absent": True, "key": True})

    def value(self, root, path, name, fallback=None):
        return self.read({"root": root, "path": path, "name": name}).get("data", fallback)

    def __enter__(self):
        self.patches = [
            mock.patch.object(registry, "read", self.read),
            mock.patch.object(registry, "value", self.value),
            mock.patch.object(registry, "values", lambda _root, _path: {}),
            mock.patch.object(registry, "subkeys", lambda _root, _path: []),
            mock.patch.object(windows, "read_mouse", lambda _target: [6, 10, 1]),
            mock.patch.object(devices, "startup_files", lambda _folder: []),
        ]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *_):
        for patch in self.patches:
            patch.stop()


class FakeWorld:
    """Pretends to be Windows: values live in a dict and can be made to fail."""

    def __init__(self, **values: Any) -> None:
        self.values = dict(values)
        self.writes: list[tuple[str, Any]] = []
        self.broken: set[str] = set()
        self.stubborn: set[str] = set()

    def read(self, target: dict[str, Any]) -> Any:
        return self.values.get(target["name"])

    def write(self, target: dict[str, Any], state: Any) -> None:
        name = target["name"]
        self.writes.append((name, state))
        if name in self.broken:
            raise OSError("broken on purpose")
        if name not in self.stubborn:
            self.values[name] = state

    def handlers(self) -> dict[str, Handler]:
        return {
            "fake": Handler(self.read, self.write, lambda _target: False),
            "fake-admin": Handler(self.read, self.write, lambda _target: True),
        }


def setting(name: str, *steps: tuple[str, Any], kind: str = "fake", risk: Risk = Risk.SAFE) -> Setting:
    return Setting(
        id=name,
        text="game-mode",
        module="gaming",
        risk=risk,
        steps=tuple(Step(kind, {"name": target}, value) for target, value in steps),
        advice=Advice(Level.RECOMMENDED, "game-mode-off"),
        restart=Restart.NONE,
    )
