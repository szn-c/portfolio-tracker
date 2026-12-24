"""Kursy z internetu: Yahoo Finance (akcje, ETF, indeksy), Stooq (zapas) i NBP (waluty).

Wysyłane są wyłącznie symbole instrumentów i zakres dat, nigdy dane o portfelu.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx

from .db import Database, get_settings

log = logging.getLogger(__name__)

# Końcówka symbolu w XTB -> końcówka na Yahoo i domyślna waluta notowań.
MARKETS = {
    "PL": (".WA", "PLN", "Polska"),
    "US": ("", "USD", "USA"),
    "DE": (".DE", "EUR", "Niemcy"),
    "UK": (".L", "GBP", "Wielka Brytania"),
    "FR": (".PA", "EUR", "Francja"),
    "NL": (".AS", "EUR", "Holandia"),
    "ES": (".MC", "EUR", "Hiszpania"),
    "IT": (".MI", "EUR", "Włochy"),
    "BE": (".BR", "EUR", "Belgia"),
    "PT": (".LS", "EUR", "Portugalia"),
    "CH": (".SW", "CHF", "Szwajcaria"),
    "SE": (".ST", "SEK", "Szwecja"),
    "DK": (".CO", "DKK", "Dania"),
    "NO": (".OL", "NOK", "Norwegia"),
    "FI": (".HE", "EUR", "Finlandia"),
    "CZ": (".PR", "CZK", "Czechy"),
}
BENCHMARKS = {
    "ETFBW20TR.PL": "WIG20 z dywidendami (ETF Beta)",
    "ETFBM40TR.PL": "mWIG40 z dywidendami (ETF Beta)",
    "VWCE.DE": "Akcje z całego świata (ETF VWCE)",
    "EUNL.DE": "Rynki rozwinięte, MSCI World (ETF EUNL)",
    "SXR8.DE": "S&P 500 (ETF SXR8)",
}
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def market_of(symbol: str) -> str:
    return symbol.rsplit(".", 1)[-1].split("_")[0] if "." in symbol else ""


def yahoo_symbol(symbol: str) -> str:
    base = symbol.split("_")[0]
    name, _, market = base.rpartition(".")
    if market not in MARKETS:
        return base
    return name.replace(".", "-") + MARKETS[market][0]


def default_currency(symbol: str) -> str:
    return MARKETS.get(market_of(symbol), ("", "PLN", ""))[1]


@dataclass
class Quotes:
    closes: list[tuple[str, float]]
    currency: str
    name: str | None = None
    asset_class: str | None = None
    splits: list[tuple[str, float]] = field(default_factory=list)


class QuoteError(RuntimeError):
    pass


def parse_yahoo(payload: dict) -> Quotes:
    chart = payload.get("chart") or {}
    if chart.get("error"):
        raise QuoteError(chart["error"].get("description") or "Yahoo zwróciło błąd")
    result = (chart.get("result") or [None])[0]
    if not result:
        raise QuoteError("Yahoo nie zna tego symbolu")
    meta = result["meta"]
    zone = timezone(timedelta(seconds=meta.get("gmtoffset") or 0))
    currency, scale = meta.get("currency") or "USD", 1.0
    if currency in ("GBp", "GBX"):
        currency, scale = "GBP", 0.01  # Londyn notuje w pensach
    closes: dict[str, float] = {}
    values = (result.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    for stamp, close in zip(result.get("timestamp") or [], values):
        if close:
            closes[datetime.fromtimestamp(stamp, zone).date().isoformat()] = close * scale
    if meta.get("regularMarketPrice") and meta.get("regularMarketTime"):
        day = datetime.fromtimestamp(meta["regularMarketTime"], zone).date().isoformat()
        closes[day] = meta["regularMarketPrice"] * scale
    splits = [
        (datetime.fromtimestamp(s["date"], zone).date().isoformat(), s["numerator"] / s["denominator"])
        for s in ((result.get("events") or {}).get("splits") or {}).values()
        if s.get("numerator") and s.get("denominator")
    ]
    kind = {"EQUITY": "Akcje", "ETF": "ETF", "MUTUALFUND": "Fundusze"}.get(meta.get("instrumentType"))
    return Quotes(sorted(closes.items()), currency, meta.get("longName") or meta.get("shortName"), kind, splits)


def fetch_yahoo(client: httpx.Client, symbol: str, start: date) -> Quotes:
    params = {
        "period1": int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp()),
        "period2": int(time.time()) + 86400,
        "interval": "1d",
        "events": "split",
    }
    last: Exception | None = None
    for host in ("query1", "query2"):
        try:
            response = client.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}", params=params)
            if response.status_code == 404:
                raise QuoteError(f"Yahoo nie zna symbolu {symbol}")
            response.raise_for_status()
            return parse_yahoo(response.json())
        except (httpx.HTTPError, ValueError) as error:
            last = error
    raise QuoteError(f"Yahoo nie odpowiada: {describe(last)}")


def fetch_stooq(client: httpx.Client, symbol: str, start: date, key: str) -> Quotes:
    """Stooq wymaga klucza z https://stooq.pl/q/d/?s=cdr&get_apikey (od 2026 r.)."""
    name, _, market = symbol.split("_")[0].lower().rpartition(".")
    ticker = name if market == "pl" else f"{name}.{market}"
    params = {"s": ticker, "i": "d", "d1": f"{start:%Y%m%d}", "d2": f"{date.today():%Y%m%d}", "apikey": key}
    try:
        response = client.get("https://stooq.pl/q/d/l/", params=params)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise QuoteError(f"Stooq nie odpowiada: {describe(error)}") from error
    closes = []
    for line in response.text.splitlines()[1:]:
        cells = line.split(",")
        if len(cells) >= 5 and len(cells[0]) == 10:
            closes.append((cells[0], float(cells[4])))
    if not closes:
        raise QuoteError("Stooq nie zwróciło notowań (limit, zły klucz lub nieznany symbol)")
    return Quotes(closes, default_currency(symbol))


