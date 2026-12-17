"""The door of the program: who may ask, what may be changed, and do the buttons do the right thing?"""

import json
import os
import threading
import time
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from helpers import FIXTURES, FakeWorld, Folder, setting

from ruhepuls import api, server
from ruhepuls.core import loopback, store
from ruhepuls.core.model import Risk
from ruhepuls.core.paths import WINDOWS


class Served(Folder):
    """A running server on a throw-away folder. Windows is replaced by a dictionary."""

    def setUp(self):
        super().setUp()
        machines = json.loads((FIXTURES / "pcs.json").read_text(encoding="utf-8"))
        facts = {**machines["common"], **machines["amd_gamer"], "format": 1, "at": time.time(), "errors": {}}
        store.save(self.data / "inventory.json", facts)
        self.server = server.Server(0, self.data)
        self.service = self.server.service
        self.world = FakeWorld(a=1, b=1)
        self.service.engine.handlers = self.world.handlers()
        self.catalogue = [setting("easy", ("a", 2)), setting("tricky", ("b", 2), risk=Risk.ADVANCED)]
        self.service.catalogue = lambda: self.catalogue
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, key=None, **headers):
        address = f"http://127.0.0.1:{self.server.port}{path}"
        data = None if body is None else json.dumps(body).encode()
        head = {"X-Key": self.server.key if key is None else key, **headers}
        if data is not None:
            head.setdefault("Content-Type", "application/json")
        with urlopen(Request(address, data, head), timeout=30) as answer:
            raw = answer.read()
            return json.loads(raw) if "json" in answer.headers["Content-Type"] else (answer, raw)

    def refused(self, status, *args, **kwargs):
        with self.assertRaises(HTTPError) as caught:
            self.call(*args, **kwargs)
        self.assertEqual(caught.exception.code, status)
        return json.loads(caught.exception.read())["code"]

    def job(self, kind, **body):
        """Starts a task and waits for its end."""
        job = self.call("/api/start", {"kind": kind, **body})
        while job["state"] == "running":
            time.sleep(0.02)
            job = self.call(f"/api/job?id={job['id']}")
        return job

    def agree(self):
        self.call("/api/consent", {"version": self.service.consent.state()["version"], "language": "en"})


class DoorTest(Served):
    def test_strangers_stay_out(self):
        path = str(self.make("a.txt"))
        self.agree()
        self.assertEqual(self.refused(403, "/api/status", key="wrong"), "page-outdated")
        self.refused(403, "/api/storage/delete", {"paths": [path]}, key="")
        self.refused(403, "/", Host="evil.example")
        self.refused(403, "/api/status", **{"Sec-Fetch-Site": "cross-site"})
        self.refused(400, "/api/storage/delete", {"paths": [path]}, **{"Content-Type": "text/plain"})
        self.assertTrue(os.path.exists(path))

    def test_page_carries_key_and_protection(self):
        answer, raw = self.call("/", key="")
        self.assertIn(self.server.key.encode(), raw)
        policy = answer.headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("unsafe", policy)
        self.assertEqual(answer.headers["X-Frame-Options"], "DENY")
        for name in self.server.files:
            self.call(name, key="")

    def test_nothing_else_is_handed_out(self):
        for path in ("/../start.py", "/texts/../service.py", "/config.json", "/js/../../api.py", "/texts/__init__.py"):
            self.refused(404, path)

    def test_bad_requests_do_not_crash(self):
        self.assertEqual(self.refused(409, "/api/no-such-thing"), "unknown-page")
        self.agree()
        self.refused(400, "/api/storage/delete", {})
        self.refused(400, "/api/storage/delete", [1])
        self.refused(400, "/api/storage/parts")
        with mock.patch.object(self.service, "health", side_effect=RuntimeError("secret detail")):
            self.assertEqual(self.refused(500, "/api/health"), "unexpected")
        self.assertIn("secret detail", (self.data / "error.log").read_text(encoding="utf-8"))

    def test_ping_tells_only_the_name(self):
        _, raw = self.call("/ping", key="")
        self.assertEqual(raw.decode(), server.APP_ID)
        self.assertTrue(server.running_at(self.server.port))
        self.assertFalse(server.running_at(1))


class NeighbourTest(Served):
    """Several people can be signed in to one PC, and 127.0.0.1 belongs to all of them."""

    def test_own_programs_are_recognised(self):
        self.assertTrue(loopback.listener_is_me(self.server.port))
        self.assertEqual(loopback.user_of(os.getpid()), loopback._me())
        self.assertRegex(loopback._me(), r"^S-1-5-")
        self.assertIsNone(loopback.user_of(4))  # the system itself tells nothing

    def test_other_users_get_no_answer(self):
        with mock.patch.object(loopback, "user_of", return_value="S-1-5-21-somebody-else"):
            for path in ("/", "/ping", "/api/status"):
                with self.assertRaises((URLError, ConnectionError)):
                    self.call(path)
            self.assertFalse(server.running_at(self.server.port))  # and their program is not trusted
        self.call("/api/status")

    def test_a_connection_nobody_owns_is_refused(self):
        self.assertFalse(loopback.caller_is_me(1, self.server.port))

    def test_port_belongs_to_one_program_and_the_next_one_is_taken(self):
        with self.assertRaises(OSError):
            server.Server(self.server.port, self.data)
        with mock.patch.object(server, "PORTS", (self.server.port,)):
            other = server.open_server(self.data)
        self.addCleanup(other.server_close)
        self.assertNotEqual(other.port, self.server.port)


