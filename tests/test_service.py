"""The heart of the program: settings of the user, measurements, drivers and the trial of a refresh rate."""

import json
import time
import unittest
from unittest import mock

from helpers import FIXTURES, Folder

from ruhepuls import service as service_module
from ruhepuls import window
from ruhepuls.core import store
from ruhepuls.core.model import Goal
from ruhepuls.inventory import collect
from ruhepuls.jobs import Busy, JobFailed, Jobs
from ruhepuls.measure import frames, network
from ruhepuls.service import Service
from ruhepuls.trials import Trials


def quiet(_part, _note):
    """A report nobody reads."""


def never():
    return False


class Serviced(Folder):
    machine = "amd_gamer"

    def setUp(self):
        super().setUp()
        machines = json.loads((FIXTURES / "pcs.json").read_text(encoding="utf-8"))
        facts = {**machines["common"], **machines[self.machine], "format": 1, "at": time.time(), "errors": {}}
        store.save(self.data / "inventory.json", facts)
        self.service = Service(self.data)

    def failure(self, action):
        with self.assertRaises(JobFailed) as caught:
            action()
        return caught.exception.code


class ConfigTest(Serviced):
    def test_only_sensible_values_are_kept(self):
        self.service.configure({"language": "de", "goal": "quiet", "excluded": ["D:\\Photos\\", " ", "D:\\Photos"]})
        config = self.service.config()
        self.assertEqual((config["language"], config["goal"], config["excluded"]), ("de", "quiet", ["D:\\Photos"]))
        self.service.configure({"language": "klingon", "goal": "speed"})
        self.assertEqual((self.service.config()["language"], self.service.goal()), ("de", Goal.QUIET))

    def test_goal_is_guessed_from_the_hardware(self):
        self.assertEqual(self.service.goal(), Goal.COMPETITIVE)
        store.save(self.data / "inventory.json", {"format": 1, "at": 1, "errors": {}})
        self.assertEqual(self.service.goal(), Goal.EVERYDAY)

    def test_damaged_files_do_not_stop_the_start(self):
        (self.data / "config.json").write_text("[broken")
        (self.data / "inventory.json").write_text("broken")
        self.assertIsNone(self.service.profile())
        self.assertEqual((self.service.settings(), self.service.health()), ([], []))
        self.assertIn(self.service.config()["language"], ("de", "en"))

    def test_report_for_others_contains_no_names(self):
        facts = self.service.facts()
        private = {
            **facts,
            "computer": {"maker": "x", "model": "x"},
            "volumes": [{"letter": "C", "label": "SECRET", "bytes": 1, "free": 1}],
        }
        store.save(self.data / "inventory.json", private)
        text = json.dumps(self.service.export())
        for word in ("SECRET", str(self.data), "Users"):
            self.assertNotIn(word, text)


class StaleTest(Serviced):
    def test_readings_from_before_the_last_start_are_renewed(self):
        self.assertFalse(self.service.stale())
        with mock.patch.object(service_module.native, "boot_time", return_value=time.time() + 60):
            self.assertTrue(self.service.stale())
        facts = self.service.facts()
        store.save(self.data / "inventory.json", {**facts, "at": time.time() - 2 * service_module.STALE_SECONDS})
        with mock.patch.object(service_module.native, "boot_time", return_value=0):
            self.assertTrue(self.service.stale())

    def test_uptime_is_always_current(self):
        with mock.patch.object(service_module.native, "boot_time", return_value=time.time() - 3 * 86400):
            self.assertEqual(round(self.service.profile()["os"]["uptime_days"]), 3)


