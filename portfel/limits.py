"""Roczne limity wpłat na IKE i IKZE (w złotych).

IKE to 300%, a IKZE 120% (przy działalności gospodarczej 180%) prognozowanego
przeciętnego wynagrodzenia. Nowy rok dopisz po obwieszczeniu w Monitorze Polskim.
"""

from __future__ import annotations

import sqlite3
from datetime import date

LIMITS = {
    # rok: (IKE, IKZE, IKZE przy działalności)
    2021: (15777.00, 6310.80, 9466.20),
    2022: (17766.00, 7106.40, 10659.60),
    2023: (20805.00, 8322.00, 12483.00),
    2024: (23472.00, 9388.80, 14083.20),
    2025: (26019.00, 10407.60, 15611.40),
    2026: (28260.00, 11304.00, 16956.00),
    2027: (30099.00, 12039.60, 18059.40),
}


def limit_for(kind: str, year: int, self_employed: bool) -> float | None:
    row = LIMITS.get(year)
    if row is None:
        return None
    return row[0] if kind == "ike" else row[2] if self_employed else row[1]


def usage(conn: sqlite3.Connection, settings: dict[str, str], today: date) -> dict:
    """Wpłaty rok po roku. Przeniesienia z innej instytucji nie zużywają limitu."""
    self_employed = settings["ikze_self_employed"] == "1"
    result: dict = {
        "year": today.year,
        "days_left": (date(today.year, 12, 31) - today).days,
        "tax_rate": float(settings["ikze_tax_rate"]),
        "kinds": {},
    }
    for kind in ("ike", "ikze"):
        accounts = [dict(r) for r in conn.execute("SELECT id, name FROM accounts WHERE type = ?", (kind,))]
        paid = {
            int(r["year"]): r["paid"]
            for r in conn.execute(
                """SELECT substr(o.ts, 1, 4) AS year, SUM(o.amount) AS paid
                   FROM ops o JOIN accounts a ON a.id = o.account_id
                   WHERE a.type = ? AND o.kind IN ('deposit', 'transfer') AND o.amount > 0
                   GROUP BY year""",
                (kind,),
            )
        }
        years = sorted(set(paid) | {today.year}, reverse=True)
        next_limit = limit_for(kind, today.year + 1, self_employed)
        result["kinds"][kind] = {
            "accounts": accounts,
            "next_limit": next_limit,
            "years": [
                {"year": y, "paid": paid.get(y, 0.0), "limit": limit_for(kind, y, self_employed)}
                for y in years
            ],
        }
    return result
