"""Zapis eksportów XTB do bazy i obserwowanie folderu z plikami."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import sqlite3
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .db import Database, get_settings
from .engine import EPS, Ledger, Market, load_ops
from .xtb import ParsedFile, XtbFormatError, parse_file

log = logging.getLogger(__name__)
TYPE_NAMES = {"ike": "IKE", "ikze": "IKZE", "oki": "OKI", "zwykly": "Rachunek zwykły"}
EXTENSIONS = {".xlsx", ".csv", ".zip"}
MAX_UNPACKED = 100 * 1024 * 1024


class AccountNeeded(ValueError):
    """Plik nie mówi, z którego rachunku pochodzi."""


def unpack(name: str, content: bytes) -> list[tuple[str, bytes]]:
    """XTB pobiera się jako ZIP z osobnym plikiem na rachunek. Inne pliki zwracamy bez zmian."""
    if not name.lower().endswith(".zip"):
        return [(name, content)]
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
        members = [
            m for m in archive.infolist()
            if Path(m.filename).suffix.lower() in (".xlsx", ".csv") and not Path(m.filename).name.startswith(("~$", "."))
        ]
        if sum(m.file_size for m in members) > MAX_UNPACKED:
            raise XtbFormatError("Pliki w archiwum są za duże jak na eksport z XTB.")
        files = [(Path(m.filename).name, archive.read(m)) for m in members]
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise XtbFormatError("Nie udało się otworzyć archiwum ZIP. Pobierz je z XTB jeszcze raz.") from error
    if not files:
        raise XtbFormatError("W archiwum ZIP nie ma plików Excel z XTB.")
    return files


def import_file(
    conn: sqlite3.Connection, name: str, content: bytes, account_id: int | None = None
) -> dict:
    """Wczytuje plik. Operacje już obecne w bazie pomija, więc można importować wielokrotnie."""
    rules = {r["raw_type"]: r["kind"] for r in conn.execute("SELECT raw_type, kind FROM type_rules")}
    parsed = parse_file(name, content, rules)
    account = _account(conn, parsed, account_id)

    known = {r["ext_key"] for r in conn.execute("SELECT ext_key FROM ops WHERE account_id = ?", (account["id"],))}
    added = sum(op.ext_key not in known for op in parsed.ops)
    # Przy powtórce uzupełniamy tylko braki; ręczne zmiany rodzaju operacji zostają.
    conn.executemany(
        """INSERT INTO ops
           (account_id, ext_key, source, ts, raw_type, kind, symbol, qty, price, amount, comment, position)
           VALUES (?, ?, 'xtb', ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (account_id, ext_key) DO UPDATE SET
             qty = COALESCE(ops.qty, excluded.qty),
             price = COALESCE(ops.price, excluded.price),
             position = COALESCE(ops.position, excluded.position)""",
        [
            (account["id"], op.ext_key, op.ts, op.raw_type, op.kind, op.symbol, op.qty, op.price,
             op.amount, op.comment, op.position)
            for op in parsed.ops
        ],
    )
    for symbol in {op.symbol for op in parsed.ops if op.symbol}:
        conn.execute(
            """INSERT INTO instruments (symbol, name, asset_class) VALUES (?, ?, ?)
               ON CONFLICT (symbol) DO UPDATE SET
                 name = COALESCE(excluded.name, instruments.name),
                 asset_class = COALESCE(excluded.asset_class, instruments.asset_class)""",
            (symbol, parsed.names.get(symbol), parsed.asset_classes.get(symbol)),
        )
    # Kurs z raportu jest zapasem na wypadek, gdyby Yahoo nie znało instrumentu.
    conn.executemany(
        "INSERT OR IGNORE INTO prices (symbol, date, close, source) VALUES (?, ?, ?, 'xtb')",
        [(symbol, day, price) for symbol, (day, price) in parsed.quotes.items()],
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
        """Zwraca liczbę wczytanych plików. Świeży plik musi mieć stały rozmiar między przebiegami."""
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
            if time.time() - stat.st_mtime < 10 and self._seen.get(path) != signature:
                self._seen[path] = signature  # świeży plik może się jeszcze pobierać
                continue
            self._done[path] = signature
            if self._import(path):
                imported += 1
        if imported:
            self.on_import()
        return imported

    def _import(self, path: Path) -> bool:
        content = path.read_bytes()
        try:
            files = unpack(path.name, content)
        except XtbFormatError as error:
            self._note(path.name, content, "pominiety", str(error))
            return False
        return any([self._import_one(name, data) for name, data in files])

    def _import_one(self, name: str, content: bytes) -> bool:
        digest = _hash(content)
        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM imports WHERE file_hash = ?", (digest,)).fetchone():
                return False
        try:
            with self.db.connect() as conn:
                import_file(conn, name, content)
            return True
        except AccountNeeded as error:
            self._note(name, content, "rachunek", str(error))
        except XtbFormatError as error:
            self._note(name, content, "pominiety", str(error))
        return False

    def _note(self, name: str, content: bytes, status: str, message: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO imports (file_hash, file_name, imported_at, status, report)
                   VALUES (?, ?, ?, ?, ?)""",
                (_hash(content), name, _now(), status, json.dumps({"warnings": [message]}, ensure_ascii=False)),
            )
