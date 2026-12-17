"""The change engine: review, apply, verify, roll back, undo. And the real tools it uses."""

import contextlib
import hashlib
import subprocess
import sys
import unittest
import uuid
from unittest import mock

from helpers import ROOT, FakeWorld, Folder, setting

from ruhepuls import catalog, privileged
from ruhepuls.core import display, elevate, power, powershell, registry, store
from ruhepuls.core.consent import NOTICE_VERSION, Consent, ConsentMissing
from ruhepuls.core.engine import Conflict, Engine, PlanChanged, fingerprint
from ruhepuls.core.handlers import HANDLERS, label, show
from ruhepuls.core.history import History

SANDBOX = r"Software\Ruhepuls-Test"


class EngineTest(Folder):
    def setUp(self):
        super().setUp()
        self.world = FakeWorld(a=1, b=1, c=1)
        self.consent = Consent(self.data)
        self.consent.accept(NOTICE_VERSION, "en")
        self.history = History(self.data / "history.db")
        self.orders = []
        self.engine = Engine(self.history, self.consent, self.helper, self.world.handlers())

    def helper(self, order):
        """Plays the elevated helper."""
        self.orders.append(order)
        if order["action"] == "undo":
            return self.engine.revert(order["steps"], order["force"])
        items = self.engine.plan(self.offered)["items"]
        wanted = [item for item in items if item["id"] in order["ids"]]
        self.assertEqual(fingerprint(wanted), order["fingerprint"])
        return {"restore_point": {"number": 7}, "results": self.engine.perform(wanted)}

    def apply(self, *settings, restore_point=False):
        self.offered = list(settings)
        plan = self.engine.plan(settings)
        return self.engine.apply(self.offered, plan["fingerprint"], restore_point, {"goal": "everyday"})

    def test_plan_shows_only_real_changes_and_writes_nothing(self):
        plan = self.engine.plan([setting("one", ("a", 1), ("b", 2)), setting("done", ("c", 1))])
        (item,) = plan["items"]
        self.assertEqual([(step["before"], step["after"]) for step in item["steps"]], [(1, 2)])
        self.assertEqual(self.world.writes, [])

    def test_apply_and_undo(self):
        (result,) = self.apply(setting("one", ("a", 2), ("b", 3)))["results"]
        self.assertEqual((result["status"], self.world.values["a"], self.world.values["b"]), ("applied", 2, 3))
        (change,) = self.history.changes()
        self.assertEqual(self.engine.undo(change["id"], {})["status"], "undone")
        self.assertEqual((self.world.values["a"], self.world.values["b"]), (1, 1))
        self.assertEqual(self.history.change(change["id"])["status"], "undone")
        with self.assertRaises(LookupError):
            self.engine.undo(change["id"], {})

    def test_a_failing_step_puts_the_earlier_ones_back(self):
        for trouble in ("broken", "stubborn"):
            with self.subTest(trouble=trouble):
                setattr(self.world, trouble, {"b"})
                (result,) = self.apply(setting("one", ("a", 5), ("b", 5)))["results"]
                self.assertEqual((result["status"], self.world.values["a"]), ("failed", 1))
                self.assertTrue(result["error"])
                setattr(self.world, trouble, set())

    def test_one_failure_does_not_stop_the_others(self):
        self.world.broken = {"a"}
        results = self.apply(setting("bad", ("a", 5)), setting("good", ("c", 5)))["results"]
        self.assertEqual({row["id"]: row["status"] for row in results}, {"bad": "failed", "good": "applied"})

    def test_nothing_without_consent(self):
        self.consent.withdraw()
        with self.assertRaises(ConsentMissing):
            self.apply(setting("one", ("a", 2)))
        self.assertEqual(self.world.writes, [])

    def test_changed_pc_invalidates_the_review(self):
        wanted = [setting("one", ("a", 2))]
        seen = self.engine.plan(wanted)["fingerprint"]
        self.world.values["a"] = 9
        with self.assertRaises(PlanChanged):
            self.engine.apply(wanted, seen, False, {})
        self.assertEqual(self.world.values["a"], 9)

    def test_undo_notices_foreign_changes(self):
        self.apply(setting("one", ("a", 2)))
        self.world.values["a"] = 3
        (change,) = self.history.changes()
        with self.assertRaises(Conflict):
            self.engine.undo(change["id"], {})
        self.assertEqual(self.world.values["a"], 3)
        self.engine.undo(change["id"], {}, force=True)
        self.assertEqual(self.world.values["a"], 1)

    def test_only_admin_settings_go_to_the_helper(self):
        outcome = self.apply(
            setting("user", ("a", 2)), setting("admin", ("b", 2), kind="fake-admin"), restore_point=True
        )
        self.assertEqual([order["ids"] for order in self.orders], [["admin"]])
        self.assertEqual(outcome["restore_point"], {"number": 7})
        self.assertEqual({row["id"] for row in outcome["results"]}, {"user", "admin"})
        self.assertEqual({row["restore_point"]["number"] for row in self.history.changes()}, {7})

    def test_failed_restore_point_stops_everything(self):
        self.engine.elevate = lambda _order: {"error": "restore-point-failed"}
        outcome = self.apply(
            setting("user", ("a", 2)), setting("admin", ("b", 2), kind="fake-admin"), restore_point=True
        )
        self.assertEqual((outcome["error"], outcome["results"]), ("restore-point-failed", []))
        self.assertEqual((self.world.writes, self.history.changes()), ([], []))

    def test_reboot_list(self):
        self.apply(setting("one", ("a", 2)))
        self.assertEqual(self.history.waiting_for_reboot(0), [])


