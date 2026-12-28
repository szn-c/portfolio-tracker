"""Obliczenia portfela: pozycje, historia wartości i wskaźniki.

Wszystko liczone jest w PLN. Liczby sztuk i ceny są sprowadzone do dzisiejszych
jednostek, czyli po uwzględnieniu splitów, tak samo jak kursy z Yahoo.
"""

from __future__ import annotations

import math
import sqlite3
from bisect import bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Iterable

EPS = 1e-6
EXTERNAL = {"deposit", "withdrawal", "transfer", "transfer_in"}
RESULT_GROUPS = {
    "dividend": "dividends",
    "interest": "interest",
    "tax": "taxes",
    "interest_tax": "taxes",
    "fee": "fees",
    "other": "other",
}
# Ile lat ma rok w stopach rocznych; dni w historii są kalendarzowe.
YEAR = 365.25


class Series:
    """Notowania z uzupełnianiem luk ostatnią znaną wartością."""

    def __init__(self, points: Iterable[tuple[str, float]] = ()):
        ordered = sorted(points)
        self.dates = [d for d, _ in ordered]
        self.values = [v for _, v in ordered]

    def __bool__(self) -> bool:
        return bool(self.dates)

    def at(self, day: str) -> float | None:
        index = bisect_right(self.dates, day) - 1
        return self.values[index] if index >= 0 else None

    def at_or_first(self, day: str) -> float | None:
        value = self.at(day)
        return value if value is not None else (self.values[0] if self.values else None)

    def date_at(self, day: str) -> str | None:
        index = bisect_right(self.dates, day) - 1
        return self.dates[index] if index >= 0 else None


@dataclass
class Op:
    id: int
    account_id: int
    day: str
    kind: str
    symbol: str | None
    qty: float | None
    price: float | None
    amount: float  # PLN
    position: str | None = None


@dataclass
class Lot:
    day: str
    qty: float
    cost: float  # PLN za całość
    position: str | None = None


@dataclass
class Holding:
    lots: deque[Lot] = field(default_factory=deque)

    @property
    def qty(self) -> float:
        return sum(lot.qty for lot in self.lots)

    @property
    def cost(self) -> float:
        return sum(lot.cost for lot in self.lots)


@dataclass
class Market:
    """Kursy, waluty i splity wczytane z bazy."""

    prices: dict[str, Series]
    fx: dict[str, Series]
    currency: dict[str, str]
    splits: dict[str, list[tuple[str, float]]]

    @classmethod
    def load(cls, conn: sqlite3.Connection) -> "Market":
        prices: dict[str, list] = defaultdict(list)
        for r in conn.execute("SELECT symbol, date, close FROM prices"):
            prices[r["symbol"]].append((r["date"], r["close"]))
        fx: dict[str, list] = defaultdict(list)
        for r in conn.execute("SELECT currency, date, rate FROM fx"):
            fx[r["currency"]].append((r["date"], r["rate"]))
        splits: dict[str, list] = defaultdict(list)
        for r in conn.execute("SELECT symbol, date, ratio FROM splits ORDER BY date"):
            splits[r["symbol"]].append((r["date"], r["ratio"]))
        currency = {
            r["symbol"]: r["currency"]
            for r in conn.execute("SELECT symbol, currency FROM instruments")
            if r["currency"]
        }
        return cls(
            {k: Series(v) for k, v in prices.items()},
            {k: Series(v) for k, v in fx.items()},
            currency,
            dict(splits),
        )

    def rate(self, currency: str, day: str) -> float | None:
        if currency == "PLN":
            return 1.0
        series = self.fx.get(currency)
        return series.at_or_first(day) if series else None

    def price_pln(self, symbol: str, day: str) -> float | None:
        close = self.prices[symbol].at(day) if symbol in self.prices else None
        rate = self.rate(self.currency.get(symbol, "PLN"), day)
        return close * rate if close is not None and rate is not None else None

    def split_factor(self, symbol: str, day: str, trade_price: float | None) -> float:
        """Przelicznik sztuk z chwili transakcji na dzisiejsze.

        Eksport może podawać liczbę sztuk sprzed splitu albo już przeliczoną, więc
        porównujemy cenę transakcji z notowaniem i wybieramy bliższy wariant.
        """
        factor = 1.0
        for split_day, ratio in self.splits.get(symbol, ()):
            if day < split_day:
                factor *= ratio
        if factor == 1.0 or not trade_price:
            return factor
        close = self.prices[symbol].at_or_first(day) if symbol in self.prices else None
        if not close:
            return factor
        unadjusted = abs(math.log(trade_price / (close * factor)))
        adjusted = abs(math.log(trade_price / close))
        return factor if unadjusted <= adjusted else 1.0


