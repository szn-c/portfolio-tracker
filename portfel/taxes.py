"""Podatek przy wypłacie z IKE i IKZE oraz roczny podatek od aktywów na OKI.

Szacunki, nie porada podatkowa. Kwoty podatku zaokrąglane są do pełnych złotych.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from .db import get_settings
from .engine import History, Market, load_ops, run

BELKA = 0.19
IKZE_RETIREMENT = 0.10
SCALE_THRESHOLD, SCALE_LOW, SCALE_HIGH, SCALE_REDUCTION = 120_000.0, 0.12, 0.32, 3_600.0

# Ustawa z 3 lipca 2026 r. o osobistych kontach inwestycyjnych (Dz.U. 2026 poz. 1098).
OKI_START = date(2027, 1, 1)
OKI_EXEMPTION = 100_000.0
OKI_SAVINGS_EXEMPTION = 25_000.0
# Od 2028 r. stawka to 19% stopy referencyjnej NBP z 31 października poprzedniego roku,
# nie mniej niż 0,1%. Dopisz ją tutaj, gdy będzie znana.
OKI_RATES = {2027: 0.0085}

POLISH_ETF = re.compile(r"^ETF\w*?(W20|M40|S80|WIG|TBSP|DIV)", re.IGNORECASE)


def scale_tax(income: float) -> float:
    """PIT według skali z kwotą wolną 30 tys. zł."""
    low = min(income, SCALE_THRESHOLD) * SCALE_LOW
    high = max(0.0, income - SCALE_THRESHOLD) * SCALE_HIGH
    return max(0.0, low + high - SCALE_REDUCTION)


def remaining_contributions(history: History) -> float:
    """Wpłaty przypadające na środki, które zostały. Wypłata zabiera ich proporcjonalną część."""
    paid = 0.0
    for value, inflow, outflow in zip(history.value, history.inflow, history.outflow):
        paid += inflow
        if outflow > 0:
            before = value + outflow
            paid *= max(0.0, 1 - outflow / before) if before > 0 else 0.0
    return paid


def exit_tax(kind: str, value: float, paid: float, settings: dict[str, str]) -> dict:
    """Podatek, gdyby całe konto wypłacić teraz, przed osiągnięciem wieku emerytalnego."""
    value = max(value, 0.0)
    result: dict = {"kind": kind, "value": value, "paid": paid}
    if kind == "ike":
        base = max(0.0, value - paid)
        tax = float(round(base * BELKA))
        result |= {"base": base, "rate": BELKA, "method": "ryczalt", "tax": tax, "retirement_tax": 0.0}
    else:
        bracket = float(settings["ikze_tax_rate"])
        income = settings["scale_income"]
        if income or bracket == 19:
            # Liniowiec bez dochodów na skali zaczyna od zera, bo zwrot rozlicza się na skali.
            other = float(income or 0)
            before, after = scale_tax(other), scale_tax(other + value)
            tax = float(round(after - before))
            result |= {"method": "skala", "income": other, "scale_before": before, "scale_after": after}
        else:
            tax = float(round(value * bracket / 100))
            result |= {"method": "stawka"}
        result |= {
            "base": value,
            "rate": bracket / 100,
            "tax": tax,
            "retirement_tax": float(round(value * IKZE_RETIREMENT)),
        }
    result["net"] = value - result["tax"]
    return result


def exits(conn: sqlite3.Connection, today: date) -> list[dict]:
    settings, market = get_settings(conn), Market.load(conn)
    rows = []
    for account in conn.execute("SELECT * FROM accounts WHERE type IN ('ike', 'ikze') ORDER BY id").fetchall():
        ops = load_ops(conn, [account["id"]], market)
        if not ops:
            continue
        _, history = run(ops, market, today.isoformat())
        rows.append(
            {
                "account_id": account["id"],
                "name": account["name"],
                "transferred": any(op.kind == "transfer_in" for op in ops),
                **exit_tax(account["type"], history.value[-1], remaining_contributions(history), settings),
            }
        )
    return rows


def qualifies_by_default(symbol: str, asset_class: str | None) -> bool:
    """Wstępna ocena, czy instrument wchodzi do zwolnienia OKI; można ją zmienić ręcznie.

    Zwolnienie obejmuje akcje spółek z kapitałem w złotych i fundusze z polskimi aktywami.
    """
    if not symbol.split("_")[0].endswith(".PL"):
        return False
    return bool(POLISH_ETF.match(symbol)) if asset_class == "ETF" or symbol.startswith("ETF") else True


def oki(conn: sqlite3.Connection, today: date) -> dict:
    """Średnia wartość aktywów w roku i podatek, osobno dla aktywów w zwolnieniu i poza nim."""
    year = max(today.year, OKI_START.year)
    accounts = conn.execute("SELECT * FROM accounts WHERE type = 'oki' ORDER BY id").fetchall()
    market = Market.load(conn)
    qualified = {}
    symbols = conn.execute(
        """SELECT DISTINCT i.symbol, i.name, i.asset_class, i.oki_exempt FROM instruments i
           JOIN ops o ON o.symbol = i.symbol JOIN accounts a ON a.id = o.account_id WHERE a.type = 'oki'"""
    ).fetchall()
    for r in symbols:
        chosen = r["oki_exempt"]
        qualified[r["symbol"]] = (
            bool(chosen) if chosen is not None else qualifies_by_default(r["symbol"], r["asset_class"])
        )
    rows = []
    for account in accounts:
        ops = load_ops(conn, [account["id"]], market)
        if not ops:
            continue
        sums = {True: 0.0, False: 0.0}
        days = 0
        cash_qualifies = account["currency"] == "PLN"

        def watch(day: str, ledger, quantities: dict[str, float]) -> None:
            nonlocal days
            if day < f"{year}-01-01" or day > f"{year}-12-31":
                return
            days += 1
            sums[cash_qualifies] += max(ledger.cash, 0.0)
            for symbol, qty in quantities.items():
                sums[qualified.get(symbol, False)] += qty * ledger.price(market, symbol, day)

        _, history = run(ops, market, today.isoformat(), watch)
        if not days:
            continue
        # Wpłatę dolicza się tylko do wysokości wypłat z tego samego dnia, bo inaczej nie byłoby jej w wycenie.
        matched = sum(
            min(i, o) for d, i, o in zip(history.days, history.inflow, history.outflow) if d.startswith(str(year))
        )
        total = sums[True] + sums[False]
        share = sums[True] / total if total else 1.0
        rows.append(
            {
                "name": account["name"],
                "days": days,
                "value": history.value[-1],
                "matched": matched,
                "sum_exempt": sums[True],
                "sum_taxed": sums[False],
                "average_exempt": (sums[True] + matched * share) / days,
                "average_taxed": (sums[False] + matched * (1 - share)) / days,
            }
        )
    exempt = sum(r["average_exempt"] for r in rows)
    taxed = sum(r["average_taxed"] for r in rows)
    rate = OKI_RATES.get(year)
    base = max(0.0, exempt - OKI_EXEMPTION) + taxed
    return {
        "year": year,
        "started": today >= OKI_START,
        "has_account": bool(accounts),
        "rate": rate,
        "exemption": OKI_EXEMPTION,
        "savings_exemption": OKI_SAVINGS_EXEMPTION,
        "accounts": rows,
        "average_exempt": exempt,
        "average_taxed": taxed,
        "base": base,
        "tax": float(round(base * rate)) if rate is not None else None,
        "symbols": [
            {"symbol": r["symbol"], "name": r["name"] or r["symbol"], "exempt": qualified[r["symbol"]],
             "chosen": r["oki_exempt"] is not None}
            for r in symbols
        ],
    }
