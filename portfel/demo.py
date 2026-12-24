"""Zmyślony portfel do obejrzenia programu bez własnych danych.

Tworzy eksporty w układzie XTB i wczytuje je zwykłą drogą. Kursy to błądzenie losowe,
nie mają nic wspólnego z prawdziwymi notowaniami.
"""

from __future__ import annotations

import io
import math
import random
from datetime import date, timedelta

from openpyxl import Workbook

from .db import Database
from .importer import import_file
from .quotes import Quotes, store_quotes

# symbol: (nazwa, rodzaj, waluta, cena początkowa, dryf roczny, zmienność roczna)
INSTRUMENTS = {
    "VWCE.DE": ("Vanguard FTSE All-World", "ETF", "EUR", 112.0, 0.10, 0.14),
    "EUNL.DE": ("iShares Core MSCI World", "ETF", "EUR", 90.0, 0.10, 0.14),
    "ETFBW20TR.PL": ("Beta ETF WIG20TR", "ETF", "PLN", 48.0, 0.13, 0.20),
    "PKN.PL": ("Orlen", "Akcje", "PLN", 62.0, 0.12, 0.27),
    "PZU.PL": ("PZU", "Akcje", "PLN", 47.0, 0.10, 0.22),
    "CDR.PL": ("CD Projekt", "Akcje", "PLN", 118.0, 0.16, 0.38),
    "MSFT.US": ("Microsoft", "Akcje", "USD", 410.0, 0.13, 0.24),
    "ASML.NL": ("ASML Holding", "Akcje", "EUR", 860.0, 0.05, 0.36),
}
FX = {"EUR": (4.31, 0.05), "USD": (3.98, 0.08)}


def _walk(rng: random.Random, days: list[date], start: float, drift: float, vol: float, shock: list[float]) -> dict:
    prices, value = {}, start
    for index, day in enumerate(days):
        noise = 0.55 * shock[index] + 0.83 * rng.gauss(0, 1)
        value *= math.exp((drift - vol**2 / 2) / 252 + vol / math.sqrt(252) * noise)
        prices[day.isoformat()] = round(value, 4)
    return prices


def _export(number: str, rows: list[tuple]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "CASH OPERATION HISTORY"
    sheet.append([None, "Name and surname", "Account", "Currency"])
    sheet.append([None, "Osoba Przykładowa", number, "PLN"])
    sheet.append([])
    sheet.append([None, "ID", "Type", "Time", "Comment", "Symbol", "Amount"])
    for index, (day, kind, comment, symbol, amount) in enumerate(sorted(rows, key=lambda r: r[0])):
        sheet.append([None, int(number) * 100 + index, kind, f"{day:%d.%m.%Y} 10:{index % 60:02d}:00", comment, symbol, amount])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def seed(db: Database, today: date) -> None:
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM ops LIMIT 1").fetchone():
            return
    rng = random.Random(20)
    first = date(today.year - 2, 2, 3)
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    days = [d for d in days if d.weekday() < 5]
    shock = [rng.gauss(0, 1) for _ in days]
    prices = {s: _walk(rng, days, p, drift, vol, shock) for s, (_, _, _, p, drift, vol) in INSTRUMENTS.items()}
    fx = {c: _walk(rng, days, rate, 0.0, vol, [0.0] * len(days)) for c, (rate, vol) in FX.items()}

    def workday(day: date) -> date:
        while day.weekday() > 4:
            day += timedelta(days=1)
        return day

    def trade(day: date, symbol: str, budget: float, sell_part: float = 0, held: int = 0) -> tuple[tuple, int]:
        price = prices[symbol][day.isoformat()]
        rate = 1.0 if INSTRUMENTS[symbol][2] == "PLN" else fx[INSTRUMENTS[symbol][2]][day.isoformat()]
        if sell_part:
            qty = max(1, int(held * sell_part))
            return (day, "Stocks/ETF sale", f"CLOSE BUY {qty} @ {price:.2f}", symbol, round(qty * price * rate, 2)), -qty
        qty = max(1, int(budget / (price * rate)))
        return (day, "Stocks/ETF purchase", f"OPEN BUY {qty} @ {price:.2f}", symbol, -round(qty * price * rate, 2)), qty

    plans = {
        "51000001": ("IKE deposit", 2100, ["VWCE.DE", "VWCE.DE", "ETFBW20TR.PL"]),
        "51000002": ("IKZE deposit", 900, ["EUNL.DE", "PZU.PL"]),
        "51000003": ("deposit", 1300, ["CDR.PL", "PKN.PL", "MSFT.US", "ASML.NL"]),
    }
    for number, (deposit, monthly, symbols) in plans.items():
        rows: list[tuple] = []
        held: dict[str, int] = {}
        cash, turn, month = 0.0, 0, first
        while month <= today:
            day = workday(month)
            if day > today:
                break
            rows.append((day, deposit, "Wpłata", None, float(monthly)))
            cash += monthly
            symbol = symbols[turn % len(symbols)]
            unit = prices[symbol][day.isoformat()] * (
                1 if INSTRUMENTS[symbol][2] == "PLN" else fx[INSTRUMENTS[symbol][2]][day.isoformat()]
            )
            if cash >= unit:
                row, qty = trade(day, symbol, cash * 0.96)
                rows.append(row)
                held[symbol] = held.get(symbol, 0) + qty
                cash += row[4]
                turn += 1
            month = (month.replace(day=1) + timedelta(days=32)).replace(day=5)
            for symbol, rate_yearly in (("PZU.PL", 0.07), ("PKN.PL", 0.05), ("MSFT.US", 0.008)):
                if held.get(symbol) and month.month in (6, 9, 12) and month <= today:
                    when = workday(month)
                    if when > today:
                        continue
                    currency = INSTRUMENTS[symbol][2]
                    rate = 1.0 if currency == "PLN" else fx[currency][when.isoformat()]
                    gross = round(held[symbol] * prices[symbol][when.isoformat()] * rate * rate_yearly / 3, 2)
                    tax = -round(gross * (0.19 if currency == "PLN" and number == "51000003" else 0.15 if currency == "USD" else 0), 2)
                    rows.append((when, "Dividend", f"{symbol} dywidenda", symbol, gross))
                    cash += gross + tax
                    if tax:
                        rows.append((when, "Withholding tax", f"{symbol} WHT", symbol, tax))
            interest = round(max(cash, 0) * 0.002, 2)
            if interest and month <= today:
                rows.append((workday(month) if workday(month) <= today else today, "Free-funds Interest", "Odsetki", None, interest))
                cash += interest
        if number == "51000003":
            sale_day = workday(date(today.year, 5, 12))
            if sale_day <= today:
                bought = sum(int(r[2].split()[2]) for r in rows if r[3] == "PKN.PL" and "OPEN" in r[2] and r[0] < sale_day)
                if bought:
                    rows.append(trade(sale_day, "PKN.PL", 0, 0.5, bought)[0])
        with db.connect() as conn:
            import_file(conn, f"PLN_{number}.xlsx", _export(number, rows))

    with db.connect() as conn:
        for symbol, (name, kind, currency, *_rest) in INSTRUMENTS.items():
            store_quotes(conn, symbol, Quotes(sorted(prices[symbol].items()), currency, name, kind))
        for currency, rates in fx.items():
            conn.executemany(
                "INSERT OR REPLACE INTO fx (currency, date, rate) VALUES (?, ?, ?)",
                [(currency, day, rate) for day, rate in rates.items()],
            )