class MeasureTest(Serviced):
    def test_pulse_runs_in_a_process_of_its_own(self):
        done = self.service.measure("pulse", {"seconds": 5, "label": "before"}, quiet, never)
        self.assertGreater(len(done["result"]["curve"]), 50)
        saved = self.service.history.measurement(done["id"])
        self.assertEqual((saved["kind"], saved["label"]), ("pulse", "before"))
        self.assertIn("plan", saved["context"])

    def test_a_stopped_measurement_is_not_saved(self):
        self.assertIsNone(self.service.measure("pulse", {"seconds": 5}, quiet, lambda: True)["result"])
        self.assertEqual(self.service.history.measurements(), [])

    def test_network_names_the_vpn(self):
        facts = {**self.service.facts(), "uplink": {"name": "Tunnel", "virtual": True}}
        store.save(self.data / "inventory.json", facts)
        with mock.patch.object(network, "run", return_value={"targets": []}) as run:
            result = self.service.measure("network", {"host": "example.org"}, quiet, never)["result"]
        self.assertEqual(result["vpn"], "Tunnel")
        self.assertEqual(run.call_args.kwargs["extra"], "example.org")
        with mock.patch.object(network, "run", side_effect=ValueError):
            self.assertEqual(self.failure(lambda: self.service.measure("network", {}, quiet, never)), "host-unknown")

    def test_recordings_from_other_tools(self):
        rows = "\n".join(["Application,MsBetweenPresents", *(["game.exe,10"] * 200)])
        result = self.service.measure("frames", {"csv": rows}, quiet, never)["result"]
        self.assertEqual((result["program"], result["average_fps"]), ("game.exe", 100.0))
        self.assertEqual(
            self.failure(lambda: self.service.measure("frames", {"csv": "a,b\n1,2"}, quiet, never)),
            "frames.format-unknown",
        )

    def test_a_program_without_a_picture(self):
        with mock.patch.object(service_module.elevate, "run", return_value={"csv": ""}):
            start = {"process": "quiet.exe"}
            self.assertEqual(
                self.failure(lambda: self.service.measure("frames", start, quiet, never)), "frames.no-frames"
            )

    def test_helper_errors_are_translated(self):
        for error, code in (
            ("denied", "helper.denied"),
            ("process-name", "frames.process-name"),
            ("0x5 broken", "helper.other"),
        ):
            with mock.patch.object(service_module.elevate, "run", return_value={"error": error}):
                self.assertEqual(self.failure(lambda: self.service.measure("trace", {}, quiet, never)), code)

    def test_start_times(self):
        answer = {"starts": {"at": "2026-12-01T08:00:00Z", "total_ms": 1, "main_ms": 1}}
        with mock.patch.object(service_module.elevate, "run", return_value=answer):
            result = self.service.measure("boot", {}, quiet, never)["result"]
        self.assertEqual(len(result["starts"]), 1)
        self.assertEqual(self.failure(lambda: self.service.measure("nonsense", {}, quiet, never)), "unknown-page")

    def test_comparison_warns_about_other_conditions(self):
        result = {"lost_percent": 1, "p99_us": 1, "longest_us": 1}
        first = self.service.history.add_measurement("pulse", "", {"plan": "A"}, result)
        second = self.service.history.add_measurement("pulse", "", {"plan": "B"}, result)
        found = self.service.compare([first], [second])
        self.assertFalse(found["same_conditions"])
        self.assertEqual({row["verdict"] for row in found["rows"]}, {"too-few"})
        self.assertEqual(self.failure(lambda: self.service.compare([first], [])), "not-comparable")


