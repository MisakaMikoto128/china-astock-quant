from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import (  # noqa: E402
    BacktestConfig,
    BacktestEngine,
    Order,
    StrategyContext,
    compute_fees,
)
from strategies.base import BaseStrategy  # noqa: E402


def _make_data(n_days: int = 50) -> dict[str, pd.DataFrame]:
    idx = pd.date_range(start="2024-01-02", periods=n_days, freq="B")
    # Symbol A: shenzhen 000001, linear ramp 10 -> 14
    a_close = np.linspace(10.0, 14.0, n_days)
    a = pd.DataFrame(
        {
            "open": a_close,
            "high": a_close * 1.01,
            "low": a_close * 0.99,
            "close": a_close,
            "volume": np.full(n_days, 1_000_000),
        },
        index=idx,
    )
    # Symbol B: shanghai 600000, linear ramp 20 -> 18
    b_close = np.linspace(20.0, 18.0, n_days)
    b = pd.DataFrame(
        {
            "open": b_close,
            "high": b_close * 1.01,
            "low": b_close * 0.99,
            "close": b_close,
            "volume": np.full(n_days, 1_000_000),
        },
        index=idx,
    )
    return {"000001": a, "600000": b}


class _BuyDay4SellDay9Strategy(BaseStrategy):
    """Submit buy AND same-day sell on day 4 (both queue for day 5).
    On day 5 the buy fills at open and locks shares (T+1); the sell is rejected.
    Submit a real sell on day 9 -> fills day 10 open.
    """

    def __init__(self) -> None:
        super().__init__()
        self.attempted_same_day_sell: bool = False
        self._day: int = -1

    def on_bar(self, date: pd.Timestamp, ctx: StrategyContext) -> list[Order]:
        self._day += 1
        day = self._day

        orders: list[Order] = []
        if day == 4:
            self.attempted_same_day_sell = True
            orders.append(Order(symbol="000001", side="buy", quantity=100, order_type="market"))
            orders.append(Order(symbol="000001", side="sell", quantity=100, order_type="market"))
        elif day == 9:
            orders.append(Order(symbol="000001", side="sell", quantity=100, order_type="market"))
        return orders


class _NoopStrategy(BaseStrategy):
    def on_bar(self, date: pd.Timestamp, ctx: StrategyContext) -> list[Order]:
        return []


def test_round_trip_buy_sell_with_t_plus_1_and_fees():
    cfg = BacktestConfig(initial_cash=100_000.0)
    data = _make_data(50)
    strat = _BuyDay4SellDay9Strategy()
    engine = BacktestEngine(cfg, strat, data)
    result = engine.run()

    # Two trades: a buy and a sell. The same-day sell on day 5 must NOT appear.
    assert len(result.trades) == 2
    buy_row = result.trades.iloc[0]
    sell_row = result.trades.iloc[1]
    assert buy_row["side"] == "buy"
    assert sell_row["side"] == "sell"
    assert buy_row["quantity"] == 100
    assert sell_row["quantity"] == 100
    assert strat.attempted_same_day_sell is True

    # Buy fills on day index 5 at open with +5bps slippage.
    df_a = data["000001"]
    buy_open = float(df_a.iloc[5]["open"])
    sell_open = float(df_a.iloc[10]["open"])
    slip = cfg.slippage_bps / 10_000.0
    expected_buy_price = buy_open * (1.0 + slip)
    expected_sell_price = sell_open * (1.0 - slip)
    assert buy_row["price"] == pytest.approx(expected_buy_price)
    assert sell_row["price"] == pytest.approx(expected_sell_price)

    # 000001 is shenzhen -> no transfer fee
    notional_buy = 100 * expected_buy_price
    expected_buy_fees = max(notional_buy * cfg.commission_rate, cfg.commission_min)
    assert buy_row["fees"] == pytest.approx(expected_buy_fees)

    notional_sell = 100 * expected_sell_price
    expected_sell_fees = (
        max(notional_sell * cfg.commission_rate, cfg.commission_min)
        + notional_sell * cfg.stamp_duty
    )
    assert sell_row["fees"] == pytest.approx(expected_sell_fees)

    expected_cash = (
        100_000.0
        - 100 * expected_buy_price
        - expected_buy_fees
        + 100 * expected_sell_price
        - expected_sell_fees
    )
    assert result.cash_history.iloc[-1] == pytest.approx(expected_cash, abs=0.01)
    assert result.final_equity == pytest.approx(expected_cash, abs=0.01)


def test_lot_rounding_below_lot_is_rejected():
    cfg = BacktestConfig(initial_cash=100_000.0)
    data = _make_data(20)

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == data["000001"].index[2]:
                return [Order(symbol="000001", side="buy", quantity=50, order_type="market")]
            return []

    engine = BacktestEngine(cfg, S(), data)
    result = engine.run()
    assert len(result.trades) == 0
    assert result.cash_history.iloc[-1] == pytest.approx(100_000.0)


