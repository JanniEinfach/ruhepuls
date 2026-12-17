"""What the storage pages show: measurement, areas, folders, files, recycle bin and previews."""

import os
import shutil
import sqlite3
import struct
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from helpers import Folder

from ruhepuls.core.paths import HOME, SYSTEM_DRIVE, WINDOWS
from ruhepuls.storage import areas, disk, explorer, guard, items, journal, media, scan, trash, winfs, worker_process
from ruhepuls.storage import service as storage_service
from ruhepuls.storage.service import Problem, Storage

GB, MB = 2**30, 2**20
FILES = SYSTEM_DRIVE + "Program Files"


class Views(Folder):
    def setUp(self):
        super().setUp()
        self.storage = Storage(self.data, lambda _order: {"error": "denied"}, lambda: "en")
        self.target = self.data / "storage" / f"drive-{SYSTEM_DRIVE[0]}.db"

    def measured(self, sizes, loose=()):
        """Pretends that the drive has been measured."""
        totals = scan.roll_up([(path, size, 1, 1.0, False) for path, size in sizes.items()])
        scan.write_db(self.target, SYSTEM_DRIVE, totals, list(loose), {})

    def refusal(self, action):
        with self.assertRaises(Problem) as caught:
            action()
        return caught.exception.code


class ScanTest(Folder):
    def test_measures_a_real_tree(self):
        tree = self.root / "tree"
        for number in range(12):
            self.make(f"tree/folder{number}/file.txt", 100)
        big = self.make("tree/folder1/big.bin", scan.BIG_FILE)
        os.link(big, tree / "folder2" / "second-name.bin")
        target = self.root / "drive.db"
        facts = scan.scan(str(tree), target, workers=2, say=lambda _folders: None)
        self.assertEqual((facts["dirs"], facts["files"], facts["denied"]), (13, 14, 0))
        self.assertEqual(facts["size"], 1200 + scan.BIG_FILE)
        with closing(sqlite3.connect(target)) as con:
            self.assertEqual(dict(con.execute("SELECT ext, files FROM kinds")), {".txt": 12, ".bin": 2})

    def test_missing_folder_counts_as_denied(self):
        self.assertTrue(scan.read_dir(str(self.root / "missing"))[6])

    def test_process_of_its_own_reports_progress(self):
        self.make("tree/a/file.txt", 100)
        notes = []
        target = self.root / "result" / "drive.db"
        worker_process.run(
            str(self.root / "tree"), target, lambda part, text: notes.append((part, text)), lambda: False
        )
        self.assertTrue(target.is_file())
        self.assertEqual(worker_process._folders_last_time(target), 2)

    def test_stopping_and_failing(self):
        process = mock.MagicMock(stdout=[b"10\n", b"20\n"], returncode=1)
        process.__enter__.return_value = process
        target = self.root / "result" / "drive.db"
        with mock.patch.object(worker_process.subprocess, "Popen", return_value=process):
            worker_process.run("Q:\\", target, lambda _part, _text: None, lambda: True)
            process.kill.assert_called_once()
            with self.assertRaises(RuntimeError):
                worker_process.run("Q:\\", target, lambda _part, _text: None, lambda: False)
        self.assertFalse(target.exists())


class DiskTest(Views):
    def test_totals_shrink_after_deleting(self):
        root = SYSTEM_DRIVE
        self.measured(
            {root: 1, root + "a": 10, root + "a\\b": 100, root + "a]c": 1000}, [(root + "a\\b\\big.bin", 99, 7.0, 7.0)]
        )
        store = disk.Disk(self.data / "storage")
        self.assertEqual(store.entry(root)["size"], 1111)
        self.assertEqual(store.big_files(root, 50)[0]["path"], root + "a\\b\\big.bin")
        store.forget(root + "a\\b", 0, 0)
        self.assertEqual((store.entry(root)["size"], store.entry(root + "a")["size"]), (1011, 10))
        self.assertIsNone(store.entry(root + "a\\b"))
        self.assertIsNotNone(store.entry(root + "a]c"))
        self.assertEqual(store.big_files(root, 50), [])

    def test_unmeasured_drives_have_no_data(self):
        store = disk.Disk(self.data / "storage")
        self.assertEqual((store.entry("Q:\\x"), store.children("Q:\\"), store.big_files("Q:\\", 1)), (None, {}, []))
        self.assertEqual((store.files_in("Q:\\", 1), store.scanned_at("Q:\\")), ([], 0.0))
        store.forget("Q:\\x", 1, 1)
        store.remember("Q:\\x", 1, 1, 1.0)