class ConsentGateTest(Served):
    """Reading works at once, changing only after the notice has been accepted."""

    def test_reading_needs_no_consent(self):
        for name in (
            "status",
            "profile",
            "health",
            "settings",
            "changes",
            "restore",
            "storage",
            "measurements",
            "export",
        ):
            self.call(f"/api/{name}")
        self.assertEqual(len(self.call("/api/plan", {"ids": ["easy"]})["items"]), 1)

    def test_every_change_is_locked(self):
        path = str(self.make("a.txt"))
        plan = self.call("/api/plan", {"ids": ["easy"]})
        for name, body in (
            ("start", {"kind": "apply", "ids": ["easy"], "fingerprint": plan["fingerprint"]}),
            ("start", {"kind": "undo", "id": 1}),
            ("storage/delete", {"paths": [path]}),
            ("storage/empty", {}),
        ):
            self.assertEqual(self.refused(409, f"/api/{name}", body), "consent-missing")
        for body in ({"kind": "restore", "what": "create"}, {"kind": "maintain", "what": "repair"}):
            self.assertEqual(self.job(**body)["error"]["code"], "consent-missing")
        self.assertEqual(self.world.writes, [])
        self.assertTrue(os.path.exists(path))

    def test_consent_is_stored_with_version_and_can_be_withdrawn(self):
        self.agree()
        state = self.call("/api/status")["consent"]
        self.assertTrue(state["accepted"] and state["at"])
        self.assertFalse(self.call("/api/withdraw", {})["accepted"])
        self.assertEqual(self.refused(409, "/api/consent", {"version": 999}), "consent-missing")


class ChangeTest(Served):
    def setUp(self):
        super().setUp()
        self.agree()

    def apply(self, ids, **more):
        plan = self.call("/api/plan", {"ids": ids})
        return self.job("apply", ids=ids, fingerprint=plan["fingerprint"], **more)

    def test_apply_and_undo_through_the_window(self):
        done = self.apply(["easy"])["result"]
        self.assertEqual([result["status"] for result in done["results"]], ["applied"])
        self.assertEqual(self.world.values["a"], 2)
        (change,) = self.call("/api/changes")
        self.assertEqual((change["status"], change["steps"][0]["after"]), ("applied", "2"))
        self.assertEqual(self.job("undo", id=change["id"])["state"], "done")
        self.assertEqual(self.world.values["a"], 1)
        self.assertEqual(self.job("undo", id=change["id"])["error"]["code"], "undo-nothing")

    def test_risky_settings_must_be_accepted_one_by_one(self):
        self.assertEqual(self.apply(["easy", "tricky"])["error"]["code"], "not-accepted")
        self.assertEqual(self.world.writes, [])
        self.assertEqual(self.apply(["easy", "tricky"], accepted=["tricky"])["state"], "done")
        self.assertEqual(self.world.values, {"a": 2, "b": 2})

    def test_changed_pc_and_unknown_settings(self):
        plan = self.call("/api/plan", {"ids": ["easy"]})
        self.world.values["a"] = 7
        job = self.job("apply", ids=["easy"], fingerprint=plan["fingerprint"])
        self.assertEqual(job["error"]["code"], "plan-changed")
        self.assertEqual(self.refused(409, "/api/plan", {"ids": ["gone"]}), "unknown-setting")

    def test_conflict_asks_before_overwriting(self):
        change = self.apply(["easy"])["result"]["results"][0]["change"]
        self.world.values["a"] = 9
        job = self.job("undo", id=change)
        self.assertEqual((job["error"]["code"], self.world.values["a"]), ("undo-conflict", 9))
        self.assertEqual(self.job("undo", id=change, force=True)["state"], "done")
        self.assertEqual(self.world.values["a"], 1)

    def test_declined_administrator_rights(self):
        self.catalogue = [setting("deep", ("a", 2), kind="fake-admin")]
        self.service.engine.elevate = lambda _order: {"error": "denied"}
        job = self.apply(["deep"])
        self.assertEqual(job["error"]["code"], "helper.denied")
        self.assertEqual((self.world.writes, self.call("/api/changes")), ([], []))

    def test_files_can_be_deleted_and_brought_back(self):
        path = self.make("box/a.txt", 7)
        (done,) = self.call("/api/storage/delete", {"paths": [str(path)]})["done"]
        self.assertFalse(path.exists())
        self.call("/api/storage/restore", {"id": done["id"]})
        self.assertTrue(path.exists())
        self.assertEqual(self.refused(409, "/api/storage/delete", {"paths": [WINDOWS]}), "guard.system")

    def test_keeping_an_entry(self):
        self.call("/api/storage/keep", {"id": "steam-1", "on": True})
        self.assertEqual(self.service.storage.log.hidden(), {"steam-1"})
        self.call("/api/storage/keep", {"id": "steam-1", "on": False})
        self.assertEqual(self.service.storage.log.hidden(), set())


