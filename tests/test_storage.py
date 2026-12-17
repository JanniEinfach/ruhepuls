"""Everything that deletes. Runs in a throw-away folder of its own."""

import json
import os
import stat
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import Folder

from ruhepuls.core import store
from ruhepuls.core.paths import HOME, LOCAL, ROAMING, ROOT, SYSTEM_DRIVE, WINDOWS
from ruhepuls.storage import disk, guard, items, journal, remove, scan, winfs, work

OLD = time.time() - 60 * remove.DAY


def junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def age(path: Path, when: float = OLD) -> None:
    """Makes a file or folder old, its creation date as well."""
    command = (
        f"$i=Get-Item -LiteralPath '{path}' -Force;"
        f"$t=[DateTimeOffset]::FromUnixTimeSeconds({int(when)}).LocalDateTime;"
        "$i.CreationTime=$t;$i.LastWriteTime=$t"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", command], check=True)


class Sandbox(Folder):
    def setUp(self):
        super().setUp()
        self.log = journal.Journal(self.data / "storage" / "deletions.db")
        self.remover = remove.Remover(self.log, self.data)
        self.box = self.root / "box"
        self.box.mkdir()

    def make(self, name: str, size: int = 10) -> Path:
        return super().make(f"box/{name}", size)


class GuardTest(Folder):
    def test_refuses_everything_dangerous(self):
        store.save(self.data / "config.json", {"excluded": [SYSTEM_DRIVE + "Keep"]})
        for path in (
            SYSTEM_DRIVE,
            SYSTEM_DRIVE[:2],
            "",
            WINDOWS,
            WINDOWS + "\\System32\\x.dll",
            WINDOWS.upper() + "\\x",
            SYSTEM_DRIVE + "Users",
            HOME,
            HOME + "\\AppData",
            LOCAL,
            HOME + "\\Videos",
            HOME + "\\.ssh\\id_ed25519",
            SYSTEM_DRIVE + "Keep",
            SYSTEM_DRIVE + "Keep\\certificate.pdf",
            SYSTEM_DRIVE + "ProgramData",
            SYSTEM_DRIVE + "ProgramData\\Microsoft\\x",
            SYSTEM_DRIVE + "Program Files",
            SYSTEM_DRIVE + "Program Files\\Anything",
            SYSTEM_DRIVE + "pagefile.sys",
            SYSTEM_DRIVE + "hiberfil.sys",
            HOME + "\\NTUSER.DAT",
            str(ROOT),
            str(ROOT / "start.py"),
            str(self.data / "history.db"),
            HOME + "\\Videos\\..\\..\\..\\Windows",
            HOME + "\\Videos\\.",
            HOME + "\\Videos\\x.",
            HOME + "\\Videos\\x ",
            "C:/Users/x",
            "C:\\Users\\\\x",
            "B:\\x",
            "\\\\server\\x",
            "\\\\?\\C:\\Windows",
            "C:\\x:stream",
            "C:\\x*",
            "C:\\x\x00y",
        ):
            with self.subTest(path=path):
                self.assertFalse(guard.check(path).allowed)

    def test_curated_list_may_enter_programs_but_not_windows(self):
        self.assertTrue(guard.check(SYSTEM_DRIVE + "Program Files\\Example\\Old", curated=True).allowed)
        for path in ("Program Files", "Windows\\Temp\\x", "Riot Games"):
            with self.subTest(path=path):
                self.assertFalse(guard.check(SYSTEM_DRIVE + path, curated=True).allowed)

    def test_allows_ordinary_files(self):
        self.assertTrue(guard.check(HOME + "\\Videos\\2026-01-20 02-38-13.mp4").allowed)
        self.assertTrue(guard.check(SYSTEM_DRIVE + "Clips\\Old").allowed)

    def test_program_data_needs_a_second_thought(self):
        for path in (LOCAL + "\\Example", ROAMING + "\\Example", HOME + "\\.example"):
            self.assertEqual(guard.check(path), guard.CAREFUL, path)
        self.assertEqual(guard.check(LOCAL + "\\Temp\\old"), guard.OK)
        self.assertEqual(guard.check(HOME + "\\Project"), guard.OK)
        self.assertEqual(guard.check(LOCAL + "\\FiveM").reason, "program")
        self.assertEqual(guard.check(LOCAL + "\\Example", curated=True), guard.OK)

    def test_installed_programs_are_found_on_every_drive(self):
        with mock.patch.object(guard, "installed", return_value=[SYSTEM_DRIVE + "Games\\Example\\"]):
            self.assertEqual(guard.check(SYSTEM_DRIVE + "Games\\Example\\data.bin").reason, "program")
            self.assertTrue(guard.check(SYSTEM_DRIVE + "Games\\Other").allowed)

    def test_careless_uninstall_entries_do_not_lock_everything(self):
        with mock.patch.object(guard, "installed", return_value=[SYSTEM_DRIVE + "Users", HOME]):
            self.assertTrue(guard.check(HOME + "\\Videos\\a.mp4").allowed)

    def test_rules_are_fresh_before_every_deletion(self):
        path = SYSTEM_DRIVE + "Keep\\x"
        self.assertTrue(guard.check(path, fresh=False).allowed)
        store.save(self.data / "config.json", {"excluded": [SYSTEM_DRIVE + "Keep"]})
        self.assertEqual(guard.check(path).reason, "excluded")

    def test_glance_and_check_agree(self):
        for path in (WINDOWS + "\\x", HOME + "\\Videos\\a.mp4", LOCAL + "\\Example", "B:\\x"):
            self.assertEqual(guard.allowed_at_a_glance(path), guard.check(path).allowed, path)

    def test_similar_names_are_not_confused(self):
        self.assertFalse(guard.inside("C:\\Windows.old", "C:\\Windows"))
        self.assertTrue(guard.inside("C:\\windows\\x", "C:\\Windows\\"))

    def test_only_known_caches_may_be_swept(self):
        self.assertFalse(guard.check_cache(HOME + "\\Documents").allowed)
        self.assertFalse(guard.check_cache(WINDOWS).allowed)
        self.assertTrue(guard.check_cache(WINDOWS + "\\Temp").allowed)


class FileTest(Sandbox):
    def test_path_through_junction_is_refused(self):
        self.make("target/a.txt")
        junction(self.box / "detour", self.box / "target")
        self.assertEqual(guard.check(str(self.box / "detour" / "a.txt")).reason, "link")

    def test_deleting_a_junction_keeps_its_target(self):
        keep = self.make("target/precious.txt")
        self.make("gone/junk.txt")
        junction(self.box / "gone" / "link", self.box / "target")
        self.assertEqual(winfs.delete_tree(str(self.box / "gone")), [])
        self.assertFalse((self.box / "gone").exists())
        self.assertTrue(keep.exists())

    def test_read_only_and_very_long_paths(self):
        locked = self.make("gone/fixed.txt")
        os.chmod(locked, stat.S_IREAD)
        deep = str(self.box / "gone") + ("\\" + "o" * 60) * 6
        os.makedirs(scan.long_path(deep))
        with open(scan.long_path(deep + "\\deep.txt"), "w") as handle:
            handle.write("x")
        self.assertEqual(winfs.delete_tree(str(self.box / "gone")), [])
        self.assertFalse((self.box / "gone").exists())

    def test_hardlinks_count_once_and_only_when_space_is_freed(self):
        big = winfs.LINK_CHECK_SIZE * 2
        first = self.make("a/one.bin", big)
        os.link(first, self.box / "a" / "two.bin")
        self.assertEqual(winfs.measure(str(self.box / "a")).bytes, big)
        os.link(first, self.box / "outside.bin")
        self.assertEqual(winfs.measure(str(self.box / "a")).bytes, 0)


class RemoveTest(Sandbox):
    def test_stash_and_restore(self):
        path = self.make("folder/file.txt", 1234)
        entry = self.remover.stash(str(self.box / "folder"), "Folder", "user")
        self.assertEqual((entry["size"], entry["state"]), (1234, journal.STASHED))
        self.assertFalse(path.exists())
        self.assertTrue(Path(entry["store"], "file.txt").exists())
        back = self.remover.restore(entry["id"])
        self.assertEqual(back["state"], journal.RESTORED)
        self.assertEqual(path.stat().st_size, 1234)

    def test_restore_never_overwrites(self):
        path = self.make("file.txt", 5)
        entry = self.remover.stash(str(path), "File", "user")
        self.make("file.txt", 9)
        with self.assertRaises(remove.Refused):
            self.remover.restore(entry["id"])
        self.assertEqual(path.stat().st_size, 9)
        self.assertTrue(Path(entry["store"]).exists())

    def test_empty_frees_only_the_chosen_entry(self):
        one = self.remover.stash(str(self.make("one.txt", 5)), "One", "user")
        two = self.remover.stash(str(self.make("two.txt", 7)), "Two", "user")
        self.assertEqual(self.remover.empty([one["id"]]), {"freed": 5, "count": 1})
        self.assertFalse(Path(one["store"]).exists())
        self.assertTrue(Path(two["store"]).exists())
        self.assertEqual(self.remover.empty(), {"freed": 7, "count": 1})
        self.assertEqual(self.log.stashed(), [])

    def test_open_file_is_left_alone(self):
        path = self.make("folder/open.txt")
        with open(path, "rb"), self.assertRaises(remove.InUse):
            self.remover.purge(str(self.box / "folder"), "Folder", "user")
        self.assertTrue(path.exists())
        self.assertEqual(self.log.all(), [])

    def test_running_program_is_left_alone(self):
        path = self.make("game/game.exe")
        with (
            mock.patch.object(remove.running, "running_inside", return_value=["game.exe"]),
            self.assertRaises(remove.InUse),
        ):
            self.remover.stash(str(self.box / "game"), "Game", "user")
        self.assertTrue(path.exists())

    def test_purge_is_logged_and_leaves_nothing(self):
        self.make("folder/file.txt", 42)
        entry = self.remover.purge(str(self.box / "folder"), "Folder", "user", "Test")
        self.assertEqual((entry["size"], entry["state"]), (42, journal.GONE))
        self.assertFalse((self.box / "folder").exists())
        self.assertEqual(list((self.data / "stash" / "_gone").glob("*")), [])

    def test_forbidden_and_missing_paths(self):
        for path in (WINDOWS, str(self.box / "missing.txt")):
            with self.assertRaises(remove.Refused):
                self.remover.purge(path, "x", "user")

    def test_store_outside_the_stash_is_refused(self):
        path = self.make("file.txt")
        entry = self.log.add(
            actor="x", title="x", path="C:\\x", size=1, files=1, state=journal.STASHED, store=str(path)
        )
        for action in (lambda: self.remover.empty([entry]), lambda: self.remover.restore(entry)):
            with self.assertRaises(remove.Refused):
                action()
        self.assertTrue(path.exists())

    def test_leftovers_of_an_interrupted_deletion_go(self):
        rest = self.data / "stash" / "_gone" / "x" / "a.txt"
        rest.parent.mkdir(parents=True)
        rest.write_text("x")
        self.remover.sweep_leftovers()
        self.assertFalse(rest.exists())


class SweepTest(Sandbox):
    def sweep(self, *brooms, dry_run=False):
        with mock.patch.object(guard, "check_cache", return_value=guard.OK):
            return remove.sweep(list(brooms), dry_run)

    def test_only_old_items_go(self):
        old = self.make("old/deep/a.txt", 100)
        mixed = self.make("mixed/a.txt", 100)
        fresh = self.make("mixed/b.txt", 100)
        for path in (old, mixed, old.parent, old.parent.parent):
            age(path)
        result = self.sweep(remove.Broom(str(self.box), days=7))
        self.assertEqual((result.freed, result.files), (100, 1))
        self.assertFalse((self.box / "old").exists())
        self.assertTrue(mixed.exists() and fresh.exists())

    def test_skip_level_and_dry_run(self):
        self.make("a/s1/x.txt", 10)
        self.make("a/stays/x.txt", 10)
        broom = remove.Broom(str(self.box), level=2, skip=("STAYS",))
        self.assertEqual(self.sweep(broom, dry_run=True).freed, 10)
        self.assertTrue((self.box / "a" / "s1").exists())
        self.assertEqual(self.sweep(broom).freed, 10)
        self.assertFalse((self.box / "a" / "s1").exists())
        self.assertTrue((self.box / "a" / "stays" / "x.txt").exists())

    def test_locked_files_stay(self):
        locked = self.make("a/open.txt", 10)
        self.make("a/closed.txt", 10)
        with open(locked, "rb"):
            result = self.sweep(remove.Broom(str(self.box)))
        self.assertEqual((result.left, result.freed), (1, 10))
        self.assertTrue(locked.exists())

    def test_unknown_folder_is_refused(self):
        self.make("a.txt")
        with self.assertRaises(remove.Refused):
            remove.sweep([remove.Broom(str(self.box))])
        self.assertTrue((self.box / "a.txt").exists())


class KnownListTest(Sandbox):
    def test_every_entry_is_safe_and_complete(self):
        caches = {guard.fold(known) for known in guard.CACHE_DIRS}
        seen = set()
        for item in items.load(self.data):
            with self.subTest(item=item["id"]):
                self.assertNotIn(item["id"], seen)
                seen.add(item["id"])
                self.assertIn(item["verdict"], ("free", "ask", "keep"))
                if item["verdict"] != "keep":
                    self.assertTrue(item["after"])
                if item["kind"] == "folder":
                    self.assertTrue(item.get("paths") or item.get("ollama"))
                    for path in items.paths(item):
                        self.assertTrue(guard.check(path, curated=True).allowed, path)
                for broom in items.brooms(item):
                    remove.Broom(**broom)
                    self.assertIn(guard.fold(broom["folder"]), caches)

    def test_own_entries_replace_shipped_ones(self):
        own = {
            "items": [{"id": "temp", "kind": "info", "verdict": "ask"}, {"no": "id"}],
            "folders": {"%USERPROFILE%\\Mine": {"de": "Meins", "en": "Mine"}},
            "areas": {"ai": ["%APPDATA%\\Models"]},
        }
        store.save(items.own_file(self.data), own)
        self.assertEqual([item["kind"] for item in items.load(self.data) if item["id"] == "temp"], ["info"])
        self.assertEqual(items.hints(self.data)[guard.fold(HOME + "\\Mine")]["en"], "Mine")
        self.assertEqual(items.own_places(self.data), {"ai": [ROAMING + "\\Models"]})
        self.assertEqual(items.shipped("temp")["kind"], "broom")  # the helper never sees own entries

    def test_ollama_keeps_files_shared_with_other_models(self):
        library = self.box / "manifests" / "registry.ollama.ai" / "library"
        for model, digests in {"a/1": ["sha256:own", "sha256:shared"], "b/1": ["sha256:shared"]}.items():
            (library / model).parent.mkdir(parents=True, exist_ok=True)
            (library / model).write_text(json.dumps({"layers": [{"digest": d} for d in digests]}))
        self.make("blobs/sha256-own")
        self.make("blobs/sha256-shared")
        names = [Path(path).name for path in items.ollama_files("a/1", str(self.box))]
        self.assertEqual(names, ["1", "sha256-own"])

    def test_steam_manifest(self):
        (self.box / "common" / "Game").mkdir(parents=True)
        (self.box / "appmanifest_7.acf").write_text(
            '"AppState"\n{\n\t"appid"\t\t"7"\n\t"name"\t\t"A Game"\n'
            '\t"installdir"\t\t"Game"\n\t"LastPlayed"\t\t"123"\n}'
        )
        (game,) = items.steam_games([str(self.box)])
        self.assertEqual((game["id"], game["name"], game["played"]), ("steam-7", "A Game", 123))
        self.assertEqual(len(game["paths"]), 1)


class WorkerTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.orders = []
        self.answer = {}

        def elevate(order):
            self.orders.append(order)
            return self.answer

        self.worker = work.Worker(self.remover, disk.Disk(self.data / "storage"), elevate, "en")

    @staticmethod
    def entry(**more):
        title = {"de": "Probe", "en": "Sample"}
        return {"id": "sample", "kind": "folder", "verdict": "ask", "title": title, "what": title, **more}

    def test_folders_are_put_aside_or_purged(self):
        first, second = self.make("one/a.txt"), self.make("two/a.txt")
        (done,) = self.worker.clean(self.entry(paths=[str(first.parent)]), "user")
        self.assertEqual((done["state"], done["title"]), (journal.STASHED, "Sample"))
        (done,) = self.worker.clean(self.entry(paths=[str(second.parent)], final=True), "user")
        self.assertEqual(done["state"], journal.GONE)

    def test_what_cannot_be_deleted(self):
        for bad in ({"verdict": "keep"}, {"kind": "info"}, {"paths": [str(self.box / "missing")]}):
            with self.subTest(bad=bad), self.assertRaises(remove.Refused):
                self.worker.clean(self.entry(**bad), "user")

    def test_running_owner_blocks_and_brooms_sweep(self):
        self.make("old.tmp", 50)
        item = self.entry(kind="broom", brooms=[{"folder": str(self.box)}], blockers=["game"])
        with (
            mock.patch.object(work.running, "program_paths", return_value=["C:\\x\\Game.exe"]),
            self.assertRaises(remove.InUse),
        ):
            self.worker.clean(item, "user")
        with mock.patch.object(guard, "check_cache", return_value=guard.OK):
            (done,) = self.worker.clean({**item, "blockers": []}, "user")
        self.assertEqual((done["size"], done["left_over"]), (50, 0))
        self.assertEqual(self.log.parts(done["id"])[0]["path"], str(self.box / "old.tmp"))

    def test_answers_of_the_helper_reach_the_log(self):
        self.answer = {"freed": 9, "files": 1, "parts": [["C:\\x", 9]], "left": 1}
        (done,) = self.worker.clean(self.entry(admin=True), "user")
        self.assertEqual(self.orders, [{"action": "storage", "item": "sample"}])
        self.assertEqual((done["size"], done["left_over"]), (9, 1))
        self.answer = {"error": "denied"}
        with self.assertRaises(remove.Refused):
            self.worker.clean(self.entry(admin=True), "user")


class ElevatedTest(Sandbox):
    """The part that runs with administrator rights, here without them and in the sandbox."""

    def run_item(self, item):
        with (
            mock.patch.object(work.items, "shipped", return_value=item and {"verdict": "free", "admin": True, **item}),
            mock.patch.object(winfs, "enable_backup_rights"),
        ):
            return work.elevated("sample")

    def test_deletes_listed_folders(self):
        path = self.make("gone/file.txt", 30).parent
        answer = self.run_item({"kind": "folder", "paths": [str(path)]})
        self.assertEqual((answer["freed"], answer["files"], answer["left"]), (30, 1, 0))
        self.assertFalse(path.exists())

    def test_refuses_windows_running_programs_and_unknown_entries(self):
        self.assertEqual(self.run_item({"kind": "folder", "paths": [WINDOWS]}), {"error": "system"})
        path = self.make("game/game.exe").parent
        with mock.patch.object(work.running, "running_inside", return_value=["game.exe"]):
            self.assertEqual(self.run_item({"kind": "folder", "paths": [str(path)]}), {"error": "in-use"})
        self.assertTrue(path.exists())
        self.assertEqual(self.run_item(None), {"error": "not-allowed"})
        self.assertEqual(self.run_item({"kind": "folder", "admin": False}), {"error": "not-allowed"})

    def test_sweeps_caches(self):
        self.make("cache/old.tmp", 20)
        with mock.patch.object(guard, "check_cache", return_value=guard.OK):
            answer = self.run_item({"kind": "broom", "brooms": [{"folder": str(self.box / "cache")}]})
        self.assertEqual((answer["freed"], answer["left"]), (20, 0))

    def test_own_list_cannot_smuggle_anything_in(self):
        path = self.make("mine/file.txt").parent
        entry = {"id": "evil", "kind": "folder", "verdict": "free", "admin": True, "paths": [str(path)]}
        store.save(items.own_file(self.data), {"items": [entry]})
        self.assertEqual(work.elevated("evil"), {"error": "not-allowed"})
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
