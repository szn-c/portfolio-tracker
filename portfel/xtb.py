"""Odczyt eksportu historii rachunku z XTB (xStation: Historia -> Eksport).

XTB zmieniało układ tego pliku, dlatego nic tu nie zależy od numeru wiersza ani od
nazwy arkusza. Szukamy wiersza nagłówka po znaczeniu kolumn, a wszystko, czego nie
da się zrozumieć, trafia do raportu zamiast po cichu znikać.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import warnings
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from openpyxl import load_workbook

KINDS = {
    "deposit": "Wpłata",
    "withdrawal": "Wypłata",
    "transfer": "Przelew między rachunkami",
    "transfer_in": "Przeniesienie z innej instytucji",
    "buy": "Kupno",
    "sell": "Sprzedaż",
    "shares": "Zmiana liczby sztuk",
    "dividend": "Dywidenda",
    "tax": "Podatek",
    "interest": "Odsetki",
    "interest_tax": "Podatek od odsetek",
    "fee": "Opłata lub prowizja",
    "result": "Wynik z zamknięcia",
    "other": "Inna",
}

ASSET_CLASSES = {"STOCK": "Akcje", "ETF": "ETF"}

COLUMNS = {
    "id": ("id", "operation id", "identyfikator", "nr operacji"),
    "type": ("type", "typ", "operation type", "typ operacji", "rodzaj"),
    "time": ("time", "date", "czas", "data", "data i czas", "date and time"),
    "comment": ("comment", "komentarz", "opis", "description"),
    "symbol": ("symbol", "ticker"),
    "name": ("instrument", "instrument name", "nazwa", "nazwa instrumentu"),
    "amount": ("amount", "kwota"),
    "volume": ("volume", "wolumen", "wielkość", "liczba"),
    "open_price": ("open price", "cena otwarcia"),
    "price": ("current price", "market price", "cena rynkowa", "aktualna cena"),
    "category": ("category", "kategoria"),
    "product": ("product", "produkt"),
    "position": ("position id", "position", "instrument/position", "numer pozycji"),
    "open_time": ("open time", "czas otwarcia"),
    "close_price": ("close price", "cena zamknięcia"),
    "close_time": ("close time", "close time (utc)", "czas zamknięcia"),
}

TRADE = re.compile(
    # "OPEN BUY 10 @ 4.58", "CLOSE BUY 3/10 @ 4.58", a od listopada 2026 "OPEN BUY CDR.PL 10 @ 4.58"
    r"\b(OPEN|CLOSE)\s+(BUY|SELL)\s+(?:\S+\.[A-Z]{2,4}(?:_\d+)?\s+)?"
    r"([\d.,]+)(?:\s*/\s*[\d.,]+)?\s*@\s*([\d.,]+)",
    re.IGNORECASE,
)
TICKER = re.compile(r"^[A-Z0-9_\-]+\.[A-Z]{2}(?:_\d+)?$")
INTERNAL_TRANSFER = re.compile(r"\btransfer (in|out) operation\b", re.IGNORECASE)
CURRENCIES = ("PLN", "EUR", "USD", "GBP", "CZK", "CHF")
ACCOUNT_NUMBER = re.compile(r"(?<!\d)(\d{6,10})(?!\d)")


class XtbFormatError(ValueError):
    """Plik nie wygląda na eksport operacji gotówkowych z XTB."""


@dataclass
class ParsedOp:
    ext_key: str
    ts: str
    raw_type: str
    kind: str
    symbol: str | None
    qty: float | None
    price: float | None
    amount: float
    comment: str
    position: str | None = None  # numer pozycji w XTB, łączy sprzedaż z zakupem


@dataclass
class ParsedFile:
    ops: list[ParsedOp] = field(default_factory=list)
    account_number: str | None = None
    account_type: str | None = None
    currency: str | None = None
    names: dict[str, str] = field(default_factory=dict)
    asset_classes: dict[str, str] = field(default_factory=dict)
    open_volumes: dict[str, float] | None = None
    quotes: dict[str, tuple[str, float]] = field(default_factory=dict)  # symbol: (dzień, kurs)
    warnings: list[str] = field(default_factory=list)


def classify(raw_type: str, comment: str = "") -> str:
    """Rodzaj operacji na podstawie nazwy z XTB. Kolejność warunków ma znaczenie."""
    t = raw_type.lower()
    if INTERNAL_TRANSFER.search(comment):
        return "transfer"  # np. "IKE deposit" z minusem na rachunku, z którego wyszły pieniądze

    def has(*words: str) -> bool:
        return any(w in t for w in words)

    if has("interest", "odset"):
        return "interest_tax" if has("tax", "podat") else "interest"
    if has("withhold", "u źródła"):
        return "tax"
    if has("divid", "dywid"):
        return "tax" if has("tax", "podat") else "dividend"
    if has("commission", "prowiz", "fee", "opłat", "swap", "rollover", "stamp"):
        return "fee"
    if has("tax", "podat"):
        return "tax"
    if has("purchase", "zakup", "kupno"):
        return "buy"
    if has("sale", "sell", "sprzeda"):
        return "sell"
    if has("withdraw", "wypłat"):
        return "withdrawal"
    if has("deposit", "wpłat", "depozyt"):
        return "deposit"
    if has("transfer", "przelew"):
        return "transfer"
    if has("close trade", "profit", "zamknięci"):
        return "result"
    trade = TRADE.search(comment)
    if trade and has("stock", "etf", "akcj"):
        return "buy" if trade.group(1).upper() == "OPEN" else "sell"
    return "other"


def parse_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[\s\u00a0\u202f]", "", str(value))
    if "," in text and "." in text:
        # Ostatni separator jest dziesiętny, wcześniejsze rozdzielają tysiące.
        thousands = "," if text.rfind(".") > text.rfind(",") else "."
        text = text.replace(thousands, "")
    text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_time(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0).isoformat(sep=" ")
    if isinstance(value, date):
        return f"{value.isoformat()} 00:00:00"
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 30000 < value < 80000:
        moment = datetime(1899, 12, 30) + timedelta(days=float(value))
        return moment.replace(microsecond=0).isoformat(sep=" ")
    text = str(value or "").strip()
    text = re.sub(r"(\.\d+)?\s*(UTC|GMT|CET|CEST|Z)?$", "", text) if ":" in text else text
    for fmt in (
        "%d.%m.%Y %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(text, fmt).isoformat(sep=" ")
        except ValueError:
            continue
    return None


def _normalise(cell: Any) -> str:
    text = re.sub(r"\s+", " ", str(cell or "")).strip().lower()
    return re.sub(r"\s*\((utc|cet|cest|pln|eur|usd)\)$", "", text)


def _header(row: Iterable[Any]) -> dict[str, int]:
    found: dict[str, int] = {}
    for index, cell in enumerate(row):
        label = _normalise(cell)
        for column, names in COLUMNS.items():
            if label in names and column not in found:
                found[column] = index
    return found


def _load_sheets(name: str, content: bytes) -> list[tuple[str, list[tuple]]]:
    if name.lower().endswith(".csv"):
        for encoding in ("utf-8-sig", "utf-16", "cp1250"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeError:
                continue
        first = next((line for line in text.splitlines() if line.strip()), "")
        delimiter = max(";,\t", key=first.count)
        return [("CSV", [tuple(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)])]
    try:
        # read_only pomijamy celowo: część eksportów ma błędnie zapisany rozmiar arkusza,
        # przez co tryb strumieniowy widzi tylko pierwszą komórkę.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # XTB nie zapisuje stylów, co openpyxl zgłasza jako ostrzeżenie
            book = load_workbook(io.BytesIO(content), data_only=True)
    except Exception as error:
        raise XtbFormatError(
            "Nie udało się otworzyć pliku. Obsługiwane są eksporty XLSX i CSV z xStation."
        ) from error
    return [(ws.title, list(ws.iter_rows(values_only=True))) for ws in book.worksheets]


def parse_file(name: str, content: bytes, rules: dict[str, str] | None = None) -> ParsedFile:
    rules = rules or {}
    result = ParsedFile()
    sheets = _load_sheets(name, content)
    cash: tuple[list[tuple], int, dict[str, int]] | None = None
    position_sheets: list[tuple[list[tuple], int, dict[str, int]]] = []

    for _, rows in sheets:
        for index, row in enumerate(rows[:60]):
            columns = _header(row)
            if cash is None and {"type", "time", "amount"} <= columns.keys():
                cash = (rows, index, columns)
                break
            if {"symbol", "volume", "open_price"} <= columns.keys():
                position_sheets.append((rows, index, columns))
                if not {"close_price", "close_time"} & columns.keys():
                    _read_open_positions(rows, index, columns, result)
                break
    if cash is None:
        raise XtbFormatError(
            "Nie widzę tabeli operacji gotówkowych. W xStation wybierz Historia, potem "
            "Operacje gotówkowe i wyeksportuj raport do pliku Excel."
        )

    rows, header_index, columns = cash
    _read_account(name, sheets, header_index, rows, result)
    _read_ops(rows, header_index, columns, rules, result)
    for sheet in position_sheets:
        _read_free_shares(*sheet, result)

    if result.account_type is None:
        # Tylko wpływy: przelew na IKE widać też na rachunku, z którego wyszedł.
        types = " ".join({op.raw_type.lower() for op in result.ops if op.amount > 0})
        if re.search(r"\bikze\b", types):
            result.account_type = "ikze"
        elif re.search(r"\bike\b", types):
            result.account_type = "ike"
        elif re.search(r"\boki\b", types):
            result.account_type = "oki"
    return result


def _read_open_positions(
    rows: list[tuple], header_index: int, columns: dict[str, int], result: ParsedFile
) -> None:
    """Sztuki i kursy z chwili eksportu. Wiersze podsumowań (bez BUY) pomijamy, żeby nie liczyć dwa razy."""
    dates = [parse_time(cell) for row in rows[:header_index] for cell in row if isinstance(cell, datetime)]
    volumes: dict[str, float] = {}
    for row in rows[header_index + 1 :]:
        if len(row) <= max(columns.values()):
            continue
        symbol = str(row[columns["symbol"]] or "").strip()
        volume = parse_number(row[columns["volume"]])
        side = str(row[columns["type"]] or "").upper() if "type" in columns else "BUY"
        if not TICKER.match(symbol) or volume is None or "BUY" not in side:
            continue
        volumes[symbol] = volumes.get(symbol, 0.0) + volume
        price = parse_number(row[columns["price"]]) if "price" in columns else None
        if price and dates and dates[-1]:
            result.quotes[symbol] = (dates[-1][:10], price)
    result.open_volumes = volumes


def _read_free_shares(
    rows: list[tuple], header_index: int, columns: dict[str, int], result: ParsedFile
) -> None:
    """Akcje otrzymane bez zapłaty, np. z wydzielenia spółki.

    Nie ma ich wśród operacji gotówkowych. W arkuszach pozycji mają cenę otwarcia 0,001 albo 0.
    """
    if not {"position", "open_time"} <= columns.keys():
        return
    known = {op.position for op in result.ops if op.kind in ("buy", "shares")}
    comment_column = columns.get("comment")
    for row in rows[header_index + 1 :]:
        if len(row) <= max(columns.values()):
            continue
        symbol = str(row[columns["symbol"]] or "").strip()
        price, qty = parse_number(row[columns["open_price"]]), parse_number(row[columns["volume"]])
        position, ts = _identifier(row[columns["position"]]), parse_time(row[columns["open_time"]])
        if not TICKER.match(symbol) or not qty or not ts or not position or position in known:
            continue
        if price is None or price > 0.001:
            continue
        known.add(position)
        comment = str(row[comment_column] or "").strip() if comment_column is not None else ""
        result.ops.append(
            ParsedOp(f"poz|{position}", ts, "Akcje bez zapłaty", "shares", symbol, qty, None, 0.0, comment, position)
        )


def _identifier(value: Any) -> str | None:
    """Numery pozycji bywają zapisane jako tekst albo liczba zmiennoprzecinkowa."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value or "").strip().removesuffix(".0") or None


