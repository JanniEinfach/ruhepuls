"""What was changed, when, from what to what, and whether it was undone."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS changes(
    id INTEGER PRIMARY KEY, at REAL NOT NULL, batch TEXT NOT NULL, setting TEXT NOT NULL,
    text TEXT NOT NULL, module TEXT NOT NULL, risk TEXT NOT NULL, restart TEXT NOT NULL,
    facts TEXT NOT NULL, steps TEXT NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL,
    restore_point TEXT, undone_at REAL);
CREATE TABLE IF NOT EXISTS measurements(
    id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
    context TEXT NOT NULL, result TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS measurements_kind ON measurements(kind, at DESC);
"""
JSON_FIELDS = ("facts", "steps", "restore_point", "context", "result")


class History:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open()) as con, con:
            con.executescript(SCHEMA)

    def _open(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def _rows(self, query: str, values: tuple = ()) -> list[dict[str, Any]]:
        with closing(self._open()) as con:
            return [_unpack(row) for row in con.execute(query, values).fetchall()]

    # ------------------------------------------------------------------ changes

    def add_change(self, batch: str, result: dict[str, Any], restore_point: Any) -> int:
        row = (
            time.time(),
            batch,
            result["id"],
            result["text"],
            result["module"],
            result["risk"],
            result["restart"],
            json.dumps(result["facts"], ensure_ascii=False),
            json.dumps(result["steps"], ensure_ascii=False),
            result["status"],
            "; ".join(filter(None, [result["error"], *result.get("rollback_errors", [])])),
            json.dumps(restore_point),
        )
        with closing(self._open()) as con, con:
            cursor = con.execute(
                "INSERT INTO changes(at,batch,setting,text,module,risk,restart,facts,steps,status,error,"
                "restore_point) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                row,
            )
            return int(cursor.lastrowid or 0)

    def changes(self, limit: int = 300) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM changes ORDER BY at DESC, id DESC LIMIT ?", (limit,))

    def change(self, change_id: int) -> dict[str, Any] | None:
        return next(iter(self._rows("SELECT * FROM changes WHERE id=?", (change_id,))), None)

    def mark_undone(self, change_id: int) -> None:
        with closing(self._open()) as con, con:
            con.execute("UPDATE changes SET status='undone', undone_at=? WHERE id=?", (time.time(), change_id))

    def waiting_for_reboot(self, boot: float) -> list[dict[str, Any]]:
        """Changes (and undos) since the last start that only work after a restart."""
        return self._rows(
            "SELECT * FROM changes WHERE restart='reboot' AND status IN ('applied','undone')"
            " AND MAX(at, COALESCE(undone_at,0)) > ?",
            (boot,),
        )

    # ------------------------------------------------------------------ measurements

    def add_measurement(self, kind: str, label: str, context: dict, result: dict) -> int:
        row = (time.time(), kind, label[:120], json.dumps(context), json.dumps(result))
        with closing(self._open()) as con, con:
            cursor = con.execute("INSERT INTO measurements(at,kind,label,context,result) VALUES(?,?,?,?,?)", row)
            return int(cursor.lastrowid or 0)

    def measurements(self, kind: str = "", limit: int = 60) -> list[dict[str, Any]]:
        where, values = ("WHERE kind=?", (kind, limit)) if kind else ("", (limit,))
        # `where` is one of two fixed texts, the values are passed separately
        return self._rows(f"SELECT * FROM measurements {where} ORDER BY at DESC LIMIT ?", values)  # noqa: S608

    def measurement(self, entry: int) -> dict[str, Any] | None:
        return next(iter(self._rows("SELECT * FROM measurements WHERE id=?", (entry,))), None)

    def delete_measurement(self, entry: int) -> None:
        with closing(self._open()) as con, con:
            con.execute("DELETE FROM measurements WHERE id=?", (entry,))


def _unpack(row: sqlite3.Row) -> dict[str, Any]:
    return {
        name: json.loads(row[name]) if name in JSON_FIELDS and row[name] is not None else row[name]
        for name in row.keys()  # noqa: SIM118 - iterating a Row yields values
    }
