import math

import pytest

from portfel.engine import (
    Market, Op, Series, benchmark, metrics, periods, run, weekday_returns, xirr,
)


def market(prices=None, fx=None, currency=None, splits=None):
    return Market(
        {k: Series(v) for k, v in (prices or {}).items()},
        {k: Series(v) for k, v in (fx or {}).items()},
        currency or {},
        splits or {},
    )


def op(day, kind, amount=0.0, symbol=None, qty=None, price=None, account=1, id=0):
    return Op(id, account, day, kind, symbol, qty, price, amount)


def test_fifo_and_profit_breakdown_add_up_to_value():
    ops = [
        op("2025-01-02", "deposit", 1000),
        op("2025-01-02", "buy", -500, "AAA.PL", 10, 50),
        op("2025-01-03", "buy", -300, "AAA.PL", 5, 60),
        op("2025-01-06", "sell", 840, "AAA.PL", 12, 70),
        op("2025-01-07", "dividend", 10, "AAA.PL"),
        op("2025-01-07", "tax", -1.9, "AAA.PL"),
    ]
    ledger, history = run(ops, market({"AAA.PL": [("2025-01-02", 50), ("2025-01-07", 80)]}), "2025-01-07")
    # FIFO: 10 szt. po 50 i 2 szt. po 60 = 620 kosztu, więc zysk 840 - 620 = 220.
    assert ledger.realised["AAA.PL"] == pytest.approx(220)
    assert [round(c.cost, 2) for c in ledger.closed] == [500, 120]
    holding = ledger.holdings[1, "AAA.PL"]
    assert (holding.qty, holding.cost) == (pytest.approx(3), pytest.approx(180))
    assert history.value[-1] == pytest.approx(1000 - 500 - 300 + 840 + 10 - 1.9 + 3 * 80)
    unrealised = 3 * 80 - 180
    assert history.value[-1] == pytest.approx(1000 + 220 + unrealised + 10 - 1.9)


def test_sale_closes_the_chosen_position():
    ops = [
        Op(1, 1, "2025-01-02", "buy", "AAA.PL", 5, 10, -50, "a"),
        Op(2, 1, "2025-01-03", "buy", "AAA.PL", 5, 20, -100, "b"),
        Op(3, 1, "2025-01-04", "sell", "AAA.PL", 6, 30, 180, "b"),
    ]
    ledger, _ = run(ops, market(), "2025-01-04")
    # 5 szt. ze wskazanej pozycji i 1 najstarsza, bo wskazana się skończyła.
    assert ledger.realised["AAA.PL"] == pytest.approx(180 - 100 - 10)
    assert ledger.holdings[1, "AAA.PL"].qty == pytest.approx(4)


def test_twr_ignores_deposits():
    # +10%, potem wpłata 1000 i +10% całości: TWR = 21% niezależnie od wielkości wpłaty.
    ops = [
        op("2025-01-01", "deposit", 1000),
        op("2025-01-01", "buy", -1000, "AAA.PL", 10, 100),
        op("2025-01-03", "deposit", 1100),
        op("2025-01-03", "buy", -1100, "AAA.PL", 10, 110),
    ]
    prices = {"AAA.PL": [("2025-01-01", 100), ("2025-01-02", 110), ("2025-01-04", 121)]}
    _, history = run(ops, market(prices), "2025-01-04")
    result = metrics(history, 0, 0.04)
    assert result["twr"] == pytest.approx(0.21)
    assert result["profit"] == pytest.approx(20 * 121 - 2100)


def test_withdrawal_is_not_a_loss():
    ops = [op("2025-01-01", "deposit", 1000), op("2025-01-02", "withdrawal", -1000)]
    _, history = run(ops, market(), "2025-01-03")
    assert history.returns == [0, 0, 0]
    assert history.value[-1] == 0


def test_range_metrics_start_from_previous_day():
    ops = [op("2025-01-01", "deposit", 1000), op("2025-01-01", "buy", -1000, "AAA.PL", 10, 100)]
    prices = {"AAA.PL": [("2025-01-01", 100), ("2025-01-02", 200), ("2025-01-03", 100)]}
    _, history = run(ops, market(prices), "2025-01-03")
    result = metrics(history, 2, 0.0)
    assert result["twr"] == pytest.approx(-0.5)
    assert result["profit"] == pytest.approx(-1000)
    assert result["max_drawdown"] == pytest.approx(-0.5)


