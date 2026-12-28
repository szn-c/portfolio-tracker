import sqlite3
from datetime import date

import pytest

from portfel import taxes
from portfel.db import DEFAULT_SETTINGS, Database
from portfel.engine import Market, Op, Series, metrics, period_days, run


def settings(**changes):
    return {**DEFAULT_SETTINGS, **changes}


def test_ike_taxes_only_gain():
    result = taxes.exit_tax("ike", 12_000, 10_000, settings())
    assert (result["base"], result["tax"], result["net"]) == (2000, 380, 11_620)
    assert taxes.exit_tax("ike", 8_000, 10_000, settings())["tax"] == 0


def test_ikze_taxes_everything():
    assert taxes.exit_tax("ikze", 12_000, 10_000, settings())["tax"] == 1440
    assert taxes.exit_tax("ikze", 12_000, 10_000, settings(ikze_tax_rate="32"))["tax"] == 3840
    assert taxes.exit_tax("ikze", 12_000, 10_000, settings())["retirement_tax"] == 1200


def test_ikze_crossing_the_threshold():
    # 115 tys. dochodu + 15 tys. zwrotu: 5 tys. po 12% i 10 tys. po 32%.
    assert taxes.exit_tax("ikze", 15_000, 1, settings(scale_income="115000"))["tax"] == 600 + 3200
    # Liniowiec bez dochodów na skali korzysta z kwoty wolnej 30 tys. zł.
    assert taxes.exit_tax("ikze", 30_000, 1, settings(ikze_tax_rate="19"))["tax"] == 0
    assert taxes.exit_tax("ikze", 40_000, 1, settings(ikze_tax_rate="19"))["tax"] == 1200


def test_partial_withdrawal_takes_proportional_contributions():
    market = Market({"A.PL": Series([("2025-01-01", 100), ("2025-01-02", 200)])}, {}, {}, {})
    ops = [
        Op(1, 1, "2025-01-01", "deposit", None, None, None, 1000),
        Op(2, 1, "2025-01-01", "buy", "A.PL", 10, 100, -1000),
        Op(3, 1, "2025-01-03", "sell", "A.PL", 5, 200, 1000),
        Op(4, 1, "2025-01-03", "withdrawal", None, None, None, -1000),
    ]
    _, history = run(ops, market, "2025-01-03")
    assert taxes.remaining_contributions(history) == pytest.approx(500)


@pytest.mark.parametrize("symbol, kind, expected", [
    ("PZU.PL", "Akcje", True), ("ETFBW20TR.PL", "ETF", True), ("ETFBSPXPL.PL", "ETF", False),
    ("VWCE.DE", "ETF", False), ("MSFT.US", "Akcje", False),
])
def test_oki_default_exemption(symbol, kind, expected):
    assert taxes.qualifies_by_default(symbol, kind) is expected


def oki_database(tmp_path, ops):
    db = Database(tmp_path / "x.db")
    with db.connect() as conn:
        conn.execute("INSERT INTO accounts (id, name, type) VALUES (1, 'OKI', 'oki')")
        for kind, day, symbol, qty, amount in ops:
            conn.execute(
                "INSERT INTO ops (account_id, ts, kind, symbol, qty, amount) VALUES (1, ?, ?, ?, ?, ?)",
                (f"{day} 10:00:00", kind, symbol, qty, amount),
            )
            if symbol:
                conn.execute("INSERT OR IGNORE INTO instruments (symbol, currency) VALUES (?, 'PLN')", (symbol,))
    return db


def test_oki_average_exemption_and_rate(tmp_path):
    db = oki_database(tmp_path, [
        ("deposit", "2027-01-01", None, None, 190_000),
        ("buy", "2027-01-01", "VWCE.DE", 100, -40_000),
        ("deposit", "2027-01-03", None, None, 20_000),
    ])
    with db.connect() as conn:
        result = taxes.oki(conn, date(2027, 1, 4))
        # Dni 1-2: 150 tys. w zwolnieniu, dni 3-4: 170 tys., poza zwolnieniem stale 40 tys.
        assert result["average_exempt"] == pytest.approx(160_000)
        assert result["average_taxed"] == pytest.approx(40_000)
        assert result["base"] == pytest.approx(60_000 + 40_000)
        assert result["tax"] == 850
        conn.execute("UPDATE instruments SET oki_exempt = 1")
        assert taxes.oki(conn, date(2027, 1, 4))["base"] == pytest.approx(100_000)
        assert taxes.oki(conn, date(2028, 1, 4))["tax"] is None  # stawka jeszcze nieznana