class OpenTest(Served):
    def setUp(self):
        super().setUp()
        for name, target in (("shown", (api.subprocess, "Popen")), ("started", (api.os, "startfile"))):
            patcher = mock.patch.object(*target)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def test_programs_are_never_started(self):
        program, film = self.make("evil.exe"), self.make("film.mp4")
        self.call("/api/open", {"path": str(program), "play": True})
        self.call("/api/open", {"path": str(self.root)})
        self.started.assert_not_called()
        self.assertEqual(self.shown.call_count, 2)
        self.call("/api/open", {"path": str(film), "play": True})
        self.started.assert_called_once_with(str(film))
        self.assertEqual(self.refused(409, "/api/open", {"path": 'C:\\x" /y'}), "guard.invalid")

    def test_only_known_addresses_and_pages(self):
        self.call("/api/open", {"page": "updates"})
        self.started.assert_called_with("ms-settings:windowsupdate")
        self.call("/api/open", {"link": "https://www.nvidia.com/en-us/drivers/"})
        self.started.assert_called_with("https://www.nvidia.com/en-us/drivers/")
        for body in ({"link": "https://evil.example/"}, {"link": "file:///C:/x.exe"}, {"page": "cmd"}, {}):
            self.assertEqual(self.refused(409, "/api/open", body), "unknown-page")

    def test_steam_games(self):
        with mock.patch.object(api.items, "steam_games", return_value=[{"id": "steam-730"}]):
            self.call("/api/open", {"steam": "steam-730"})
            self.started.assert_called_with("steam://uninstall/730")
            self.refused(409, "/api/open", {"steam": "steam-730&x"})

    def test_every_link_of_the_texts_can_be_opened(self):
        cards = self.call("/texts/en.json")["knowledge"]["cards"]
        for link in {link for card in cards for link in card["links"]}:
            self.call("/api/open", {"link": link})


class PictureTest(Served):
    def test_only_for_videos(self):
        address = f"/api/storage/picture?key={self.server.key}&path="
        self.assertEqual(self.refused(409, address + quote(str(self.make("a.txt")))), "guard.invalid")
        self.assertEqual(self.refused(404, address + quote(str(self.make("film.mp4")))), "no-preview")


class TaskTest(Served):
    def test_one_task_per_group_and_stopping(self):
        started = threading.Event()

        def slow(_report, stopped):
            started.set()
            while not stopped():
                time.sleep(0.01)
            return {}

        self.server.api.jobs.start("slow", slow, "scan")
        started.wait(5)
        self.assertEqual(self.refused(409, "/api/start", {"kind": "scan"}), "busy")
        (job,) = self.call("/api/status")["jobs"]
        self.assertTrue(self.server.api.busy())
        self.call("/api/stop", {"id": job["id"]})
        while self.call(f"/api/job?id={job['id']}")["state"] == "running":
            time.sleep(0.01)
        self.assertEqual(self.call(f"/api/job?id={job['id']}")["state"], "stopped")

    def test_errors_inside_a_task_become_a_plain_message(self):
        with mock.patch.object(self.service, "measure", side_effect=RuntimeError("secret detail")):
            job = self.job("measure", what="pulse")
        self.assertEqual(job["error"], {"code": "unexpected", "facts": {}})
        self.assertIn("secret detail", (self.data / "error.log").read_text(encoding="utf-8"))

    def test_unknown_tasks(self):
        self.assertEqual(self.refused(409, "/api/start", {"kind": "format"}), "unknown-page")

    def test_measurements_can_be_compared_and_forgotten(self):
        add = self.service.history.add_measurement
        ids = [
            add("pulse", "", {}, {"lost_percent": value, "p99_us": value, "longest_us": value})
            for value in (9, 9.1, 8.9, 5, 5.1, 4.9)
        ]
        found = self.call("/api/compare", {"before": ids[:3], "after": ids[3:]})
        self.assertEqual({row["verdict"] for row in found["rows"]}, {"better"})
        self.call("/api/forget-measurement", {"id": ids[0]})
        self.assertEqual(self.refused(409, "/api/compare", {"before": ids[:1], "after": ids[3:]}), "not-comparable")


if __name__ == "__main__":
    unittest.main()