class AreaTest(Views):
    """Areas have to add up: items plus small things are the size of the block."""

    def setUp(self):
        super().setUp()
        self.measured(
            {
                SYSTEM_DRIVE: 0,
                WINDOWS: 40 * GB,
                FILES: 0,
                FILES + "\\Git": 2 * GB,
                FILES + "\\Epic Games": 0,
                FILES + "\\Epic Games\\Example": 90 * GB,
                SYSTEM_DRIVE + "Users": 0,
                HOME: 1 * GB,
                HOME + "\\Project": 1 * GB,
                HOME + "\\Models": 11 * GB,
                HOME + "\\Videos": 80 * GB,
                HOME + "\\small": MB,
                str(self.data / "stash"): 5 * GB,
            },
            [(FILES + "\\big.iso", 60 * MB, 1.0, 1.0), (FILES + "\\Git\\x.bin", GB, 1.0, 1.0)],
        )
        self.stash = str(self.data / "stash")
        self.mine = {"ai": [HOME + "\\Models"]}
        patcher = mock.patch.object(areas, "steam_libraries", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)
        folders = mock.patch.dict(areas.FOLDERS, {"videos": HOME + "\\Videos"})
        folders.start()
        self.addCleanup(folders.stop)

    def test_loose_big_files_are_listed(self):
        names = [file["path"] for file in self.storage.disk.files_in(FILES, 50 * MB)]
        self.assertEqual(names, [FILES + "\\big.iso"])

    def test_areas_add_up(self):
        rows = areas.overview(self.storage.disk, 300 * GB, self.stash, 5 * GB, self.mine)
        sizes = {row["area"]: row["size"] / GB for row in rows}
        self.assertEqual((sizes["games"], sizes["programs"], sizes["videos"], sizes["ai"]), (90, 2, 80, 11))
        self.assertAlmostEqual(sum(sizes.values()), 295, places=3)

    def test_parts_of_an_area(self):
        for name, names, total in (("games", ["Example"], 90), ("programs", ["Git"], 2), ("ai", ["Models"], 11)):
            parts, small = areas.parts_of(self.storage.disk, name, self.stash, self.mine)
            found = [part["path"].rsplit("\\", 1)[-1] for part in parts if not part["path"].endswith(".iso")]
            size = sum(part["size"] for part in parts if not part["path"].endswith(".iso"))
            with self.subTest(name=name):
                self.assertEqual(found, names)
                self.assertAlmostEqual((size + small) / GB, total, places=2)

    def test_area_view(self):
        view = self.storage.area(["windows"])
        self.assertIn(WINDOWS, [row["path"] for row in view["rows"]])
        self.assertEqual(sorted(self.storage.area(["videos", "programs"])["areas"]), ["programs", "videos"])
        self.assertEqual(self.refusal(lambda: self.storage.area(["nonsense"])), "unknown-page")


class ListTest(Views):
    def test_small_things_are_not_worth_a_line(self):
        entry = {"kind": "folder", "verdict": "ask", "title": "x", "what": "x", "paths": [str(self.root)]}
        rows = [{**entry, "id": "big"}, {**entry, "id": "small"}]
        sizes = iter([80 * MB, 2 * MB])
        with (
            mock.patch.object(items, "load", return_value=rows),
            mock.patch.object(items, "steam_games", return_value=[]),
            mock.patch.object(self.storage, "_size", side_effect=lambda _paths: next(sizes)),
        ):
            todo = self.storage.todo()
        self.assertEqual([row["id"] for row in todo["rows"]], ["big"])
        self.assertFalse(todo["counting"])

    def test_recently_played_games_stay(self):
        games = [
            {"id": "steam-1", "name": "Now", "played": int(storage_service.time.time()), "paths": ["x"]},
            {"id": "steam-2", "name": "Never", "played": 0, "paths": ["x"]},
        ]
        with (
            mock.patch.object(items, "load", return_value=[]),
            mock.patch.object(items, "steam_games", return_value=games),
            mock.patch.object(self.storage, "_size", return_value=GB),
        ):
            verdicts = {row["title"]: row["verdict"] for row in self.storage.todo()["rows"]}
        self.assertEqual(verdicts, {"Now": "keep", "Never": "ask"})

    def test_keeping_hides_an_entry(self):
        self.storage.log.hide("steam-1")
        self.assertEqual(self.storage.log.hidden(), {"steam-1"})
        self.storage.log.unhide("steam-1")
        self.assertEqual(self.storage.log.hidden(), set())

    def test_brooms_are_measured_in_the_background(self):
        with (
            mock.patch.object(storage_service, "sweep", return_value=mock.Mock(freed=60 * MB)),
            mock.patch.object(trash, "content", return_value=[{"size": 70 * MB}]),
        ):
            self.storage.measure_brooms()
        self.assertEqual(self.storage.brooms["recycle-bin"], 70 * MB)
        self.assertEqual(self.storage.brooms["temp"], 60 * MB)


