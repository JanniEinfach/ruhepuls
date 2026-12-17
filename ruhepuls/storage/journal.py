"""What was deleted, when, by whom, why, and how big was it?"""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

STASHED = "stashed"
GONE = "deleted"
RESTORED = "restored"

SCHEMA = """
CREATE TABLE IF NOT EXISTS actions(
    id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL, title TEXT NOT NULL,
    path TEXT NOT NULL, size INTEGER NOT NULL, files INTEGER NOT NULL, state TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '', store TEXT NOT NULL DEFAULT '', closed_at REAL,
    left_over INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS parts(
    action INTEGER NOT NULL REFERENCES actions(id), path TEXT NOT NULL, size INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS parts_action ON parts(action);
CREATE TABLE IF NOT EXISTS hidden(key TEXT PRIMARY KEY, at REAL NOT NULL);
"""


class Journal:
    """Thin layer over the deletion log."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open()) as con, con:
            con.executescript(SCHEMA)

    def _open(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def add(
        self,
        *,
        actor: str,
        title: str,
        path: str,
        size: int,
        files: int,
        state: str,
        reason: str = "",
        store: str = "",
        left: int = 0,
        at: float | None = None,
        parts: list[tuple[str, int]] | None = None,
    ) -> int:
        with closing(self._open()) as con, con:
            cursor = con.execute(
                "INSERT INTO actions(at,actor,title,path,size,files,state,reason,store,left_over)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (at or time.time(), actor, title, path, size, files, state, reason, store, left),
            )
            con.executemany(
                "INSERT INTO parts VALUES(?,?,?)",
                [(cursor.lastrowid, part, part_size) for part, part_size in parts or []],
            )
            return int(cursor.lastrowid or 0)

    def set_state(self, action_id: int, state: str, left: int = 0) -> None:
        with closing(self._open()) as con, con:
            con.execute(
                "UPDATE actions SET state=?, closed_at=?, left_over=? WHERE id=?",
                (state, time.time(), left, action_id),
            )

    def get(self, action_id: int) -> dict | None:
        with closing(self._open()) as con:
            row = con.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
        return dict(row) if row else None

    def all(self, limit: int = 500) -> list[dict]:
        with closing(self._open()) as con:
            rows = con.execute(
                "SELECT a.*, (SELECT COUNT(*) FROM parts p WHERE p.action=a.id) AS parts"
                " FROM actions a ORDER BY at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def parts(self, action_id: int, limit: int = 300) -> list[dict]:
        with closing(self._open()) as con:
            rows = con.execute(
                "SELECT path,size FROM parts WHERE action=? ORDER BY size DESC LIMIT ?",
                (action_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def stashed(self) -> list[dict]:
        with closing(self._open()) as con:
            rows = con.execute("SELECT * FROM actions WHERE state=? ORDER BY at DESC", (STASHED,)).fetchall()
        return [dict(row) for row in rows]

    def hide(self, key: str) -> None:
        with closing(self._open()) as con, con:
            con.execute("INSERT OR REPLACE INTO hidden VALUES(?,?)", (key, time.time()))

    def unhide(self, key: str) -> None:
        with closing(self._open()) as con, con:
            con.execute("DELETE FROM hidden WHERE key=?", (key,))

    def hidden(self) -> set[str]:
        with closing(self._open()) as con:
            return {row["key"] for row in con.execute("SELECT key FROM hidden")}
