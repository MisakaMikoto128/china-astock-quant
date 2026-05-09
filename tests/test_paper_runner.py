from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import Order  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from trading.paper_broker import PaperBroker  # noqa: E402
from trading.replay_runner import PaperRunner, order_to_broker_order  # noqa: E402


def _make_oscillating(close: np.ndarray, idx: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": np.full(len(close), 1_000_000.0),
        },
        index=idx,
    )


def _build_synthetic_universe() -> dict[str, pd.DataFrame]:
    n = 120
    idx = pd.bdate_range("2024-01-02", periods=n)
    history: dict[str, pd.DataFrame] = {}
    # Three sinusoidal price series with different phases — produces multiple
    # MA(3) vs MA(10) crossovers within the window.
    t = np.arange(n, dtype=float)
    for i, sym in enumerate(["600000", "000001", "300750"]):
        amp = 4.0 + i
        period = 25.0 + 5 * i
        base = 20.0 + 2 * i
        close = base + amp * np.sin(2 * np.pi * t / period + i * np.pi / 3)
        close = np.clip(close, 5.0, None)
        history[sym] = _make_oscillating(close, idx)
    return history


def test_runner_drives_strategy_and_broker():
    history = _build_synthetic_universe()
    universe = list(history.keys())
    broker = PaperBroker(initial_cash=100_000.0)
    broker.connect()
    strategy = DualMAStrategy(fast=3, slow=10, atr_window=5, max_positions=3, position_pct=0.20)

    runner = PaperRunner(
        strategy=strategy,
        broker=broker,
        universe=universe,
        history=history,
        lookback_bars=60,
    )
    start = list(history.values())[0].index[0]
    end = list(history.values())[0].index[-1]
    frame = runner.run(start, end)

    expected_cols = {"date", "equity", "cash", "positions_count", "orders_submitted", "orders_filled"}
    assert expected_cols.issubset(set(frame.columns))
    assert len(frame) > 0
    assert int(frame["orders_submitted"].sum()) >= 1, "expected at least one order submitted"

    initial_equity = 100_000.0
    final_equity = float(frame["equity"].iloc[-1])
    assert final_equity != initial_equity, "equity should have moved (something happened)"

    actual_positions = len(broker.query_positions())
    assert int(frame["positions_count"].iloc[-1]) == actual_positions


def test_order_to_broker_order_preserves_fields():
    od = Order(symbol="600000", side="buy", quantity=300, order_type="market")
    bo = order_to_broker_order(od)
    assert bo.symbol == "600000"
    assert bo.side == "buy"
    assert bo.quantity == 300
    assert bo.order_type == "market"

    od2 = Order(symbol="000001", side="sell", quantity=100, order_type="limit", limit_price=12.34)
    bo2 = order_to_broker_order(od2)
    assert bo2.symbol == "000001"
    assert bo2.side == "sell"
    assert bo2.quantity == 100
    assert bo2.order_type == "limit"
    assert bo2.limit_price == 12.34