class FolderViewTest(Views):
    def test_content_of_a_folder(self):
        self.make("box/sub/a.txt", 5)
        self.make("box/big.bin", 2000)
        view = self.storage.folder(str(self.root / "box"))
        self.assertEqual([row["name"] for row in view["rows"]], ["big.bin", "sub"])
        self.assertTrue(all(row["allowed"] for row in view["rows"]))
        self.assertEqual(view["parent"], str(self.root))

    def test_refusals(self):
        self.assertEqual(self.refusal(lambda: self.storage.folder(str(self.root / "missing"))), "guard.gone")
        self.assertEqual(self.refusal(lambda: self.storage.folder("C:\\Users\\..\\Windows")), "guard.invalid")

    def test_windows_is_locked(self):
        rows = {row["path"].lower(): row for row in self.storage.folder(SYSTEM_DRIVE)["rows"]}
        self.assertEqual(rows[WINDOWS.lower()]["reason"], "system")

    def test_large_files_can_be_filtered(self):
        film = self.make("big film.mp4")
        self.measured({}, [(str(film), 30 * MB, 1.0, 1.0), (WINDOWS + "\\x.mp4", 40 * MB, 1.0, 1.0)])
        found = self.storage.files({"kind": "videos", "days": "90", "text": "FILM"})
        self.assertEqual([row["path"] for row in found["rows"]], [str(film)])
        self.assertEqual(self.storage.files({"kind": "music"})["count"], 0)
        self.assertEqual(self.storage.files({})["count"], 1)  # Windows stays out of it

    def test_explanations(self):
        known = items.hints(self.data)
        disk_file = items.expand("%LOCALAPPDATA%\\Docker\\wsl\\disk\\docker_data.vhdx")
        self.assertIn("Docker", explorer.belongs_to(disk_file, known)["en"])
        self.assertIsNone(explorer.belongs_to(HOME + "\\Videos\\a.mp4", known))


class ChangeTest(Views):
    def test_delete_restore_and_empty(self):
        path = self.make("box/sub/a.txt", 7)
        self.measured({str(self.root / "box"): 30, str(self.root / "box" / "sub"): 7})
        (done,) = self.storage.delete_paths([str(path.parent)])["done"]
        self.assertFalse(path.exists())
        self.assertEqual(self.storage.state()["stash"], {"size": 7, "count": 1})
        self.assertEqual(self.storage.disk.entry(str(self.root / "box"))["size"], 30)
        self.storage.restore(done["id"])
        self.assertTrue(path.exists())
        self.assertEqual(self.storage.disk.entry(str(self.root / "box"))["size"], 37)
        self.storage.delete_paths([str(path.parent)])
        self.assertEqual(self.storage.empty_stash(None)["freed"], 7)
        self.assertEqual([entry["state"] for entry in self.storage.log.all()], [journal.GONE, journal.RESTORED])

    def test_one_bad_file_does_not_stop_the_rest(self):
        good = self.make("good.txt")
        result = self.storage.delete_paths([str(good), WINDOWS + "\\explorer.exe"])
        self.assertEqual((len(result["done"]), result["failed"][0]["code"]), (1, "guard.system"))
        self.assertEqual(self.refusal(lambda: self.storage.delete_paths([WINDOWS])), "guard.system")
        self.assertEqual(self.refusal(lambda: self.storage.delete_paths([])), "nothing-chosen")
        self.assertEqual(self.refusal(lambda: self.storage.delete_item("nothing")), "guard.gone")

    def test_emptying_the_recycle_bin_is_logged(self):
        rows = [{"path": "C:\\old.txt", "size": 5, "files": 1}]
        with (
            mock.patch.object(trash, "content", side_effect=[rows, []]),
            mock.patch.object(trash, "empty") as emptied,
        ):
            (done,) = self.storage.delete_item("recycle-bin")["done"]
        emptied.assert_called_once()
        self.assertEqual((done["size"], done["actor"], done["title"]), (5, "user", "Recycle bin"))


