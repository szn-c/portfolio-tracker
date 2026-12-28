"""Składa wyniki silnika w dane gotowe do pokazania w przeglądarce."""

from __future__ import annotations

import sqlite3
from bisect import bisect_left
from collections import defaultdict
from datetime import date, timedelta

from .db import get_settings
from .engine import EPS, History, Ledger, Market, benchmark, load_ops, metrics, period_days, periods, run
from .quotes import BENCHMARKS, MARKETS, default_currency, market_of
from .taxes import exit_tax, remaining_contributions

RANGES = ("1M", "3M", "YTD", "1R", "3L", "MAX")


def range_start(history: History, name: str, today: date) -> int:
    """Indeks pierwszego dnia okresu. Zero oznacza całą historię."""
    if name == "MAX" or name not in RANGES:
        return 0
    if name == "YTD":
        first = date(today.year, 1, 1)
    else:
        first = today - timedelta(days={"1M": 30, "3M": 91, "1R": 365, "3L": 1096}[name]) + timedelta(days=1)
    return min(bisect_left(history.days, first.isoformat()), len(history.days) - 1)


def month(conn: sqlite3.Connection, scope: str, key: str, today: date) -> list[dict]:
    chosen = [r["id"] for r in conn.execute("SELECT id FROM accounts") if scope in ("all", str(r["id"]))]
    market = Market.load(conn)
    _, history = run(load_ops(conn, chosen, market), market, today.isoformat())
    return period_days(history, key)


def build(conn: sqlite3.Connection, scope: str, range_name: str, today: date) -> dict:
    accounts = [dict(r) for r in conn.execute("SELECT * FROM accounts ORDER BY id")]
    chosen = [a["id"] for a in accounts if scope == "all" or str(a["id"]) == scope]
    settings = get_settings(conn)
    market = Market.load(conn)
    ops = load_ops(conn, chosen, market)
    if not ops:
        return {"empty": True}

    key = today.isoformat()
    ledger, history = run(ops, market, key)
    instruments = {r["symbol"]: dict(r) for r in conn.execute("SELECT * FROM instruments")}
    start = range_start(history, range_name, today)
    stats = metrics(history, start, float(settings["risk_free"]) / 100)
    drawdowns = stats.pop("drawdowns")

    index, twr = 1.0, []
    for value in history.returns[start:]:
        index *= 1 + value
        twr.append(index - 1)
    symbol = settings["benchmark"]
    compared = benchmark(history, start, lambda day: _first_or_at(market, symbol, day))
    last_day = _last_quote_day(ledger, market, key)
    positions = _positions(ledger, market, instruments, accounts, key, last_day)

    account = next((a for a in accounts if a["id"] == chosen[0]), None) if len(chosen) == 1 else None
    leaving = None
    if account and account["type"] in ("ike", "ikze"):
        leaving = exit_tax(account["type"], history.value[-1], remaining_contributions(history), settings)

    return {
        "empty": False,
        "exit": leaving,
        "today": key,
        "summary": _summary(ledger, history, positions, last_day),
        "positions": positions,
        "closed": _closed(ledger, instruments),
        "allocation": _allocation(ledger, positions),
        "metrics": stats,
        "periods": periods(history),
        "series": {
            "days": history.days[start:],
            "value": _round(history.value[start:]),
            "deposits": _round(history.deposits[start:]),
            "twr": _round(twr, 5),
            "benchmark": _round(compared["twr"], 5) if compared else None,
            "drawdown": _round(drawdowns, 5),
        },
        "benchmark": {
            "symbol": symbol,
            "name": BENCHMARKS.get(symbol) or (instruments.get(symbol) or {}).get("name") or symbol,
            "twr": compared["twr"][-1] if compared else None,
            "same_flows_value": compared["same_flows_value"] if compared else None,
            "first": compared["first"] if compared else None,
            "last": compared["last"] if compared else None,
        },
        "dividends": _dividends(ops, instruments),
        "oversold": [{"symbol": s, "qty": q} for s, q in sorted(ledger.oversold.items())],
    }


def _round(values: list[float], digits: int = 2) -> list[float]:
    return [round(v, digits) for v in values]


def _first_or_at(market: Market, symbol: str, day: str) -> float | None:
    if symbol not in market.prices:
        return None
    close = market.prices[symbol].at_or_first(day)
    rate = market.rate(market.currency.get(symbol, default_currency(symbol)), day)
    return close * rate if close and rate else None


