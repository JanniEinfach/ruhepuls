"""The command line: same data, same locks, readable output."""

import contextlib
import io
import json
import time
import unittest
from unittest import mock

from helpers import FIXTURES, FakeWorld, Folder, setting

from ruhepuls import cli
from ruhepuls import service as service_module
from ruhepuls.core import store
from ruhepuls.core.model import Risk
from ruhepuls.service import Service


class Console(Folder):
    def setUp(self):
        super().setUp()
        machines = json.loads((FIXTURES / "pcs.json").read_text(encoding="utf-8"))
        facts = {**machines["common"], **machines["amd_gamer"], "format": 1, "at": time.time(), "errors": {}}
        store.save(self.data / "inventory.json", facts)
        self.service = Service(self.data)
        self.service.configure({"language": "en"})
        self.world = FakeWorld(a=1, b=1)
        self.service.engine.handlers = self.world.handlers()
        self.catalogue = [
            setting("easy", ("a", 2)),
            setting("tricky", ("b", 2), risk=Risk.ADVANCED),
            setting("card@{1}", ("a", 2)),
            setting("card@{2}", ("a", 2)),
        ]
        self.service.catalogue = lambda: self.catalogue

    def agree(self):
        self.service.consent.accept(1, "en")

    def run_cli(self, *arguments, answers=()):
        """Returns the exit code and everything that was printed."""
        out, err = io.StringIO(), io.StringIO()
        replies = iter(answers)
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            mock.patch.object(cli.sys.stdin, "isatty", return_value=bool(answers), create=True),
            mock.patch("builtins.input", side_effect=lambda _question: next(replies)),
        ):
            try:
                code = cli.main(list(arguments), self.service)
            except SystemExit as leaving:
                code = leaving.code
        return code, out.getvalue() + err.getvalue()

    def data_of(self, *arguments):
        code, text = self.run_cli(*arguments, "--json")
        self.assertEqual(code, 0, text)
        return json.loads(text)


class ReadingTest(Console):
    def test_every_reading_command_prints_text_and_json(self):
        self.service.history.add_measurement("pulse", "x", {}, {"longest_us": 5, "lost_percent": 1})
        for command in (
            ["status"],
            ["info"],
            ["health"],
            ["list", "--all"],
            ["history"],
            ["measurements"],
            ["restore-point"],
            ["plan", "easy"],
        ):
            with self.subTest(command=command):
                code, text = self.run_cli(*command)
                self.assertEqual(code, 0, text)
                self.assertTrue(text.strip())
                self.assertNotRegex(text, r"\\b(settings|advice|health|hardware|risk|restart)\\.[a-z-]+\\b")
                self.data_of(*command)

    def test_both_languages(self):
        self.assertIn("Processor", self.run_cli("info")[1])
        self.assertIn("Prozessor", self.run_cli("info", "--lang", "de")[1])

    def test_names_are_short_and_unique(self):
        names = [row["short"] for row in self.data_of("list")]
        self.assertEqual(names, ["easy", "tricky", "card:1", "card:2"])
        self.assertEqual(self.data_of("plan", "card:2")["items"][0]["id"], "card@{2}")

    def test_filters(self):
        self.assertEqual([row["short"] for row in self.data_of("list", "--risk", "advanced")], ["tricky"])
        self.assertEqual(self.data_of("list", "--module", "power"), [])

    def test_unknown_names(self):
        code, text = self.run_cli("plan", "nonsense")
        self.assertEqual(code, 1)
        self.assertIn("nonsense", text)

    def test_first_call_reads_the_hardware(self):
        (self.data / "inventory.json").unlink()
        with (
            mock.patch.object(self.service, "scan", side_effect=RuntimeError("scanned")),
            self.assertRaises(RuntimeError),
        ):
            cli.main(["health"], self.service)