def fetch_nbp(client: httpx.Client, currency: str, start: date) -> list[tuple[str, float]]:
    """Średnie kursy NBP z tabeli A. Jedno zapytanie obejmuje najwyżej 367 dni."""
    rates, today = [], date.today()
    while start <= today:
        end = min(start + timedelta(days=360), today)
        url = f"https://api.nbp.pl/api/exchangerates/rates/a/{currency.lower()}/{start}/{end}/"
        try:
            response = client.get(url, params={"format": "json"})
            if response.status_code != 404:  # 404 = brak notowań w tym zakresie, np. weekend
                response.raise_for_status()
                rates += [(r["effectiveDate"], r["mid"]) for r in response.json()["rates"]]
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise QuoteError(f"NBP nie odpowiada: {describe(error)}") from error
        start = end + timedelta(days=1)
    return rates


def describe(error: Exception | None) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"kod {error.response.status_code}"
    if isinstance(error, httpx.TimeoutException):
        return "przekroczony czas"
    if isinstance(error, httpx.TransportError):
        return "brak połączenia"
    return str(error)


class QuoteUpdater:
    """Odświeża kursy w tle: po starcie, po imporcie, na żądanie i co kwadrans."""

    def __init__(self, db: Database, interval: float = 900, client: httpx.Client | None = None):
        self.db = db
        self.interval = interval
        self.client = client or httpx.Client(
            timeout=20, headers={"User-Agent": AGENT}, follow_redirects=True
        )
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.status: dict = {"running": False, "finished_at": None, "errors": []}

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="kursy").start()
        self.wake.set()

    def request(self) -> None:
        self.status["running"] = True
        self.wake.set()

    def _loop(self) -> None:
        while True:
            self.wake.wait(self.interval)
            self.wake.clear()
            try:
                self.refresh()
            except Exception as error:
                log.exception("Odświeżanie kursów nie powiodło się")
                self.status = {"running": False, "finished_at": None, "errors": [str(error)]}

    def refresh(self) -> dict:
        with self.lock:
            self.status = {**self.status, "running": True}
            errors: list[str] = []
            with self.db.connect() as conn:
                settings = get_settings(conn)
                first = conn.execute("SELECT MIN(ts) FROM ops").fetchone()[0]
                symbols = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM ops WHERE symbol IS NOT NULL")]
            if first:
                start = date.fromisoformat(first[:10]) - timedelta(days=10)
                for symbol in dict.fromkeys(symbols + [settings["benchmark"]]):
                    try:
                        self._update_symbol(symbol, start, settings["stooq_key"])
                    except QuoteError as error:
                        errors.append(f"{symbol}: {error}")
                errors += self._update_currencies(start)
            self.status = {
                "running": False,
                "finished_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
                "errors": errors,
            }
            return self.status

    def _update_symbol(self, symbol: str, start: date, stooq_key: str) -> None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM instruments WHERE symbol = ?", (symbol,)).fetchone()
            known = conn.execute(
                "SELECT MIN(date), MAX(date) FROM prices WHERE symbol = ? AND source != 'reczna'", (symbol,)
            ).fetchone()
        ticker = (row["quote_symbol"] if row else None) or yahoo_symbol(symbol)
        since = start
        # Mamy już początek historii, więc wystarczy ostatni tydzień z zakładką.
        if known[0] and date.fromisoformat(known[0]) <= start + timedelta(days=20):
            since = max(start, date.fromisoformat(known[1]) - timedelta(days=7))
        try:
            quotes = fetch_yahoo(self.client, ticker, since)
            if quotes.splits and since != start:
                quotes = fetch_yahoo(self.client, ticker, start)  # split przelicza całą historię
        except QuoteError as error:
            if stooq_key:
                try:
                    quotes = fetch_stooq(self.client, symbol, start, stooq_key)
                except QuoteError as second:
                    self._store_error(symbol, f"{error}. {second}")
                    raise QuoteError(f"{error}. {second}") from second
            else:
                self._store_error(symbol, str(error))
                raise
        with self.db.connect() as conn:
            store_quotes(conn, symbol, quotes)

    def _store_error(self, symbol: str, message: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO instruments (symbol, error) VALUES (?, ?)
                   ON CONFLICT (symbol) DO UPDATE SET error = excluded.error""",
                (symbol, message),
            )

    def _update_currencies(self, start: date) -> list[str]:
        with self.db.connect() as conn:
            currencies = {
                r[0]
                for r in conn.execute(
                    "SELECT currency FROM instruments WHERE currency IS NOT NULL "
                    "UNION SELECT currency FROM accounts"
                )
            } - {"PLN"}
            known = {
                r[0]: (r[1], r[2])
                for r in conn.execute("SELECT currency, MIN(date), MAX(date) FROM fx GROUP BY currency")
            }
        errors = []
        for currency in sorted(currencies):
            since = start
            if currency in known and date.fromisoformat(known[currency][0]) <= start + timedelta(days=20):
                since = date.fromisoformat(known[currency][1])
            try:
                rates = fetch_nbp(self.client, currency, since)
            except QuoteError as error:
                errors.append(f"{currency}: {error}")
                continue
            with self.db.connect() as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO fx (currency, date, rate) VALUES (?, ?, ?)",
                    [(currency, day, rate) for day, rate in rates],
                )
        return errors


def store_quotes(conn: sqlite3.Connection, symbol: str, quotes: Quotes) -> None:
    conn.execute(
        """INSERT INTO instruments (symbol, name, currency, asset_class, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (symbol) DO UPDATE SET
             name = COALESCE(instruments.name, excluded.name),
             currency = excluded.currency,
             asset_class = COALESCE(excluded.asset_class, instruments.asset_class),
             updated_at = excluded.updated_at, error = NULL""",
        (symbol, quotes.name, quotes.currency, quotes.asset_class, datetime.now().isoformat(sep=" ", timespec="seconds")),
    )
    conn.executemany(
        "INSERT OR REPLACE INTO prices (symbol, date, close, source) VALUES (?, ?, ?, 'rynek')",
        [(symbol, day, close) for day, close in quotes.closes],
    )
    conn.executemany(
        "INSERT OR REPLACE INTO splits (symbol, date, ratio) VALUES (?, ?, ?)",
        [(symbol, day, ratio) for day, ratio in quotes.splits],
    )