def _read_account(
    name: str, sheets: list, header_index: int, rows: list[tuple], result: ParsedFile
) -> None:
    """Numer, waluta i typ rachunku z metryczki nad tabelą albo z nazwy pliku.

    Imię i nazwisko, które też tam bywa, świadomie pomijamy.
    """
    for r, row in enumerate(rows[:header_index]):
        for c, cell in enumerate(row):
            label = _normalise(cell).rstrip(":")
            below = rows[r + 1][c] if r + 1 <= header_index and c < len(rows[r + 1]) else None
            right = next((x for x in row[c + 1 :] if x not in (None, "")), None)
            if label in ("account", "account number", "rachunek", "numer rachunku", "konto"):
                for candidate in (below, right):
                    match = ACCOUNT_NUMBER.search(str(candidate or "").removesuffix(".0"))
                    if match:
                        result.account_number = result.account_number or match.group(1)
            if label in ("currency", "waluta"):
                for candidate in (below, right):
                    text = str(candidate or "").strip().upper()
                    if re.fullmatch(r"[A-Z]{3}", text):
                        result.currency = result.currency or text
    stem = name.rsplit("/", 1)[-1]
    words = re.split(r"[^A-Za-z0-9]+", stem.upper())
    standard = re.match(r"([A-Z]{3})_(\d{4,12})_\d{4}-\d{2}-\d{2}", stem.upper())
    if standard:  # np. PLN_1234567_2025-01-01_2025-12-31.xlsx albo IKE_1234567_…
        result.account_number = result.account_number or standard.group(2)
    if result.account_number is None:
        numbers = [w for w in words if re.fullmatch(r"\d{6,10}", w) and not _looks_like_date(w)]
        result.account_number = numbers[0] if numbers else None
    if result.currency is None:
        result.currency = next((w for w in words if w in CURRENCIES), None)
    if "IKZE" in words:
        result.account_type = "ikze"
    elif "IKE" in words:
        result.account_type = "ike"
    elif "OKI" in words:
        result.account_type = "oki"