def test_lot_rounding_floors_to_lot_multiple():
    cfg = BacktestConfig(initial_cash=100_000.0)
    data = _make_data(20)

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == data["000001"].index[2]:
                # 250 should round to 200
                return [Order(symbol="000001", side="buy", quantity=250, order_type="market")]
            return []

    engine = BacktestEngine(cfg, S(), data)
    result = engine.run()
    assert len(result.trades) == 1
    assert result.trades.iloc[0]["quantity"] == 200


def test_overdraw_rejected_or_clipped():
    cfg = BacktestConfig(initial_cash=1_000.0)
    data = _make_data(10)

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == data["000001"].index[2]:
                return [Order(symbol="000001", side="buy", quantity=10_000, order_type="market")]
            return []

    engine = BacktestEngine(cfg, S(), data)
    result = engine.run()
    # cash too small for any 100-lot at price ~10.8 -> rejected entirely
    assert len(result.trades) == 0
    assert result.cash_history.iloc[-1] == pytest.approx(1_000.0)


def test_sh_symbol_has_transfer_fee():
    fee_sh = compute_fees(BacktestConfig(initial_cash=1.0), "600000", "buy", 100, 20.0)
    fee_sz = compute_fees(BacktestConfig(initial_cash=1.0), "000001", "buy", 100, 20.0)
    # SH must include 0.002% transfer fee
    cfg = BacktestConfig(initial_cash=1.0)
    notional = 100 * 20.0
    expected_diff = notional * cfg.transfer_fee
    assert fee_sh - fee_sz == pytest.approx(expected_diff)


def test_commission_min_applied():
    cfg = BacktestConfig(initial_cash=1.0)
    # tiny notional so commission_rate * notional << commission_min
    fee = compute_fees(cfg, "000001", "buy", 100, 0.5)
    # notional 50, rate 2.5e-4 -> 0.0125; min 5 applies
    assert fee == pytest.approx(5.0)


def test_stamp_duty_only_on_sell():
    cfg = BacktestConfig(initial_cash=1.0)
    notional = 100 * 20.0
    buy_fee = compute_fees(cfg, "000001", "buy", 100, 20.0)
    sell_fee = compute_fees(cfg, "000001", "sell", 100, 20.0)
    expected_diff = notional * cfg.stamp_duty
    assert sell_fee - buy_fee == pytest.approx(expected_diff)


def test_engine_no_orders_keeps_cash_flat():
    cfg = BacktestConfig(initial_cash=50_000.0)
    data = _make_data(30)
    engine = BacktestEngine(cfg, _NoopStrategy(), data)
    result = engine.run()
    assert result.cash_history.iloc[-1] == pytest.approx(50_000.0)
    assert result.final_equity == pytest.approx(50_000.0)
    assert result.trades.empty
    assert len(result.equity_curve) == 30


def test_engine_rejects_bad_data():
    cfg = BacktestConfig(initial_cash=1000.0)
    bad = pd.DataFrame({"close": [1.0, 2.0]}, index=pd.date_range("2024-01-01", periods=2))
    with pytest.raises(ValueError):
        BacktestEngine(cfg, _NoopStrategy(), {"X": bad})


def test_strategy_context_history_window():
    cfg = BacktestConfig(initial_cash=10_000.0)
    data = _make_data(20)
    captured: dict = {}

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == data["000001"].index[5]:
                captured["hist"] = ctx.history("000001", 3)
            return []

    engine = BacktestEngine(cfg, S(), data)
    engine.run()
    h = captured["hist"]
    assert len(h) == 3
    # Last row is the current bar
    assert h.index[-1] == data["000001"].index[5]


def test_limit_order_fills_when_in_range():
    cfg = BacktestConfig(initial_cash=100_000.0, slippage_bps=0.0)
    data = _make_data(10)
    df_a = data["000001"]
    # Day index 3 has open ~ 10.something. Use a buy limit ABOVE the low so it fills.
    target_low = float(df_a.iloc[3]["low"])
    target_open = float(df_a.iloc[3]["open"])
    limit_px = max(target_low + 0.001, target_open)

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == df_a.index[2]:
                return [
                    Order(
                        symbol="000001",
                        side="buy",
                        quantity=100,
                        order_type="limit",
                        limit_price=limit_px,
                    )
                ]
            return []

    engine = BacktestEngine(cfg, S(), data)
    result = engine.run()
    assert len(result.trades) == 1
    assert result.trades.iloc[0]["side"] == "buy"


def test_limit_order_does_not_fill_when_out_of_range():
    cfg = BacktestConfig(initial_cash=100_000.0)
    data = _make_data(10)
    df_a = data["000001"]
    # Set buy limit way below low -> should not fill
    target_low = float(df_a.iloc[3]["low"])
    limit_px = target_low - 5.0

    class S(BaseStrategy):
        def on_bar(self, date, ctx):
            if date == df_a.index[2]:
                return [
                    Order(
                        symbol="000001",
                        side="buy",
                        quantity=100,
                        order_type="limit",
                        limit_price=limit_px,
                    )
                ]
            return []

    engine = BacktestEngine(cfg, S(), data)
    result = engine.run()
    assert len(result.trades) == 0