class CareTest(Serviced):
    def test_checking_is_free_and_repairing_needs_consent(self):
        with mock.patch.object(service_module.elevate, "run", return_value={"verdict": "clean", "lines": []}) as run:
            self.service.maintain("check", quiet, never)
            with self.assertRaises(PermissionError):
                self.service.maintain("repair", quiet, never)
        self.assertEqual(run.call_count, 1)

    def test_list_of_restore_points_is_remembered(self):
        point = {"number": 3, "label": "x", "at": "2026-12-01T08:00:00Z"}
        with mock.patch.object(service_module.elevate, "run", return_value={"points": point}):
            self.service.restore("list", quiet, never)
        self.assertEqual(self.service.restore_state()["points"], [point])

    def test_driver_answer_is_kept(self):
        with mock.patch.object(service_module.drivers, "check", return_value={"state": "current"}) as check:
            self.service.check_driver(quiet, never)
        self.assertEqual(check.call_args.args[0]["vendor"], "nvidia")
        self.assertEqual(self.service.driver(), {"state": "current"})

    def test_frames_tool_reports_why_it_failed(self):
        with mock.patch.object(frames, "download", side_effect=frames.FrameError("checksum-wrong")):
            self.assertEqual(self.failure(lambda: self.service.get_frames_tool(quiet, never)), "frames.checksum-wrong")

    def test_only_touched_parts_are_read_again(self):
        answer = {"adapters": {"name": "Ethernet"}, "errors": {}}
        with (
            mock.patch.object(collect.powershell, "run", return_value=answer) as script,
            mock.patch.dict(collect.NATIVE, {"power": lambda: {"plan_name": "New"}}),
        ):
            collect.refresh_after(self.data, {"registry"})
            script.assert_not_called()
            collect.refresh_after(self.data, {"nic", "power-scheme"})
        facts = self.service.facts()
        self.assertEqual((facts["adapters"], facts["power"]["plan_name"]), ([{"name": "Ethernet"}], "New"))


class TrialTest(unittest.TestCase):
    """A new refresh rate goes back by itself."""

    def setUp(self):
        self.undone = []

    def results(self, kind="refresh-rate", status="applied"):
        return [{"change": 4, "status": status, "steps": [{"kind": kind}]}]

    def test_goes_back_without_an_answer(self):
        trials = Trials(self.undone.append, seconds=0.05)
        self.assertEqual(trials.start(self.results())["changes"], [4])
        time.sleep(0.3)
        self.assertEqual((self.undone, trials.state()), ([4], None))

    def test_stays_when_somebody_says_so(self):
        trials = Trials(self.undone.append, seconds=0.1)
        trials.start(self.results())
        self.assertEqual(trials.keep(), {"kept": [4]})
        time.sleep(0.25)
        self.assertEqual(self.undone, [])

    def test_other_changes_are_not_on_probation(self):
        trials = Trials(self.undone.append)
        self.assertIsNone(trials.start(self.results(kind="registry")))
        self.assertIsNone(trials.start(self.results(status="failed")))
        self.assertEqual(trials.give_up(), {"undone": []})


class JobsTest(unittest.TestCase):
    def test_life_of_a_task(self):
        jobs = Jobs()

        def task(report, _stopped):
            report(0.5, "half")
            return 42

        job = jobs.start("x", task)
        while jobs.get(job["id"])["state"] == "running":
            time.sleep(0.01)
        done = jobs.get(job["id"])
        self.assertEqual((done["state"], done["result"], done["part"]), ("done", 42, 0.5))
        with self.assertRaises(KeyError):
            jobs.get("gone")

    def test_groups_exclude_each_other(self):
        jobs = Jobs()
        job = jobs.start("x", lambda _report, stopped: [time.sleep(0.01) for _ in iter(stopped, True)], "g")
        with self.assertRaises(Busy):
            jobs.start("y", lambda _report, _stopped: None, "g")
        jobs.stop(job["id"])


class WindowTest(Folder):
    def test_window_has_a_profile_of_its_own(self):
        line = window.command("edge.exe", "http://127.0.0.1:1/")
        self.assertIn("--app=http://127.0.0.1:1/", line)
        self.assertIn(f"--user-data-dir={self.data / 'window'}", line)

    def test_falls_back_to_the_default_browser(self):
        with (
            mock.patch.object(window, "find_browser", return_value=None),
            mock.patch.object(window.webbrowser, "open") as opened,
        ):
            window.open_window("http://127.0.0.1:1/")
        opened.assert_called_once()


if __name__ == "__main__":
    unittest.main()
