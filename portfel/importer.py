"""Zapis eksportów XTB do bazy i obserwowanie folderu z plikami."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .db import Database, get_settings
from .engine import EPS, Ledger, Market, load_ops
from .xtb import ParsedFile, XtbFormatError, parse_file

log = logging.getLogger(__name__)
TYPE_NAMES = {"ike": "IKE", "ikze": "IKZE", "zwykly": "Rachunek zwykły"}
EXTENSIONS = {".xlsx", ".csv"}


class AccountNeeded(ValueError):
    """Plik nie mówi, z którego rachunku pochodzi."""


def import_file(
    conn: sqlite3.Connection, name: str, content: bytes, account_id: int | None = None
) -> dict:
    """Wczytuje plik. Operacje już obecne w bazie pomija, więc można importować wielokrotnie."""
    rules = {r["raw_type"]: r["kind"] for r in conn.execute("SELECT raw_type, kind FROM type_rules")}
    parsed = parse_file(name, content, rules)
    account = _account(conn, parsed, account_id)

    added = 0
    for op in parsed.ops:
        cursor = conn.execute(
            """INSERT OR IGNORE INTO ops
               (account_id, ext_key, source, ts, raw_type, kind, symbol, qty, price, amount, comment)
               VALUES (?, ?, 'xtb', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (account["id"], op.ext_key, op.ts, op.raw_type, op.kind, op.symbol, op.qty, op.price,
             op.amount, op.comment),
        )
        added += cursor.rowcount
    for symbol in {op.symbol for op in parsed.ops if op.symbol}:
        conn.execute(
            """INSERT INTO instruments (symbol, name) VALUES (?, ?)
               ON CONFLICT (symbol) DO UPDATE SET name = COALESCE(instruments.name, excluded.name)""",
            (symbol, parsed.names.get(symbol)),
        )

    days = sorted(op.ts[:10] for op in parsed.ops)
    report = {
        "file": name,
        "account_id": account["id"],
        "account": account["name"],
        "found": len(parsed.ops),
        "added": added,
        "skipped": len(parsed.ops) - added,
        "from": days[0] if days else None,
        "to": days[-1] if days else None,
        "warnings": parsed.warnings + _compare_positions(conn, account["id"], parsed),
    }
    conn.execute(
        """INSERT INTO imports (file_hash, file_name, account_id, imported_at, status, report)
           VALUES (?, ?, ?, ?, 'ok', ?)
           ON CONFLICT (file_hash) DO UPDATE SET
             account_id = excluded.account_id, imported_at = excluded.imported_at,
             status = 'ok', report = excluded.report""",
        (_hash(content), name, account["id"], _now(), json.dumps(report, ensure_ascii=False)),
    )
    return report


def _account(conn: sqlite3.Connection, parsed: ParsedFile, account_id: int | None) -> sqlite3.Row:
    if account_id is not None:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            raise AccountNeeded("Nie ma takiego rachunku.")
        if parsed.account_number and row["number"] and parsed.account_number != row["number"]:
            raise AccountNeeded(
                f"Plik dotyczy rachunku {parsed.account_number}, a wybrany jest {row['number']}."
            )
        if parsed.account_number and not row["number"]:
            conn.execute(
                "UPDATE accounts SET number = ? WHERE id = ?", (parsed.account_number, account_id)
            )
        return row
    if not parsed.account_number:
        raise AccountNeeded("W pliku nie ma numeru rachunku. Wskaż rachunek i wczytaj plik ponownie.")
    query = "SELECT * FROM accounts WHERE number = ?"
    row = conn.execute(query, (parsed.account_number,)).fetchone()
    if row is None:
        kind = parsed.account_type or "zwykly"
        conn.execute(
            "INSERT INTO accounts (number, name, type, currency) VALUES (?, ?, ?, ?)",
            (parsed.account_number, TYPE_NAMES[kind], kind, parsed.currency or "PLN"),
        )
        row = conn.execute(query, (parsed.account_number,)).fetchone()
    return row


def _compare_positions(conn: sqlite3.Connection, account_id: int, parsed: ParsedFile) -> list[str]:
    """Porównuje sztuki wyliczone z historii z arkuszem otwartych pozycji, jeśli plik go ma."""
    if parsed.open_volumes is None:
        return []
    ledger = Ledger()
    for op in load_ops(conn, [account_id], Market.load(conn)):
        ledger.apply(op)
    computed = ledger.quantities()
    messages = []
    for symbol in sorted(computed.keys() | parsed.open_volumes.keys()):
        ours, theirs = computed.get(symbol, 0.0), parsed.open_volumes.get(symbol, 0.0)
        if abs(ours - theirs) > max(EPS, 1e-4 * max(ours, theirs)):
            messages.append(
                f"{symbol}: z historii wychodzi {ours:g} szt., a XTB pokazuje {theirs:g} szt. "
                "Sprawdź, czy eksport obejmuje cały okres od założenia rachunku."
            )
    return messages


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


class FolderWatcher:
    """Co kilkanaście sekund szuka nowych eksportów w folderze i sam je wczytuje."""

    def __init__(self, db: Database, default_dir: Path, on_import=lambda: None, interval: float = 15):
        self.db = db
        self.default_dir = default_dir
        self.on_import = on_import
        self.interval = interval
        self.stop = threading.Event()
        self._seen: dict[Path, tuple[int, int]] = {}
        self._done: dict[Path, tuple[int, int]] = {}

    def directory(self) -> Path:
        with self.db.connect() as conn:
            chosen = get_settings(conn)["watch_dir"]
        return Path(chosen).expanduser() if chosen else self.default_dir

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="folder").start()

    def _loop(self) -> None:
        while not self.stop.is_set():
            try:
                self.scan()
            except Exception:
                log.exception("Nie udało się sprawdzić folderu z eksportami")
            self.stop.wait(self.interval)

    def scan(self) -> int:
        """Zwraca liczbę wczytanych plików. Plik musi mieć stały rozmiar między przebiegami."""
        directory = self.directory()
        if not directory.is_dir():
            return 0
        imported = 0
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() not in EXTENSIONS or path.name.startswith(("~$", ".")):
                continue
            stat = path.stat()
            signature = (stat.st_size, stat.st_mtime_ns)
            if self._done.get(path) == signature:
                continue
            if self._seen.get(path) != signature:
                self._seen[path] = signature  # może się jeszcze pobierać
                continue
            self._done[path] = signature
            if self._import(path):
                imported += 1
        if imported:
            self.on_import()
        return imported

    def _import(self, path: Path) -> bool:
        content = path.read_bytes()
        digest = _hash(content)
        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM imports WHERE file_hash = ?", (digest,)).fetchone():
                return False
        try:
            with self.db.connect() as conn:
                import_file(conn, path.name, content)
            return True
        except AccountNeeded as error:
            status, message = "rachunek", str(error)
        except XtbFormatError as error:
            status, message = "pominiety", str(error)
        with self.db.connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO imports (file_hash, file_name, imported_at, status, report)
                   VALUES (?, ?, ?, ?, ?)""",
                (digest, path.name, _now(), status, json.dumps({"warnings": [message]}, ensure_ascii=False)),
            )
        return False