def _last_quote_day(ledger: Ledger, market: Market, today: str) -> str | None:
    days = [market.prices[s].date_at(today) for s in ledger.quantities() if s in market.prices]
    return max((d for d in days if d), default=None)


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def _positions(
    ledger: Ledger, market: Market, instruments: dict, accounts: list[dict], today: str, last_day: str | None
) -> list[dict]:
    rows = []
    quantities = ledger.quantities()
    for symbol, qty in quantities.items():
        info = instruments.get(symbol) or {}
        cost = sum(h.cost for (_, s), h in ledger.holdings.items() if s == symbol)
        quoted = market.price_pln(symbol, today)
        price_pln = ledger.price(market, symbol, today)
        value = qty * price_pln
        change = change_pct = before = now = None
        if last_day and quoted is not None:
            before = market.price_pln(symbol, _day_before(last_day))
            now = market.price_pln(symbol, last_day)
            if before and now:
                change, change_pct = qty * (now - before), now / before - 1
        series = market.prices.get(symbol)
        currency = market.currency.get(symbol) or default_currency(symbol)
        rows.append(
            {
                "symbol": symbol,
                "name": info.get("name") or symbol,
                "market": MARKETS.get(market_of(symbol), ("", "", "Inny rynek"))[2],
                "asset_class": info.get("asset_class") or "Nieokreślone",
                "currency": currency,
                "qty": round(qty, 6),
                "avg_price_pln": cost / qty,
                "price": series.at(today) if quoted is not None and series else None,
                "price_pln": price_pln,
                "price_day": series.date_at(today) if quoted is not None and series else None,
                "quoted": quoted is not None,
                "error": info.get("error"),
                "value": value,
                "cost": cost,
                "gain": value - cost,
                "gain_pct": value / cost - 1 if cost > EPS else None,
                "day_change": change,
                "day_pct": change_pct,
                "day_price_before": before,
                "day_price_now": now,
                "dividends": ledger.dividends.get(symbol, 0.0),
                "realised": ledger.realised.get(symbol, 0.0),
                "accounts": [
                    {"name": a["name"], "qty": round(ledger.holdings[a["id"], symbol].qty, 6)}
                    for a in accounts
                    if (a["id"], symbol) in ledger.holdings and ledger.holdings[a["id"], symbol].qty > EPS
                ],
            }
        )
    total = sum(r["value"] for r in rows) + ledger.cash
    for row in rows:
        row["share"] = row["value"] / total if total > EPS else 0.0
    return sorted(rows, key=lambda r: -r["value"])


def _summary(ledger: Ledger, history: History, positions: list[dict], last_day: str | None) -> dict:
    value = history.value[-1]
    unrealised = sum(p["gain"] for p in positions)
    realised = sum(ledger.realised.values())
    income = {k: ledger.income.get(k, 0.0) for k in ("dividends", "interest", "taxes", "fees", "other")}
    explained = ledger.net_deposits + unrealised + realised + sum(income.values())
    day_change = day_pct = before = flows = None
    if last_day:
        index = bisect_left(history.days, last_day)
        if index > 0:
            before = history.value[index - 1]
            flows = sum(history.inflow[index:]) - sum(history.outflow[index:])
            day_change = value - before - flows
            day_pct = day_change / before if before > 1 else None
    return {
        "value": value,
        "cash": ledger.cash,
        "invested": value - ledger.cash,
        "net_deposits": ledger.net_deposits,
        "profit": value - ledger.net_deposits,
        "profit_pct": value / ledger.net_deposits - 1 if ledger.net_deposits > 1 else None,
        "unrealised": unrealised,
        "realised": realised,
        **income,
        "fx": value - explained,  # różnice kursowe od gotówki na rachunkach walutowych
        "day_change": day_change,
        "day_pct": day_pct,
        "day_before": before,
        "day_flows": flows,
        "last_day": last_day,
        "first_day": history.days[0],
    }


def _allocation(ledger: Ledger, positions: list[dict]) -> dict:
    def group(key: str, cash_label: str) -> list[dict]:
        totals: dict[str, float] = defaultdict(float)
        for row in positions:
            totals[row[key]] += row["value"]
        if ledger.cash > 1:
            totals[cash_label] += ledger.cash
        return _shares(totals)

    return {
        "Pozycja": group("symbol", "Gotówka"),
        "Rodzaj": group("asset_class", "Gotówka"),
        "Waluta": group("currency", "PLN"),
        "Rynek": group("market", "Gotówka"),
    }


def _shares(totals: dict[str, float]) -> list[dict]:
    total = sum(totals.values())
    rows = [{"label": k, "value": v, "share": v / total if total else 0} for k, v in totals.items()]
    return sorted(rows, key=lambda r: -r["value"])


def _closed(ledger: Ledger, instruments: dict) -> list[dict]:
    """Sprzedaże zgrupowane po instrumencie i dniu, najnowsze na górze."""
    groups: dict[tuple, dict] = {}
    for lot in ledger.closed:
        row = groups.setdefault(
            (lot.symbol, lot.account_id, lot.closed),
            {
                "symbol": lot.symbol,
                "name": (instruments.get(lot.symbol) or {}).get("name") or lot.symbol,
                "opened": lot.opened,
                "closed": lot.closed,
                "qty": 0.0,
                "cost": 0.0,
                "proceeds": 0.0,
            },
        )
        row["opened"] = min(row["opened"], lot.opened)
        for field in ("qty", "cost", "proceeds"):
            row[field] += getattr(lot, field)
    rows = sorted(groups.values(), key=lambda r: r["closed"], reverse=True)
    for row in rows:
        row["gain"] = row["proceeds"] - row["cost"]
        row["gain_pct"] = row["proceeds"] / row["cost"] - 1 if row["cost"] > EPS else None
    return rows


def _dividends(ops: list, instruments: dict) -> dict:
    """Dywidendy netto: podatek doliczany jest do spółki, której dotyczy."""
    months: dict[str, float] = defaultdict(float)
    symbols: dict[str, dict] = {}
    for op in ops:
        if op.kind != "dividend" and not (op.kind == "tax" and op.symbol):
            continue
        months[op.day[:7]] += op.amount
        name = op.symbol or "Bez symbolu"
        row = symbols.setdefault(
            name,
            {"symbol": name, "name": (instruments.get(name) or {}).get("name") or name,
             "gross": 0.0, "tax": 0.0, "count": 0, "last": ""},
        )
        row["gross" if op.kind == "dividend" else "tax"] += op.amount
        if op.kind == "dividend":
            row["count"] += 1
            row["last"] = max(row["last"], op.day)
    return {
        "months": _round_map(months),
        "symbols": sorted(symbols.values(), key=lambda r: -(r["gross"] + r["tax"])),
    }


def _round_map(values: dict[str, float]) -> dict[str, float]:
    return {k: round(v, 2) for k, v in sorted(values.items())}