class ChangingTest(Console):
    def test_nothing_without_the_notice(self):
        code, text = self.run_cli("apply", "easy", "--yes")
        self.assertEqual((code, self.world.writes), (1, []))
        self.assertIn("ruhepuls notice", text)

    def test_notice_is_shown_before_it_is_accepted(self):
        _, text = self.run_cli("notice", answers=["n"])
        self.assertIn("at your own risk", text.replace("\n", " "))
        self.assertFalse(self.service.consent.state()["accepted"])
        self.run_cli("notice", answers=["y"])
        self.assertTrue(self.service.consent.state()["accepted"])
        self.run_cli("notice", "--withdraw")
        self.assertFalse(self.service.consent.state()["accepted"])
        self.assertTrue(self.data_of("notice", "--accept")["accepted"])

    def test_apply_asks_and_undo_works(self):
        self.agree()
        code, text = self.run_cli("apply", "easy", answers=["n"])
        self.assertEqual((code, self.world.writes), (1, []))
        self.assertIn("Nothing was changed", text)
        code, text = self.run_cli("apply", "easy", answers=["y"])
        self.assertEqual((code, self.world.values["a"]), (0, 2))
        (change,) = self.data_of("history")
        self.assertEqual(self.run_cli("undo", str(change["id"]))[0], 0)
        self.assertEqual(self.world.values["a"], 1)
        self.assertEqual(self.run_cli("undo", str(change["id"]))[0], 1)

    def test_scripts_must_name_every_risk(self):
        self.agree()
        self.assertEqual(self.run_cli("apply", "tricky", "--yes")[0], 1)
        self.assertEqual(self.world.writes, [])
        self.assertEqual(self.run_cli("apply", "tricky", "--yes", "--accept-risk", "tricky")[0], 0)
        self.assertEqual(self.world.values["b"], 2)

    def test_risk_question(self):
        self.agree()
        self.assertEqual(self.run_cli("apply", "tricky", answers=["n"])[0], 1)
        self.assertEqual(self.run_cli("apply", "tricky", answers=["y", "y"])[0], 0)

    def test_conflict_and_failure(self):
        self.agree()
        self.run_cli("apply", "easy", "--yes")
        self.world.values["a"] = 9
        code, text = self.run_cli("undo", "1")
        self.assertEqual(code, 1)
        self.assertIn("--force", text)
        self.assertEqual(self.run_cli("undo", "1", "--force")[0], 0)
        self.world.broken.add("a")
        self.assertEqual(self.run_cli("apply", "easy", "--yes")[0], 1)

    def test_nothing_to_do(self):
        self.agree()
        self.world.values["a"] = 2
        self.assertEqual(self.run_cli("apply", "easy", "--yes")[0], 0)
        self.assertEqual(self.world.writes, [])


class HelperTest(Console):
    def test_measurements_and_driver(self):
        results = {
            "pulse": {"longest_us": 12.5, "lost_percent": 1.2},
            "network": {
                "targets": [{"kind": "router", "address": "1", "median_ms": 1.0, "jitter_ms": 0.1, "loss_percent": 0.0}]
            },
            "load": {name: {"median_ms": 5.0} for name in ("calm", "download", "upload")},
            "trace": {"drivers": [{"file": "a.sys", "percent_of_core": 1.0, "longest_us": 9.0, "about": "A"}]},
            "boot": {"starts": [{"at": "2026-12-01T08:00:00Z", "main_ms": 20000, "total_ms": 50000}]},
        }
        for kind, result in results.items():
            with mock.patch.object(self.service, "measure", return_value={"id": 1, "kind": kind, "result": result}):
                code, text = self.run_cli("measure", kind)
            self.assertEqual(code, 0)
            self.assertIn("#1", text)
        answer = {
            "state": "newer",
            "vendor": "nvidia",
            "game": {"version": "1.2", "date": "2026-12-01", "page": "https://x"},
        }
        with mock.patch.object(self.service, "check_driver", return_value=answer):
            self.assertIn("1.2", self.run_cli("driver")[1])

    def test_comparison(self):
        ids = [
            self.service.history.add_measurement("pulse", "", {}, {"lost_percent": v, "p99_us": v, "longest_us": v})
            for v in (5, 5.1, 4.9, 2, 2.1, 1.9)
        ]
        lists = [",".join(map(str, part)) for part in (ids[:3], ids[3:])]
        self.assertIn("Measurably better", self.run_cli("compare", "--before", lists[0], "--after", lists[1])[1])

    def test_restore_points(self):
        self.agree()
        point = {"number": 3, "label": "Ruhepuls", "at": "2026-12-01T08:00:00Z"}
        with mock.patch.object(service_module.elevate, "run", return_value={"points": [point], "point": point}):
            self.assertIn("Ruhepuls", self.run_cli("restore-point", "list")[1])
            self.assertEqual(self.run_cli("restore-point", "create")[0], 0)
        with mock.patch.object(service_module.elevate, "run", return_value={"error": "denied"}):
            self.assertEqual(self.run_cli("restore-point", "create")[0], 1)
            self.assertEqual(json.loads(self.run_cli("restore-point", "create", "--json")[1])["error"], "helper.denied")

    def test_old_code_pages_get_plain_signs(self):
        cli._prepare_output()
        self.assertEqual("„a“ → 5 µs".encode("cp850", "plain").decode("cp850"), '"a" -> 5 µs')


if __name__ == "__main__":
    unittest.main()
