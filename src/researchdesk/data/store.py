"""SQLite store for data with provenance. One row per (entity, field, period, source)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import astuple, fields
from pathlib import Path

from researchdesk.data.provenance import Datum

_COLUMNS = [f.name for f in fields(Datum)]

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS data (
  {", ".join(f"{c} {'REAL' if c == 'value' else 'TEXT'} NOT NULL" for c in _COLUMNS)},
  PRIMARY KEY (entity, field, period_end, source)
);
CREATE TABLE IF NOT EXISTS prices (
  entity TEXT NOT NULL, date TEXT NOT NULL,
  open REAL, high REAL, low REAL, close REAL NOT NULL, adj_close REAL, volume REAL,
  currency TEXT NOT NULL, source TEXT NOT NULL, source_sha256 TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (entity, date, source)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def put(self, items: Iterable[Datum]) -> int:
        rows = [astuple(d) for d in items]
        placeholders = ", ".join("?" for _ in _COLUMNS)
        self.conn.executemany(
            f"INSERT OR REPLACE INTO data ({', '.join(_COLUMNS)}) VALUES ({placeholders})", rows
        )
        self.conn.commit()
        return len(rows)

    def get(self, entity: str, field: str, source: str | None = None) -> list[Datum]:
        sql = f"SELECT {', '.join(_COLUMNS)} FROM data WHERE entity=? AND field=?"
        args: list[str] = [entity, field]
        if source:
            sql += " AND source=?"
            args.append(source)
        rows = self.conn.execute(sql + " ORDER BY period_end", args).fetchall()
        return [Datum(*r) for r in rows]

    def value(self, entity: str, field: str, period_end: str, source: str) -> float | None:
        row = self.conn.execute(
            "SELECT value FROM data WHERE entity=? AND field=? AND period_end=? AND source=?",
            (entity, field, period_end, source),
        ).fetchone()
        return None if row is None else float(row[0])

    def close(self) -> None:
        self.conn.close()
