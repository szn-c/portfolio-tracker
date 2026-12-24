"""Baza SQLite: schemat, połączenia i ustawienia."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id        INTEGER PRIMARY KEY,
    number    TEXT UNIQUE,
    name      TEXT NOT NULL,
    type      TEXT NOT NULL DEFAULT 'zwykly' CHECK (type IN ('ike', 'ikze', 'zwykly')),
    currency  TEXT NOT NULL DEFAULT 'PLN'
);

CREATE TABLE IF NOT EXISTS ops (
    id          INTEGER PRIMARY KEY,
    account_id  INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    ext_key     TEXT,
    source      TEXT NOT NULL DEFAULT 'xtb',
    ts          TEXT NOT NULL,
    raw_type    TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL,
    symbol      TEXT,
    qty         REAL,
    price       REAL,
    amount      REAL NOT NULL DEFAULT 0,
    comment     TEXT NOT NULL DEFAULT '',
    position    TEXT,
    UNIQUE (account_id, ext_key)
);
CREATE INDEX IF NOT EXISTS ops_by_time ON ops (account_id, ts);

-- Własne przypisania typów operacji, np. gdy XTB wprowadzi nową nazwę.
CREATE TABLE IF NOT EXISTS type_rules (
    raw_type  TEXT PRIMARY KEY,
    kind      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS instruments (
    symbol       TEXT PRIMARY KEY,
    name         TEXT,
    quote_symbol TEXT,
    currency     TEXT,
    asset_class  TEXT,
    error        TEXT,
    updated_at   TEXT
);

CREATE TABLE IF NOT EXISTS prices (
    symbol  TEXT NOT NULL,
    date    TEXT NOT NULL,
    close   REAL NOT NULL,
    source  TEXT NOT NULL DEFAULT 'yahoo',
    PRIMARY KEY (symbol, date)
);

CREATE TABLE IF NOT EXISTS splits (
    symbol  TEXT NOT NULL,
    date    TEXT NOT NULL,
    ratio   REAL NOT NULL,
    PRIMARY KEY (symbol, date)
);

CREATE TABLE IF NOT EXISTS fx (
    currency  TEXT NOT NULL,
    date      TEXT NOT NULL,
    rate      REAL NOT NULL,
    PRIMARY KEY (currency, date)
);

CREATE TABLE IF NOT EXISTS imports (
    id          INTEGER PRIMARY KEY,
    file_hash   TEXT NOT NULL UNIQUE,
    file_name   TEXT NOT NULL,
    account_id  INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
    imported_at TEXT NOT NULL,
    status      TEXT NOT NULL,
    report      TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "benchmark": "VWCE.DE",
    "risk_free": "4.0",
    "ikze_self_employed": "0",
    "ikze_tax_rate": "12",
    "watch_dir": "",
}


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            if "position" not in {r["name"] for r in conn.execute("PRAGMA table_info(ops)")}:
                conn.execute("ALTER TABLE ops ADD COLUMN position TEXT")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Połączenie z transakcją: zatwierdza po sukcesie, wycofuje po błędzie."""
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()


def get_settings(conn: sqlite3.Connection) -> dict[str, str]:
    stored = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}
    return {**DEFAULT_SETTINGS, **stored}


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
