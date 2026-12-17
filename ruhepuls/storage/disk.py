"""Reads the measurements of the drives and keeps them up to date after every deletion."""

from __future__ import annotations

import ntpath
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .scan import parent_of


class Disk:
    """One database per drive: `drive-C.db`, `drive-D.db` ..."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.held = threading.local()  # connection of `reading`, per thread

    def file(self, path: str) -> Path:
        return self.folder / f"drive-{ntpath.splitdrive(path)[0][:1].upper()}.db"

    def ready(self, path: str) -> bool:
        return self.file(path).is_file()

    def _open(self, path: str) -> sqlite3.Connection:
        con = sqlite3.connect(self.file(path), timeout=30)
        con.row_factory = sqlite3.Row
        return con

    @contextmanager
    def reading(self, path: str) -> Iterator[None]:
        """Keeps one connection open for many questions. Short, so that a new measurement can
        take the place of the old one afterwards."""
        if not self.ready(path) or getattr(self.held, "file", None):
            yield
            return
        with closing(self._open(path)) as con:
            self.held.file, self.held.con = self.file(path), con
            try:
                yield
            finally:
                self.held.file = None

    @contextmanager
    def _asking(self, path: str) -> Iterator[sqlite3.Connection]:
        if getattr(self.held, "file", None) == self.file(path):
            yield self.held.con
            return
        with closing(self._open(path)) as con:
            yield con

    def scanned_at(self, path: str) -> float:
        if not self.ready(path):
            return 0.0
        with self._asking(path) as con:
            row = con.execute("SELECT value FROM meta WHERE key='scanned_at'").fetchone()
        return float(row["value"]) if row else 0.0

    def entry(self, path: str) -> dict | None:
        if not self.ready(path):
            return None
        with self._asking(path) as con:
            row = con.execute("SELECT * FROM dirs WHERE path=?", (path,)).fetchone()
        return dict(row) if row else None

    def sizes(self, paths: list[str]) -> dict[str, dict]:
        found = {}
        for path in paths:
            row = self.entry(path)
            if row:
                found[path] = {name: row[name] for name in ("size", "files", "newest")}
        return found

    def children(self, path: str) -> dict[str, dict]:
        """Sizes of all direct subfolders, by path."""
        if not self.ready(path):
            return {}
        with self._asking(path) as con:
            rows = con.execute("SELECT path,size,files,newest,denied FROM dirs WHERE parent=?", (path,)).fetchall()
        return {row["path"]: dict(row) for row in rows}

    def files_in(self, folder: str, least: int) -> list[dict]:
        """Big files that lie directly in this folder."""
        if not self.ready(folder):
            return []
        low, high = folder.rstrip("\\") + "\\", folder.rstrip("\\") + "]"  # "]" follows "\"
        with self._asking(folder) as con:
            rows = con.execute(
                "SELECT path,size,mtime AS newest FROM files WHERE path>=? AND path<? AND size>=?",
                (low, high, least),
            ).fetchall()
        return [{**dict(row), "files": 1} for row in rows if "\\" not in row["path"][len(low) :]]

    def big_files(self, drive: str, least: int) -> list[dict]:
        if not self.ready(drive):
            return []
        with closing(self._open(drive)) as con:
            rows = con.execute(
                "SELECT path,size,mtime,ctime FROM files WHERE size>=? ORDER BY size DESC", (least,)
            ).fetchall()
        return [dict(row) for row in rows]

    def forget(self, path: str, size: int, files: int) -> None:
        """Takes something deleted out of the measurement, without measuring everything again."""
        if not self.ready(path):
            return
        with closing(self._open(path)) as con, con:
            row = con.execute("SELECT size,files FROM dirs WHERE path=?", (path,)).fetchone()
            if row:
                size, files = row["size"], row["files"]
            low, high = path + "\\", path + "]"
            for table in ("dirs", "files"):
                con.execute(f"DELETE FROM {table} WHERE path=? OR (path>=? AND path<?)", (path, low, high))
            self._shift(con, parent_of(path), -size, -files)

    def remember(self, path: str, size: int, files: int, newest: float) -> None:
        """Enters something that was brought back."""
        if not self.ready(path):
            return
        with closing(self._open(path)) as con, con:
            if os.path.isdir(path):
                con.execute(
                    "INSERT OR REPLACE INTO dirs VALUES(?,?,?,?,?,?,?,0)",
                    (path, parent_of(path), size, files, newest, size, files),
                )
            else:
                con.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", (path, size, newest, newest))
            self._shift(con, parent_of(path), size, files)

    @staticmethod
    def _shift(con: sqlite3.Connection, folder: str | None, size: int, files: int) -> None:
        while folder:
            con.execute(
                "UPDATE dirs SET size=MAX(0,size+?), files=MAX(0,files+?) WHERE path=?",
                (size, files, folder),
            )
            folder = parent_of(folder)
