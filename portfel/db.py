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
    type      TEXT NOT NULL DEFAULT 'zwykly',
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
    updated_at   TEXT,
    oki_exempt   INTEGER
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
    "scale_income": "",
    "watch_dir": "",
    "phone_in_background": "1",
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
            if "oki_exempt" not in {r["name"] for r in conn.execute("PRAGMA table_info(instruments)")}:
                conn.execute("ALTER TABLE instruments ADD COLUMN oki_exempt INTEGER")
        self._allow_new_account_types()

    def _allow_new_account_types(self) -> None:
        """Bazy sprzed wersji 0.3 dopuszczały tylko IKE, IKZE i rachunek zwykły.

        SQLite nie umie usunąć takiego warunku, więc tabelę trzeba przepisać. Klucze obce są na
        ten czas wyłączone, inaczej usunięcie starej tabeli skasowałoby operacje.
        """
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'accounts'").fetchone()[0]
            if "CHECK" not in sql:
                return
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """CREATE TABLE accounts_new (
                       id INTEGER PRIMARY KEY, number TEXT UNIQUE, name TEXT NOT NULL,
                       type TEXT NOT NULL DEFAULT 'zwykly', currency TEXT NOT NULL DEFAULT 'PLN')"""
            )
            conn.execute("INSERT INTO accounts_new SELECT id, number, name, type, currency FROM accounts")
            conn.execute("DROP TABLE accounts")
            conn.execute("ALTER TABLE accounts_new RENAME TO accounts")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("Niespójne dane po aktualizacji bazy")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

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