class ConsentTest(Folder):
    def test_new_version_asks_again(self):
        consent = Consent(self.data)
        self.assertFalse(consent.state()["accepted"])
        with self.assertRaises(ConsentMissing):
            consent.accept(NOTICE_VERSION + 1, "en")
        self.assertTrue(consent.accept(NOTICE_VERSION, "de")["accepted"])
        with mock.patch("ruhepuls.core.consent.NOTICE_VERSION", NOTICE_VERSION + 1):
            self.assertFalse(Consent(self.data).state()["accepted"])

    def test_damaged_file_counts_as_not_accepted(self):
        (self.data / "consent.json").write_text("{broken")
        self.assertFalse(Consent(self.data).state()["accepted"])


class RegistryTest(unittest.TestCase):
    """Real registry, but only below our own test key."""

    def setUp(self):
        self.path = f"{SANDBOX}\\{uuid.uuid4().hex}"
        self.addCleanup(self.clean)

    def clean(self):
        import winreg

        for path in (self.path, SANDBOX):
            with contextlib.suppress(OSError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)

    def spot(self, name):
        return {"root": "HKCU", "path": self.path, "name": name}

    def test_every_type_survives_a_round_trip(self):
        for kind, data in (
            ("dword", 7),
            ("qword", 2**40),
            ("string", "text"),
            ("expand", "%TEMP%"),
            ("multi", ["a", "b"]),
            ("binary", "00ff10"),
        ):
            with self.subTest(kind=kind):
                state = {"type": kind, "data": data}
                registry.write(self.spot(kind), state)
                self.assertEqual(registry.read(self.spot(kind)), state)

    def test_undo_removes_what_was_not_there(self):
        before = registry.read(self.spot("new"))
        self.assertEqual(before, {"absent": True, "key": False})
        registry.write(self.spot("new"), registry.dword(1))
        registry.write(self.spot("new"), before)
        self.assertEqual(registry.read(self.spot("new")), before)
        registry.write(self.spot("stays"), registry.dword(1))
        registry.write(self.spot("new"), registry.dword(1))
        registry.write(self.spot("new"), {"absent": True, "key": True})
        self.assertEqual(registry.value("HKCU", self.path, "stays"), 1)

    def test_listing_and_comparison(self):
        registry.write(self.spot("x"), registry.dword(3))
        self.assertEqual(registry.values("HKCU", self.path), {"x": 3})
        self.assertIn(self.path.rsplit("\\", 1)[-1], registry.subkeys("HKCU", SANDBOX))
        self.assertTrue(registry.same({"absent": True, "key": True}, {"absent": True, "key": False}))
        self.assertFalse(registry.same({"absent": True}, registry.dword(0)))
        self.assertEqual(registry.value("HKCU", "Software\\does\\not\\exist", "x", "fallback"), "fallback")


class PowerTest(unittest.TestCase):
    """Real power plans, but only a copy that is never active."""

    def test_value_round_trip_on_a_copied_plan(self):
        active = power.active()
        self.assertIn(active, power.schemes())
        copy = power.duplicate(power.BALANCED if power.BALANCED in power.schemes() else active)
        try:
            group, name = power.USB_SUSPEND
            target = {"scheme": copy, "group": group, "setting": name}
            before = power.read_value(target)
            handler = HANDLERS["power-value"]
            handler.write(target, 1 - before)
            self.assertEqual(handler.read(target), 1 - before)
            handler.write(target, before)
            self.assertEqual(handler.read(target), before)
        finally:
            power.delete(copy)
        self.assertEqual(power.active(), active)
        self.assertNotIn(copy, power.schemes())


class DisplayTest(unittest.TestCase):
    def test_reading_changes_nothing(self):
        for screen in display.monitors():
            self.assertGreaterEqual(screen["max_hz"], screen["hz"])
            self.assertEqual(display.read_rate({"display": screen["id"]}), screen["hz"])
        self.assertEqual(len(display.read_mouse({})), 3)

    def test_unknown_screen(self):
        with self.assertRaises(OSError):
            display.read_rate({"display": "\\\\.\\NOPE"})