def test_foreign_price_uses_fx_and_missing_price_uses_last_trade():
    ops = [
        op("2025-01-01", "deposit", 5000),
        op("2025-01-01", "buy", -800, "AAPL.US", 2, 100),
        op("2025-01-01", "buy", -300, "XYZ.PL", 3, 100),
    ]
    mk = market(
        {"AAPL.US": [("2025-01-01", 100), ("2025-01-02", 110)]},
        {"USD": [("2025-01-01", 4.0), ("2025-01-02", 4.1)]},
        {"AAPL.US": "USD"},
    )
    _, history = run(ops, mk, "2025-01-02")
    assert history.value[-1] == pytest.approx(3900 + 2 * 110 * 4.1 + 3 * 100)


def test_xirr():
    assert xirr([("2024-01-01", -1000), ("2025-01-01", 1100)]) == pytest.approx(0.1, abs=2e-3)
    assert xirr([("2024-01-01", -1000), ("2025-01-01", 500)]) == pytest.approx(-0.5, abs=2e-3)
    assert xirr([("2024-01-01", 1000)]) is None


@pytest.mark.parametrize(
    "trade_price, expected",
    [(1000, 10.0), (100, 1.0), (None, 10.0)],
    ids=["sztuki sprzed splitu", "sztuki już przeliczone", "brak ceny"],
)
def test_split_factor(trade_price, expected):
    # Yahoo podaje kursy po splicie 10:1, więc przed splitem też widzi okolice 100.
    mk = market({"NVDA.US": [("2024-06-03", 105), ("2024-06-10", 120)]}, splits={"NVDA.US": [("2024-06-10", 10)]})
    assert mk.split_factor("NVDA.US", "2024-06-03", trade_price) == expected
    assert mk.split_factor("NVDA.US", "2024-06-11", trade_price) == 1.0


def test_selling_more_than_history_is_reported():
    ledger, history = run([op("2025-01-01", "sell", 100, "AAA.PL", 1, 100)], market(), "2025-01-01")
    assert ledger.oversold == {"AAA.PL": 1}
    assert history.value == [100]


def test_shares_added_without_cost():
    ops = [op("2025-01-01", "deposit", 100), op("2025-01-02", "shares", 0, "SPIN.PL", 4)]
    ledger, history = run(ops, market({"SPIN.PL": [("2025-01-02", 5)]}), "2025-01-02")
    assert ledger.quantities() == {"SPIN.PL": 4}
    assert history.value[-1] == 120


def test_weekend_return_moves_to_monday():
    result = weekday_returns(["2025-01-03", "2025-01-04", "2025-01-05", "2025-01-06"], [0.0, 0.1, 0.0, 0.1])
    assert result == [0.0, pytest.approx(0.21)]


def test_periods_compound():
    ops = [op("2025-01-30", "deposit", 1000), op("2025-01-30", "buy", -1000, "AAA.PL", 10, 100)]
    prices = {"AAA.PL": [("2025-01-30", 100), ("2025-01-31", 110), ("2025-02-01", 99)]}
    _, history = run(ops, market(prices), "2025-02-01")
    result = periods(history)
    assert result["months"]["2025-01"] == pytest.approx(0.10)
    assert result["months"]["2025-02"] == pytest.approx(-0.10)
    assert result["years"]["2025"] == pytest.approx(-0.01)


def test_benchmark_with_same_flows():
    ops = [op("2025-01-01", "deposit", 1000), op("2025-01-03", "deposit", 1000)]
    _, history = run(ops, market(), "2025-01-04")
    prices = Series([("2025-01-01", 100), ("2025-01-03", 200), ("2025-01-04", 300)])
    result = benchmark(history, 0, prices.at_or_first)
    # 10 jednostek po 100 i 5 po 200, razem 15 po 300.
    assert result["same_flows_value"] == pytest.approx(4500)
    assert result["twr"][-1] == pytest.approx(2.0)


def test_sharpe_needs_enough_days():
    _, history = run([op("2025-01-01", "deposit", 1000)], market(), "2025-01-20")
    result = metrics(history, 0, 0.04)
    assert result["sharpe"] is None and result["volatility"] is None and result["xirr"] is None
    assert not math.isnan(result["twr"])