def test_oki_same_day_deposit_and_withdrawal(tmp_path):
    db = oki_database(tmp_path, [
        ("deposit", "2027-02-01", None, None, 1000),
        ("deposit", "2027-02-02", None, None, 500),
        ("withdrawal", "2027-02-02", None, None, -300),
    ])
    with db.connect() as conn:
        account = taxes.oki(conn, date(2027, 2, 2))["accounts"][0]
    assert account["matched"] == 300
    assert account["average_exempt"] == pytest.approx((1000 + 1200 + 300) / 2)


def test_explained_numbers_reproduce_the_metrics():
    prices = [(f"2025-{m:02d}-{d:02d}", 100 + (m * 31 + d) % 17) for m in range(1, 7) for d in range(1, 28)]
    ops = [
        Op(1, 1, "2025-01-01", "deposit", None, None, None, 5000),
        Op(2, 1, "2025-01-01", "buy", "A.PL", 40, 100, -4000),
        Op(3, 1, "2025-03-05", "deposit", None, None, None, 700),
    ]
    _, history = run(ops, Market({"A.PL": Series(prices)}, {}, {}, {}), "2025-06-27")
    result = metrics(history, 0, 0.04)
    data = result["explain"]
    product = 1.0
    for _, value in data["chain"]:
        product *= 1 + value
    assert product - 1 == pytest.approx(result["twr"])
    assert sum(f["present"] for f in data["flows"]) == pytest.approx(0, abs=0.01)
    assert data["closing"] - data["opening"] - data["inflow"] + data["outflow"] == pytest.approx(result["profit"])
    assert data["trough_index"] / data["peak_index"] - 1 == pytest.approx(result["max_drawdown"])
    assert data["deviation"] * 252**0.5 == pytest.approx(result["volatility"])
    assert (data["mean"] * 252 - 0.04) / result["volatility"] == pytest.approx(result["sharpe"])
    for row in period_days(history, "2025-03"):
        assert (row["value"] + row["outflow"]) / (row["before"] + row["inflow"]) - 1 == pytest.approx(row["return"])


def test_old_database_accepts_oki_and_keeps_operations(tmp_path):
    path = tmp_path / "stara.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, number TEXT UNIQUE, name TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'zwykly' CHECK (type IN ('ike', 'ikze', 'zwykly')),
            currency TEXT NOT NULL DEFAULT 'PLN');
        CREATE TABLE ops (id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            ext_key TEXT, source TEXT NOT NULL DEFAULT 'xtb', ts TEXT NOT NULL, raw_type TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL, symbol TEXT, qty REAL, price REAL, amount REAL NOT NULL DEFAULT 0,
            comment TEXT NOT NULL DEFAULT '', UNIQUE (account_id, ext_key));
        INSERT INTO accounts VALUES (7, '123456', 'IKE', 'ike', 'PLN');
        INSERT INTO ops (account_id, ts, kind, amount) VALUES (7, '2026-01-01 10:00:00', 'deposit', 100);
    """)
    old.close()
    for _ in range(2):  # drugie otwarcie nie może niczego zmienić
        db = Database(path)
    with db.connect() as conn:
        assert conn.execute("SELECT account_id, amount FROM ops").fetchone()[:] == (7, 100)
        conn.execute("INSERT INTO accounts (name, type) VALUES ('OKI', 'oki')")
        conn.execute("DELETE FROM accounts WHERE id = 7")
        assert conn.execute("SELECT COUNT(*) FROM ops").fetchone()[0] == 0  # klucz obcy nadal działa
