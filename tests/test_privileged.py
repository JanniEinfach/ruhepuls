"""The helper with administrator rights: does only what it may, in the right order."""

import unittest
from unittest import mock

from helpers import FakeWorld, Folder, setting

from ruhepuls import catalog, privileged
from ruhepuls.core.consent import Consent
from ruhepuls.core.engine import Engine, fingerprint
from ruhepuls.core.history import History
from ruhepuls.inventory import native
from ruhepuls.measure import drivertrace, frames


def quiet(_part, _note):
    """A report nobody reads."""


class Helper(Folder):
    def setUp(self):
        super().setUp()
        self.world = FakeWorld(a=1)
        self.consent = Consent(self.data)
        self.consent.accept(1, "en")
        engine = Engine(History(self.data / "history.db"), self.consent, lambda _order: {}, self.world.handlers())
        self.plan = engine.plan([setting("deep", ("a", 2), kind="fake-admin")])
        self.calls = []
        for target, value in (
            ((privileged, "_engine"), lambda _data: engine),
            ((privileged, "settings_for"), lambda _data, _goal, _ids: [setting("deep", ("a", 2), kind="fake-admin")]),
            ((catalog, "allowed"), lambda kind, _target: kind == "fake-admin"),
            ((privileged.powershell, "run"), self.script),
        ):
            patcher = mock.patch.object(*target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.answer = {"point": {"number": 5}}

    def script(self, name, arguments=None, timeout=0):
        self.calls.append((name, arguments, dict(self.world.values)))
        return self.answer

    def send(self, **order):
        return privileged.execute(order, self.data, quiet, lambda: False)

    def apply(self, **changes):
        order = {"action": "apply", "goal": "quiet", "ids": ["deep"], "fingerprint": fingerprint(self.plan["items"])}
        return self.send(**{**order, **changes})


class ApplyTest(Helper):
    def test_restore_point_comes_before_the_change(self):
        answer = self.apply(restore_point=True)
        self.assertEqual([result["status"] for result in answer["results"]], ["applied"])
        self.assertEqual(answer["restore_point"], {"number": 5})
        ((name, arguments, values),) = self.calls
        self.assertEqual((name, arguments["Action"], values), ("restore.ps1", "create", {"a": 1}))
        self.assertEqual(self.world.values, {"a": 2})

    def test_without_a_restore_point_nothing_changes(self):
        self.answer = {"error": "protection is off"}
        answer = self.apply(restore_point=True)
        self.assertEqual((answer["error"], answer["detail"]), ("restore-point-failed", "protection is off"))
        self.assertEqual(self.world.writes, [])

    def test_other_plans_are_refused(self):
        self.assertEqual(self.apply(fingerprint="other")["error"], "plan-changed")
        with mock.patch.object(catalog, "allowed", return_value=False):
            self.assertEqual(self.apply()["error"], "not-allowed")
        self.consent.withdraw()
        with self.assertRaises(PermissionError):
            self.apply()
        self.assertEqual(self.world.writes, [])

    def test_undo_only_touches_permitted_places(self):
        step = {"kind": "fake-admin", "target": {"name": "a"}, "before": 0, "after": 1}
        with mock.patch.dict(privileged.handlers.HANDLERS, self.world.handlers()):
            self.assertEqual(self.send(action="undo", steps=[step], force=False), {})
            self.assertEqual(self.world.values, {"a": 0})
            self.assertEqual(self.send(action="undo", steps=[{**step, "kind": "fake"}]), {"error": "not-allowed"})
        self.assertEqual(self.send(action="undo", steps=[{**step, "kind": "unheard"}]), {"error": "not-allowed"})


class OtherOrdersTest(Helper):
    def test_restore_orders(self):
        self.assertEqual(self.send(action="restore", what="delete"), {"error": "unknown-action"})
        self.send(action="restore", what="list")
        self.assertEqual(self.calls[0][:2], ("restore.ps1", {"Action": "list"}))

    def test_measuring_times_are_limited(self):
        with mock.patch.object(drivertrace, "run", return_value={}) as trace:
            for wish, real in ((1, 5), (15, 15), (9999, 120)):
                self.send(action="trace", seconds=wish)
                self.assertEqual(trace.call_args.args[3], real)
        with mock.patch.object(frames, "record", return_value="csv") as record:
            self.assertEqual(self.send(action="frames", process="game.exe", seconds=9999), {"csv": "csv"})
            self.assertEqual(record.call_args.args[2], 600)
        with mock.patch.object(frames, "record", side_effect=frames.FrameError("process-name")):
            self.assertEqual(self.send(action="frames", process="x"), {"error": "process-name"})

    def test_measuring_tool_runs_from_a_protected_place(self):
        seen = []

        def start(command, **_options):
            seen.append(command)

        with (
            mock.patch.object(frames, "PROGRAM_FILES", str(self.root)),
            mock.patch.object(frames, "checksum", return_value=True),
            mock.patch.object(frames.subprocess, "run", side_effect=start),
        ):
            path = frames.tool(self.data)
            path.parent.mkdir(parents=True)
            path.write_bytes(b"tool")
            self.assertEqual(frames.record(self.data, "game.exe", 10), "")
        self.assertTrue(seen[0][0].startswith(str(self.root)))
        self.assertEqual([entry.name for entry in self.root.iterdir()], ["data"])  # the copy is gone again
        with self.assertRaises(frames.FrameError):
            frames.record(self.data, "..\\evil.exe", 10)

    def test_the_rest(self):
        self.send(action="boot")
        self.assertEqual(self.calls[-1][0], "boot.ps1")
        self.assertEqual(self.send(action="storage", item="nothing"), {"error": "not-allowed"})
        self.assertEqual(self.send(action="maintain", what="format"), {"error": "unknown-action"})


class CatalogueTest(Folder):
    def test_without_readings_there_is_nothing_to_change(self):
        self.assertEqual(privileged.settings_for(self.data, "quiet", ["game-mode"]), [])


class NativeTest(unittest.TestCase):
    """Reads the PC the tests run on. Only the shape is checked, because every PC is different."""

    def test_shapes(self):
        self.assertTrue(all(entry["cores"] > 0 for entry in native.core_classes()))
        self.assertIsInstance(native.microcode(), int | None)
        self.assertGreater(native.boot_time(), 1.7e9)
        for card in native.gpu_scheduling():
            self.assertIsInstance(card["supported"], bool)
        for card in native.nvidia():
            self.assertIn("name", card)
        for screen in native.screens():
            self.assertGreaterEqual(screen["max_hz"], screen["hz"])
        power = native.power_state()
        self.assertIn(power["plan"], power["plans"])

    def test_edid_of_an_unknown_screen(self):
        self.assertEqual(native.edid_range("nothing"), {})
        self.assertEqual(native.edid_range("\\\\?\\DISPLAY#NONE#1&2&0&UID0#{x}"), {})


if __name__ == "__main__":
    unittest.main()
