from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.portfolio import Portfolio  # noqa: E402


def test_buy_then_sell_round_trip():
    p = Portfolio(cash=100_000.0)
    p.buy("000001", 100, 10.0, fees=5.0)
    assert p.cash == pytest.approx(100_000.0 - 1000.0 - 5.0)
    assert p.positions["000001"].quantity == 100
    assert p.positions["000001"].avg_cost == pytest.approx((1000.0 + 5.0) / 100)
    assert p.available_to_sell("000001") == 0  # T+1 locked

    p.release_t_plus_1()
    assert p.available_to_sell("000001") == 100

    p.sell("000001", 100, 12.0, fees=5.0)
    assert p.cash == pytest.approx(100_000.0 - 1000.0 - 5.0 + 1200.0 - 5.0)
    assert p.positions["000001"].quantity == 0


def test_mark_to_market():
    p = Portfolio(cash=50_000.0)
    p.buy("600000", 200, 20.0, fees=10.0)
    # cash = 50000 - 4000 - 10 = 45990
    # holdings @ 20 -> 4000 ; equity = 49990
    eq = p.mark_to_market({"600000": 20.0})
    assert eq == pytest.approx(49_990.0)
    eq2 = p.mark_to_market({"600000": 25.0})
    # holdings @25 -> 5000; cash 45990 -> 50990
    assert eq2 == pytest.approx(50_990.0)


def test_t_plus_1_blocks_same_day_sell():
    p = Portfolio(cash=10_000.0)
    p.buy("000001", 100, 5.0, fees=5.0)
    assert p.available_to_sell("000001") == 0
    with pytest.raises(ValueError):
        p.sell("000001", 100, 6.0, fees=5.0)
    p.release_t_plus_1()
    p.sell("000001", 100, 6.0, fees=5.0)
    assert p.positions["000001"].quantity == 0


def test_oversell_rejected():
    p = Portfolio(cash=10_000.0)
    p.buy("000001", 100, 5.0, fees=5.0)
    p.release_t_plus_1()
    with pytest.raises(ValueError):
        p.sell("000001", 200, 6.0, fees=5.0)


def test_buy_with_insufficient_cash_rejected():
    p = Portfolio(cash=100.0)
    with pytest.raises(ValueError):
        p.buy("000001", 100, 5.0, fees=5.0)


def test_avg_cost_with_two_buys():
    p = Portfolio(cash=100_000.0)
    p.buy("000001", 100, 10.0, fees=5.0)
    p.buy("000001", 100, 12.0, fees=5.0)
    pos = p.positions["000001"]
    assert pos.quantity == 200
    expected_total = 100 * 10.0 + 5.0 + 100 * 12.0 + 5.0
    assert pos.avg_cost == pytest.approx(expected_total / 200)


def test_available_to_sell_zero_for_unknown_symbol():
    p = Portfolio(cash=1000.0)
    assert p.available_to_sell("999999") == 0