def load_ops(conn: sqlite3.Connection, account_ids: list[int], market: Market) -> list[Op]:
    if not account_ids:
        return []
    marks = ",".join("?" * len(account_ids))
    rows = conn.execute(
        f"""SELECT o.*, a.currency AS account_currency FROM ops o
            JOIN accounts a ON a.id = o.account_id
            WHERE o.account_id IN ({marks})
            ORDER BY o.ts, CASE o.kind WHEN 'sell' THEN 1 ELSE 0 END, o.id""",
        account_ids,
    )
    ops = []
    for r in rows:
        day = r["ts"][:10]
        rate = market.rate(r["account_currency"], day) or 1.0
        qty, price = r["qty"], r["price"]
        if r["symbol"] and qty:
            factor = market.split_factor(r["symbol"], day, price)
            qty, price = qty * factor, price / factor if price else price
        ops.append(
            Op(r["id"], r["account_id"], day, r["kind"], r["symbol"], qty, price,
               r["amount"] * rate, r["position"])
        )
    return ops


@dataclass
class ClosedLot:
    symbol: str
    account_id: int
    opened: str
    closed: str
    qty: float
    cost: float
    proceeds: float


class Ledger:
    """Stan rachunków po kolejnych operacjach.

    Sprzedaż rozlicza pozycję, którą zamknęło XTB, a gdy eksport nie podaje jej numeru,
    najstarsze sztuki (FIFO).
    """

    def __init__(self) -> None:
        self.holdings: dict[tuple[int, str], Holding] = defaultdict(Holding)
        self.closed: list[ClosedLot] = []
        self.cash = 0.0
        self.net_deposits = 0.0
        self.realised: dict[str, float] = defaultdict(float)
        self.income: dict[str, float] = defaultdict(float)
        self.dividends: dict[str, float] = defaultdict(float)
        self.last_trade: dict[str, float] = {}
        self.oversold: dict[str, float] = defaultdict(float)

    def apply(self, op: Op) -> None:
        self.cash += op.amount
        if op.kind in EXTERNAL:
            self.net_deposits += op.amount
        elif op.kind == "buy" and op.symbol and op.qty:
            self.holdings[op.account_id, op.symbol].lots.append(Lot(op.day, op.qty, -op.amount, op.position))
            self.last_trade[op.symbol] = abs(op.amount) / op.qty
        elif op.kind == "sell" and op.symbol and op.qty:
            self._sell(op)
        elif op.kind == "shares" and op.symbol and op.qty:
            self._change_shares(op)
        elif op.kind in ("buy", "sell", "shares", "result"):
            self.realised[op.symbol or ""] += op.amount
        else:
            self.income[RESULT_GROUPS.get(op.kind, "other")] += op.amount
            if op.symbol and op.kind in ("dividend", "tax"):
                self.dividends[op.symbol] += op.amount

    def _sell(self, op: Op) -> None:
        assert op.symbol and op.qty
        if op.amount:
            self.last_trade[op.symbol] = abs(op.amount) / op.qty
        remaining = op.qty
        for lot_day, qty, cost in self._take(op.account_id, op.symbol, op.qty, op.position):
            proceeds = op.amount * qty / op.qty
            self.closed.append(
                ClosedLot(op.symbol, op.account_id, lot_day, op.day, qty, cost, proceeds)
            )
            self.realised[op.symbol] += proceeds - cost
            remaining -= qty
        if remaining > EPS:
            # Brak zakupu w historii, np. eksport nie obejmuje początku rachunku.
            self.oversold[op.symbol] += remaining
            self.realised[op.symbol] += op.amount * remaining / op.qty

    def _change_shares(self, op: Op) -> None:
        assert op.symbol and op.qty
        self.realised[op.symbol] += op.amount
        if op.qty > 0:
            self.holdings[op.account_id, op.symbol].lots.append(Lot(op.day, op.qty, 0.0, op.position))
            return
        for _, _, cost in self._take(op.account_id, op.symbol, -op.qty):
            self.realised[op.symbol] -= cost

    def _take(
        self, account_id: int, symbol: str, wanted: float, position: str | None = None
    ) -> list[tuple[str, float, float]]:
        lots = self.holdings[account_id, symbol].lots
        taken = []
        while wanted > EPS and lots:
            lot = next((x for x in lots if position and x.position == position), lots[0])
            if lot.qty <= wanted + EPS:
                lots.remove(lot)
                qty, cost = lot.qty, lot.cost
            else:
                qty, cost = wanted, lot.cost * wanted / lot.qty
                lot.qty -= qty
                lot.cost -= cost
            taken.append((lot.day, qty, cost))
            wanted -= qty
        return taken

    def quantities(self) -> dict[str, float]:
        totals: dict[str, float] = defaultdict(float)
        for (_, symbol), holding in self.holdings.items():
            totals[symbol] += holding.qty
        return {s: q for s, q in totals.items() if q > EPS}

    def price(self, market: Market, symbol: str, day: str) -> float:
        market_price = market.price_pln(symbol, day)
        return market_price if market_price is not None else self.last_trade.get(symbol, 0.0)