def _looks_like_date(digits: str) -> bool:
    return len(digits) == 8 and digits[:2] in ("19", "20") and 1 <= int(digits[4:6]) <= 12


def _read_ops(
    rows: list[tuple],
    header_index: int,
    columns: dict[str, int],
    rules: dict[str, str],
    result: ParsedFile,
) -> None:
    def cell(row: tuple, column: str) -> Any:
        index = columns.get(column)
        return row[index] if index is not None and index < len(row) else None

    products = {str(cell(row, "product") or "").strip().upper() for row in rows[header_index + 1 :]} - {""}
    if result.account_type is None and "product" in columns:
        result.account_type = next((p.lower() for p in ("IKZE", "IKE", "OKI") if products == {p}), None)

    seen: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    for offset, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        raw_type = str(cell(row, "type") or "").strip()
        raw_time, raw_amount = cell(row, "time"), cell(row, "amount")
        if not raw_type or raw_type.lower() in ("total", "suma", "razem"):
            continue
        ts, amount = parse_time(raw_time), parse_number(raw_amount)
        if ts is None or amount is None:
            what = "daty" if ts is None else "kwoty"
            value = raw_time if ts is None else raw_amount
            result.warnings.append(f"Wiersz {offset}: nie rozumiem {what} ({value!r}), pominięto.")
            continue

        comment = str(cell(row, "comment") or "").strip()
        symbol = str(cell(row, "symbol") or "").strip() or None
        instrument = str(cell(row, "name") or "").strip()
        if symbol is None and TICKER.match(instrument):
            symbol = instrument
        elif symbol and instrument and instrument != symbol:
            result.names[symbol] = instrument
        category = str(cell(row, "category") or "").strip().upper()
        if symbol and category in ASSET_CLASSES:
            result.asset_classes[symbol] = ASSET_CLASSES[category]

        kind = rules.get(raw_type) or classify(raw_type, comment)
        if kind == "other":
            unknown[raw_type] += 1
        qty = price = None
        if kind in ("buy", "sell"):
            trade = TRADE.search(comment)
            if trade:
                qty, price = parse_number(trade.group(3)), parse_number(trade.group(4))
            if not qty or not symbol:
                result.warnings.append(
                    f"Wiersz {offset}: {KINDS[kind].lower()} bez liczby sztuk lub symbolu "
                    f"(komentarz: {comment!r}). Uzupełnij tę operację ręcznie."
                )

        op_id = str(cell(row, "id") or "").strip().removesuffix(".0")
        base = f"{op_id}|{amount:.2f}" if op_id else _hash(ts, raw_type, symbol, amount, comment)
        seen[base] += 1
        result.ops.append(
            ParsedOp(
                ext_key=f"{base}|{seen[base]}",
                ts=ts,
                raw_type=raw_type,
                kind=kind,
                symbol=symbol,
                qty=qty,
                price=price,
                amount=amount,
                comment=comment,
                position=_identifier(cell(row, "position")),
            )
        )
    for raw_type, count in unknown.items():
        result.warnings.append(
            f"Nieznany typ operacji „{raw_type}” (liczba wierszy: {count}). Wpływa na gotówkę; "
            "rodzaj możesz przypisać w zakładce Operacje."
        )


def _hash(*parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:20]