class TrashTest(Folder):
    def note(self, name, old_place, version=2):
        text = old_place.encode("utf-16-le")
        data = struct.pack("<qqq", version, 5, 0)
        data += struct.pack("<i", len(old_place) + 1) + text + b"\0\0" if version == 2 else text.ljust(520, b"\0")
        self.make(f"S-1-5-21-1/$I{name}").write_bytes(data)

    def test_lists_old_places_by_size(self):
        self.note("AAA.txt", "C:\\old\\small.txt")
        self.make("S-1-5-21-1/$RAAA.txt", 5)
        self.note("BBB", "C:\\old\\big", version=1)
        self.make("S-1-5-21-1/$RBBB/x.bin", 50)
        self.note("CCC", "C:\\old\\already gone")
        with mock.patch.object(trash, "BIN", self.root):
            rows = [(row["path"], row["size"]) for row in trash.content()]
        self.assertEqual(rows, [("C:\\old\\big", 50), ("C:\\old\\small.txt", 5)])

    def test_emptying_reports_windows_errors(self):
        for code, fails in ((0, False), (-2147418113, False), (-2147024891, True)):
            shell = mock.Mock()
            shell.shell32.SHEmptyRecycleBinW.return_value = code
            with self.subTest(code=code), mock.patch.object(trash.ctypes, "windll", shell):
                if fails:
                    self.assertRaises(OSError, trash.empty)
                else:
                    trash.empty()


@unittest.skipUnless(media.tool("ffmpeg"), "ffmpeg is not installed")
class PreviewTest(Folder):
    def test_film_gets_a_strip_of_three_pictures(self):
        film = self.root / "films" / "test.mp4"
        film.parent.mkdir()
        source = ["-f", "lavfi", "-i", "testsrc=s=644x364:d=3", "-pix_fmt", "yuv420p"]
        subprocess.run([media.tool("ffmpeg"), "-v", "error", *source, str(film)], check=True)
        previews = media.Previews(self.root / "pictures")
        picture = previews.picture(str(film))
        self.assertGreater(picture.stat().st_size, 1000)
        self.assertEqual(previews.picture(str(film)), picture)
        with mock.patch.object(explorer, "video_places", return_value=[str(self.root)]):
            (row,) = explorer.videos(media.Previews(self.root / "pictures"), self.data)
        self.assertEqual((row["group"], round(row["seconds"])), ("films", 3))

    def test_broken_film_has_no_picture(self):
        previews = media.Previews(self.root / "pictures")
        film = str(self.make("broken.mp4"))
        self.assertIsNone(previews.picture(film))
        self.assertIsNone(previews.picture(film))


class ToolTest(Folder):
    def test_missing_tool(self):
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertIsNone(media.tool("no-such-tool"))

    def test_preview_index_survives_damage(self):
        folder = self.root / "pictures"
        folder.mkdir()
        (folder / "videos.json").write_text("broken")
        self.assertEqual(media.Previews(folder).known, {})

    def test_backup_rights_need_an_administrator(self):
        if winfs.is_admin():
            self.skipTest("runs as administrator")
        with self.assertRaises(OSError):
            winfs.enable_backup_rights()

    def test_stash_is_on_the_same_drive(self):
        self.assertEqual(guard.stash_dir(str(self.data)), self.data / "stash")
        self.assertEqual(guard.stash_dir("Q:\\x"), Path("Q:\\Ruhepuls-Stash"))


if __name__ == "__main__":
    unittest.main()