@dataclass
class History:
    days: list[str] = field(default_factory=list)
    value: list[float] = field(default_factory=list)
    cash: list[float] = field(default_factory=list)
    deposits: list[float] = field(default_factory=list)
    inflow: list[float] = field(default_factory=list)
    outflow: list[float] = field(default_factory=list)
    returns: list[float] = field(default_factory=list)


def run(
    ops: list[Op], market: Market, today: str, watch: Callable[[str, Ledger, dict], None] | None = None
) -> tuple[Ledger, History]:
    """Odtwarza portfel dzień po dniu od pierwszej operacji do dziś. `watch` widzi stan z końca każdego dnia."""
    ledger, history = Ledger(), History()
    if not ops:
        return ledger, history
    day, end = date.fromisoformat(ops[0].day), date.fromisoformat(max(today, ops[-1].day))
    index, previous = 0, 0.0
    while day <= end:
        key = day.isoformat()
        inflow = outflow = moved = 0.0
        traded = False
        while index < len(ops) and ops[index].day == key:
            op = ops[index]
            ledger.apply(op)
            if op.kind == "transfer":
                moved += op.amount  # przelew między własnymi rachunkami znosi się do zera
            elif op.kind in EXTERNAL:
                inflow += max(op.amount, 0.0)
                outflow += max(-op.amount, 0.0)
            traded = True
            index += 1
        inflow += max(moved, 0.0)
        outflow += max(-moved, 0.0)
        if traded or day == end:
            quantities = ledger.quantities()
        value = ledger.cash + sum(q * ledger.price(market, s, key) for s, q in quantities.items())
        if watch:
            watch(key, ledger, quantities)
        # Wpłaty pracują od rana, wypłaty wychodzą wieczorem.
        base = previous + inflow
        daily = (value + outflow) / base - 1 if base > 1 else 0.0
        history.days.append(key)
        history.value.append(value)
        history.cash.append(ledger.cash)
        history.deposits.append(ledger.net_deposits)
        history.inflow.append(inflow)
        history.outflow.append(outflow)
        history.returns.append(daily)
        previous = value
        day += timedelta(days=1)
    return ledger, history


def xirr(flows: list[tuple[str, float]]) -> float | None:
    """Stopa roczna ważona wpłatami. Wpłaty ujemne, wypłaty i wartość końcowa dodatnie."""
    flows = [(d, a) for d, a in flows if abs(a) > 0.005]
    if not flows or not (any(a > 0 for _, a in flows) and any(a < 0 for _, a in flows)):
        return None
    start = date.fromisoformat(min(d for d, _ in flows))
    timed = [((date.fromisoformat(d) - start).days / YEAR, a) for d, a in flows]
    if max(t for t, _ in timed) == 0:
        return None

    def npv(rate: float) -> float:
        return sum(a / (1 + rate) ** t for t, a in timed)

    low, high = -0.9999, 1.0
    while npv(high) > 0 and high < 1e6:
        high *= 4
    if npv(low) * npv(high) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        if npv(low) * npv(middle) <= 0:
            high = middle
        else:
            low = middle
        if high - low < 1e-9:
            break
    return (low + high) / 2


def compound(returns: Iterable[float]) -> float:
    total = 1.0
    for r in returns:
        total *= 1 + r
    return total - 1


def weekday_returns(days: list[str], returns: list[float]) -> list[float]:
    """Weekendowe zmiany (np. odsetki) doliczone do najbliższego dnia roboczego."""
    result, carry = [], 0.0
    for day, value in zip(days, returns):
        carry = (1 + carry) * (1 + value) - 1
        if date.fromisoformat(day).weekday() < 5:
            result.append(carry)
            carry = 0.0
    return result


