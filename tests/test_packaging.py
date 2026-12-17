"""Release files and the place where data is kept."""

import hashlib
import os
import re
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from helpers import ROOT, Folder

sys.path.insert(0, str(ROOT / "tools"))

import build
import make_docs

from ruhepuls import VERSION
from ruhepuls.core import paths


class BuildTest(Folder):
    def test_release_files_and_checksums(self):
        sums = build.build("owner/name", self.root / "dist")
        self.assertEqual(sorted(sums), ["install.ps1", f"ruhepuls-{VERSION}.zip"])
        for name, digest in sums.items():
            self.assertEqual(hashlib.sha256((self.root / "dist" / name).read_bytes()).hexdigest(), digest)
        script = (self.root / "dist" / "install.ps1").read_bytes()
        self.assertTrue(script.startswith(build.BOM))
        self.assertIn(sums[f"ruhepuls-{VERSION}.zip"].encode(), script)
        self.assertNotIn(b"@REPOSITORY@", script)

    def test_same_files_give_the_same_zip(self):
        first, second = (build.build("owner/name", self.root / name) for name in ("one", "two"))
        self.assertEqual(first, second)
        with zipfile.ZipFile(self.root / "one" / f"ruhepuls-{VERSION}.zip") as archive:
            traits = {(entry.compress_type, entry.date_time, entry.create_system) for entry in archive.infolist()}
        self.assertEqual(traits, {(zipfile.ZIP_STORED, build.EPOCH, 0)})  # nothing depends on the PC

    def test_zip_holds_the_program_and_nothing_private(self):
        build.build("owner/name", self.root / "dist")
        with zipfile.ZipFile(self.root / "dist" / f"ruhepuls-{VERSION}.zip") as archive:
            names = archive.namelist()
            texts = b"".join(archive.read(name) for name in names if not name.endswith(".ico"))
        for wanted in (
            "start.py",
            "uninstall.ps1",
            "ruhepuls/server.py",
            "ruhepuls/web/index.html",
            "ruhepuls/texts/de.json",
        ):
            self.assertIn(wanted, names)
        self.assertFalse(
            [name for name in names if "__pycache__" in name or name.startswith(("tests", "data", "STATUS"))]
        )
        user = os.environ.get("USERNAME", "").encode()
        if len(user) > 3:
            self.assertNotIn(user.lower(), texts.lower())

    def test_repository_must_look_like_one(self):
        with self.assertRaises(SystemExit):
            build.build("https://evil.example", self.root / "dist")


class DocumentTest(unittest.TestCase):
    def test_list_of_settings_matches_the_program(self):
        written = make_docs.TARGET.read_text(encoding="utf-8")
        self.assertEqual(written, make_docs.document(), "run: python tools/make_docs.py")

    def test_links_between_documents_lead_somewhere(self):
        for path in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]:
            if path.name == "STATUS.local.md":
                continue
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\((?!https?:|#|mailto:)([^)#]+)", text):
                with self.subTest(document=path.name, target=target):
                    self.assertTrue((path.parent / target).exists())

    def test_protection_is_only_ever_switched_on(self):
        """Looks at every setting the program knows, on very different PCs."""
        defaults = {
            (value["root"], value["path"], value["name"]): value["default"] or {"absent": True}
            for entry in make_docs.defaults.entries()
            if entry.get("security")
            for value in entry["values"]
        }
        touched = 0
        for setting in make_docs.everything().values():
            for step in setting.steps:
                spot = tuple(step.target.get(name) for name in ("root", "path", "name"))
                if step.kind == "registry" and spot in defaults:
                    touched += 1
                    self.assertTrue(setting.security, setting.id)
                    self.assertEqual(step.after, defaults[spot], setting.id)
        self.assertGreater(touched, 10)


class StartTest(Folder):
    def test_a_failed_start_speaks_up(self):
        import start

        with (
            mock.patch("ruhepuls.server.serve", side_effect=RuntimeError("broken on purpose")),
            mock.patch("ctypes.windll.user32.MessageBoxW") as box,
            mock.patch("tempfile.gettempdir", return_value=str(self.root)),
        ):
            self.assertEqual(start.main([]), 1)
        self.assertIn("ruhepuls-start.log", box.call_args.args[1])
        self.assertIn("broken on purpose", (self.root / "ruhepuls-start.log").read_text(encoding="utf-8"))


class InstallerTest(unittest.TestCase):
    def test_batch_file_survives_every_user_name(self):
        """cmd.exe reads batch files in the old code page, so the real path must not be in there."""
        script = (ROOT / "installer" / "install.ps1").read_text(encoding="utf-8-sig")
        block = script[script.index("$base = ") : script.index("-Encoding Ascii")]
        self.assertIn("%LOCALAPPDATA%", block)
        self.assertNotIn("$Target", block)

    def test_umlauts_arrive_in_windows_powershell(self):
        for path in (ROOT / "installer").glob("*.ps1"):
            content = path.read_bytes()
            self.assertTrue(content.startswith(build.BOM), path.name)
            self.assertNotIn("\ufffd", content.decode("utf-8-sig"), path.name)


class PlaceTest(Folder):
    def test_where_data_is_kept(self):
        self.assertEqual(paths.data_dir(), self.data)
        with mock.patch.dict(os.environ, {"RUHEPULS_DATA": ""}), mock.patch.object(paths, "ROOT", self.root):
            self.assertEqual(paths.data_dir(), self.root / "data")  # portable
            self.data.rename(self.root / "elsewhere")
            self.assertEqual(paths.data_dir(), Path(paths.LOCAL) / "Ruhepuls")


if __name__ == "__main__":
    unittest.main()