class HelperTest(Folder):
    def test_unknown_orders_and_places_are_refused(self):
        go = lambda order: privileged.execute(order, self.data, lambda *_: None, lambda: False)  # noqa: E731
        self.assertEqual(go({"action": "format-c"}), {"error": "unknown-action"})
        evil = {"kind": "registry", "target": {"root": "HKLM", "path": r"SOFTWARE\Evil", "name": "Run"}}
        self.assertEqual(go({"action": "undo", "steps": [evil]}), {"error": "not-allowed"})
        self.assertEqual(go({"action": "restore", "what": "x"}), {"error": "unknown-action"})
        self.assertEqual(go({"action": "maintain", "what": "x"}), {"error": "unknown-action"})
        self.assertEqual(go({"action": "storage", "item": "temp"}), {"error": "not-allowed"})

    def test_allowed_places(self):
        run = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
        for target, expected in (
            ({"root": "HKLM", "path": catalog.windows.GRAPHICS, "name": "HwSchMode"}, True),
            ({"root": "HKLM", "path": run, "name": "Any program"}, True),
            ({"root": "HKLM", "path": run + r"\..\x", "name": "y"}, False),
            ({"root": "HKCU", "path": run, "name": "x"}, False),
        ):
            with self.subTest(target=target):
                self.assertEqual(catalog.allowed("registry", target), expected)
        self.assertFalse(catalog.allowed("format", {}))

    def test_apply_needs_consent_even_in_the_helper(self):
        with self.assertRaises(ConsentMissing):
            privileged.execute(
                {"action": "apply", "ids": [], "goal": "everyday", "fingerprint": ""},
                self.data,
                lambda *_: None,
                lambda: False,
            )

    def test_files_between_program_and_helper(self):
        with self.assertRaises(ValueError):
            elevate.Job(self.data, "../x")
        self.assertEqual(elevate.helper_main("../x", "", str(self.data)), 2)
        (self.data / "jobs").mkdir()
        name = "a" * 32
        job = elevate.Job(self.data / "jobs", name)
        store.save(job.order, {"action": "nothing"})
        digest = hashlib.sha256(job.order.read_bytes()).hexdigest()
        self.assertEqual(elevate.helper_main(name, digest, str(self.data)), 0)
        self.assertEqual(store.load(job.answer), {"error": "unknown-action"})
        store.save(job.order, {"action": "undo", "steps": []})  # swapped after the user has agreed
        self.assertEqual(elevate.helper_main(name, digest, str(self.data)), 0)
        self.assertEqual(store.load(job.answer), {"error": "order-changed"})
        store.save(job.answer, {})
        self.assertEqual(job.result(), {})  # an undo without problems has nothing to report
        job.clean()
        self.assertEqual(job.result(), {"error": "no-answer"})
        self.assertEqual(list((self.data / "jobs").iterdir()), [])

    def test_helper_as_a_process_of_its_own(self):
        """The same command line as with administrator rights, only without them."""
        (self.data / "jobs").mkdir()
        job = elevate.Job(self.data / "jobs", "c" * 32)
        steps = [{"kind": "mouse", "target": {}, "before": [9, 9, 9], "after": [9, 9, 9]}]
        store.save(job.order, {"action": "undo", "steps": steps, "force": False})
        digest = hashlib.sha256(job.order.read_bytes()).hexdigest()
        line = [sys.executable, "-I", str(ROOT / "start.py"), "--helper", "c" * 32, digest, str(self.data)]
        self.assertEqual(subprocess.run(line, timeout=60, check=False).returncode, 0)
        self.assertIn("conflict", job.result())


class ToolsTest(Folder):
    def test_only_shipped_scripts_run(self):
        for name in ("..\\start.py", "missing.ps1", "C:\\x.ps1"):
            with self.assertRaises(powershell.ScriptError):
                powershell.command(name)

    def test_scripts_are_plain_ascii(self):
        """Windows PowerShell 5.1 reads files without a byte order mark in the old code page."""
        for name in powershell.script_names():
            with self.subTest(name=name):
                (powershell.SCRIPTS / name).read_text(encoding="ascii")

    def test_labels(self):
        spot = {"root": "HKLM", "path": "A", "name": "B"}
        self.assertEqual(label("registry", spot), "HKLM\\A\\B")
        self.assertEqual(show("registry", registry.dword(16)), "0x10 (16)")
        self.assertEqual(show("registry", {"absent": True}), "—")
        self.assertEqual(show("refresh-rate", 144), "144 Hz")
        for kind in HANDLERS:
            target = {**spot, "display": "D", "scheme": "s", "group": "g", "setting": "x", "id": "i"}
            self.assertTrue(label(kind, target))

    def test_store_survives_damage(self):
        path = self.data / "x.json"
        store.save(path, {"a": 1})
        self.assertEqual(store.load(path), {"a": 1})
        path.write_text("{")
        self.assertEqual(store.load(path, "fallback"), "fallback")


if __name__ == "__main__":
    unittest.main()