def metrics(history: History, start: int, risk_free: float) -> dict:
    """Wskaźniki dla okresu od indeksu `start`; dzień wcześniejszy jest punktem odniesienia."""
    days, returns = history.days[start:], history.returns[start:]
    opening = history.value[start - 1] if start else 0.0
    closing = history.value[-1]
    span = len(days) + (0 if start else -1)
    twr = compound(returns)

    flows = [(history.days[start - 1], -opening)] if start else []
    flows += [(d, o - i) for d, i, o in zip(days, history.inflow[start:], history.outflow[start:])]
    flows.append((days[-1], closing))
    net_flow = sum(history.inflow[start:]) - sum(history.outflow[start:])

    index, peak, peak_day = 1.0, 1.0, days[0]
    drawdowns, worst, worst_from, worst_to = [], 0.0, None, None
    worst_peak = worst_index = 1.0
    for day, value in zip(days, returns):
        index *= 1 + value
        if index > peak:
            peak, peak_day = index, day
        drop = index / peak - 1
        drawdowns.append(drop)
        if drop < worst:
            worst, worst_from, worst_to = drop, peak_day, day
            worst_peak, worst_index = peak, index

    working = weekday_returns(days, returns)
    volatility = sharpe = mean = deviation = None
    if len(working) >= 60:
        mean = sum(working) / len(working)
        deviation = math.sqrt(sum((r - mean) ** 2 for r in working) / (len(working) - 1))
        volatility = deviation * math.sqrt(252)
        if volatility > 1e-4:
            sharpe = (mean * 252 - risk_free) / volatility

    annual = xirr(flows) if span >= 30 else None
    first = date.fromisoformat(flows[0][0])
    months: dict[str, list[float]] = defaultdict(list)
    for day, value in zip(days, returns):
        months[day[:7]].append(value)
    explain = {
        "from": history.days[start - 1] if start else days[0],
        "to": days[-1],
        "opening": opening,
        "closing": closing,
        "inflow": sum(history.inflow[start:]),
        "outflow": sum(history.outflow[start:]),
        "chain": [[month, compound(values)] for month, values in months.items()],
        "sessions": len(working),
        "mean": mean,
        "deviation": deviation,
        "risk_free": risk_free,
        "peak_index": worst_peak,
        "trough_index": worst_index,
        "flows": [
            {
                "day": day,
                "amount": amount,
                "years": (years := (date.fromisoformat(day) - first).days / YEAR),
                "present": amount / (1 + annual) ** years,
            }
            for day, amount in flows
            if abs(amount) > 0.005
        ]
        if annual is not None
        else [],
    }
    return {
        "explain": explain,
        "days": span,
        "profit": closing - opening - net_flow,
        "net_flow": net_flow,
        "twr": twr,
        "twr_annual": (1 + twr) ** (YEAR / span) - 1 if span >= 365 and twr > -1 else None,
        "xirr": annual,
        "volatility": volatility,
        "sharpe": sharpe,
        "max_drawdown": worst,
        "max_drawdown_from": worst_from,
        "max_drawdown_to": worst_to,
        "current_drawdown": drawdowns[-1] if drawdowns else 0.0,
        "drawdowns": drawdowns,
    }


def periods(history: History) -> dict:
    """Stopy zwrotu miesiąc po miesiącu i rok po roku."""
    months: dict[str, list[float]] = defaultdict(list)
    years: dict[str, list[float]] = defaultdict(list)
    for day, value in zip(history.days, history.returns):
        months[day[:7]].append(value)
        years[day[:4]].append(value)
    return {
        "months": {k: compound(v) for k, v in months.items()},
        "years": {k: compound(v) for k, v in years.items()},
    }


def period_days(history: History, key: str) -> list[dict]:
    """Dzienne dane jednego miesiąca (RRRR-MM), z których powstaje jego stopa zwrotu."""
    return [
        {
            "day": day,
            "before": history.value[i - 1] if i else 0.0,
            "inflow": history.inflow[i],
            "outflow": history.outflow[i],
            "value": history.value[i],
            "return": history.returns[i],
        }
        for i, day in enumerate(history.days)
        if day.startswith(key)
    ]


def benchmark(
    history: History, start: int, price_at: Callable[[str], float | None]
) -> dict | None:
    """Indeks porównawczy w PLN oraz wynik tych samych wpłat ulokowanych w benchmarku."""
    days = history.days[start:]
    base_day = history.days[start - 1] if start else days[0]
    base = price_at(base_day)
    if not base:
        return None
    twr, last = [], base
    units = (history.value[start - 1] if start else 0.0) / base
    for day, inflow, outflow in zip(days, history.inflow[start:], history.outflow[start:]):
        last = price_at(day) or last
        units += (inflow - outflow) / last
        twr.append(last / base - 1)
    return {"twr": twr, "same_flows_value": units * last, "first": base, "last": last}
