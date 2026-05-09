from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import BacktestConfig, BacktestEngine  # noqa: E402
from strategies._indicators import atr, bollinger, rsi, sma  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from strategies.mean_reversion import MeanReversionStrategy  # noqa: E402
from strategies.momentum_rotation import MomentumRotationStrategy  # noqa: E402


def _ohlcv(close: np.ndarray, idx: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.005,
            "low": close * 0.995,
            "close": close,
            "volume": np.full(len(close), 1_000_000.0),
        },
        index=idx,
    )


# ---------------------------------------------------------------------------
# Indicator unit tests
# ---------------------------------------------------------------------------


def test_sma_basic():
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    out = sma(s, 3)
    # Window respected: first two values are NaN
    assert pd.isna(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)
    assert out.iloc[4] == pytest.approx(4.0)


def test_rsi_saturates_on_uptrend():
    close = pd.Series(np.linspace(10, 30, 60))
    out = rsi(close, 14)
    # All-positive deltas -> avg_loss is zero -> RSI saturates to 100
    assert out.iloc[-1] == pytest.approx(100.0)


def test_rsi_low_on_downtrend():
    close = pd.Series(np.linspace(30, 10, 60))
    out = rsi(close, 14)
    assert out.iloc[-1] < 10.0


def test_atr_positive():
    n = 50
    close = pd.Series(np.linspace(10, 12, n))
    high = close * 1.02
    low = close * 0.98
    out = atr(high, low, close, 14)
    assert out.iloc[-1] > 0.0


def test_bollinger_orders():
    close = pd.Series(np.random.default_rng(0).normal(0, 1, 100).cumsum() + 50)
    lower, mid, upper = bollinger(close, 20, 2.0)
    assert (lower.dropna() < mid.dropna()).all()
    assert (mid.dropna() < upper.dropna()).all()


# ---------------------------------------------------------------------------
# DualMAStrategy
# ---------------------------------------------------------------------------


def test_dual_ma_buys_after_golden_cross():
    n = 120
    idx = pd.bdate_range("2022-01-03", periods=n)
    # Down then up to engineer a golden cross late in the series
    half = n // 2
    down = np.linspace(20.0, 10.0, half)
    up = np.linspace(10.0, 30.0, n - half)
    close = np.concatenate([down, up])
    data = {"600001": _ohlcv(close, idx)}

    strat = DualMAStrategy(fast=5, slow=20, position_pct=0.10, max_positions=5)
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()

    assert not res.trades.empty
    first = res.trades.iloc[0]
    assert first["side"] == "buy"
    assert first["symbol"] == "600001"
    # Long-only entry sized roughly to position_pct of equity
    assert first["quantity"] >= 100


def test_dual_ma_no_trades_when_no_cross():
    n = 80
    idx = pd.bdate_range("2022-01-03", periods=n)
    # Pure flat -> fast and slow never separate meaningfully -> no signals
    close = np.full(n, 15.0)
    data = {"600001": _ohlcv(close, idx)}

    strat = DualMAStrategy(fast=5, slow=20)
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()
    assert res.trades.empty


def test_dual_ma_position_size_capped_by_position_pct():
    n = 120
    idx = pd.bdate_range("2022-01-03", periods=n)
    half = n // 2
    close = np.concatenate([np.linspace(20.0, 10.0, half), np.linspace(10.0, 30.0, n - half)])
    data = {"600001": _ohlcv(close, idx)}

    strat = DualMAStrategy(fast=5, slow=20, position_pct=0.10)
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()
    buys = res.trades[res.trades["side"] == "buy"]
    assert len(buys) >= 1
    # First buy notional must be <= ~30% of starting equity
    notional = float(buys.iloc[0]["quantity"]) * float(buys.iloc[0]["price"])
    assert notional <= 0.30 * 100_000.0


# ---------------------------------------------------------------------------
# MeanReversionStrategy
# ---------------------------------------------------------------------------


def test_mean_reversion_buys_oversold_then_exits_at_midline():
    n = 80
    idx = pd.bdate_range("2022-01-03", periods=n)
    # Build: flat baseline (let bands form), sharp drop (oversold + below lower band),
    # then recovery back through the midline (triggers exit)
    base = np.full(40, 20.0)
    drop = np.linspace(20.0, 12.0, 15)
    recover = np.linspace(12.0, 22.0, 25)
    close = np.concatenate([base, drop, recover])
    data = {"600002": _ohlcv(close, idx)}

    strat = MeanReversionStrategy(
        rsi_window=14,
        rsi_oversold=35.0,
        bb_window=20,
        bb_mult=1.5,
        time_stop_days=20,
        position_pct=0.15,
    )
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()

    assert not res.trades.empty
    sides = list(res.trades["side"])
    assert "buy" in sides
    assert "sell" in sides
    # Buy must come before sell in chronological order
    buy_idx = res.trades.index[res.trades["side"] == "buy"][0]
    sell_idx = res.trades.index[res.trades["side"] == "sell"][0]
    assert buy_idx < sell_idx


def test_mean_reversion_time_stop_forces_exit():
    n = 80
    idx = pd.bdate_range("2022-01-03", periods=n)
    base = np.full(40, 20.0)
    drop = np.linspace(20.0, 12.0, 15)
    # Stay depressed -- midline never reclaimed and RSI stays low, only time-stop can exit
    flat_low = np.full(25, 12.0)
    close = np.concatenate([base, drop, flat_low])
    data = {"600002": _ohlcv(close, idx)}

    strat = MeanReversionStrategy(
        rsi_window=14,
        rsi_oversold=35.0,
        bb_window=20,
        bb_mult=1.5,
        exit_at_midline=False,
        time_stop_days=5,
        position_pct=0.15,
    )
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()

    sides = list(res.trades["side"])
    assert "buy" in sides
    assert "sell" in sides


# ---------------------------------------------------------------------------
# MomentumRotationStrategy
# ---------------------------------------------------------------------------


def test_momentum_rotation_picks_top_k():
    n = 200
    idx = pd.bdate_range("2022-01-03", periods=n)
    # Six symbols with deterministic, ordered drifts (no noise), so rolling
    # 60-day return ordering is invariant across all rebalance bars.
    data: dict[str, pd.DataFrame] = {}
    for i in range(6):
        drift = 0.0005 * (i + 1)
        # Pure exponential growth differs strictly by drift -> clean ranking
        px = 10.0 * np.exp(drift * np.arange(n))
        sym = f"60000{i}"
        data[sym] = _ohlcv(px, idx)

    strat = MomentumRotationStrategy(
        lookback=60, top_k=2, rebalance_days=20, position_pct=0.20
    )
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()

    assert not res.trades.empty
    # Only the two highest-drift symbols should ever be bought
    bought = set(res.trades[res.trades["side"] == "buy"]["symbol"].tolist())
    assert bought == {"600005", "600004"}


def test_momentum_rotation_rebalances_periodically():
    n = 200
    idx = pd.bdate_range("2022-01-03", periods=n)
    rng = np.random.default_rng(7)
    data: dict[str, pd.DataFrame] = {}
    # Symbols where ranking flips midway through
    for i in range(4):
        drift = 0.0005 if i < 2 else -0.0002
        # Flip sign at the midpoint to force the leaders to change
        rets1 = rng.normal(drift, 0.01, n // 2)
        rets2 = rng.normal(-drift, 0.01, n - n // 2)
        rets = np.concatenate([rets1, rets2])
        px = 10.0 * np.exp(np.cumsum(rets))
        data[f"60001{i}"] = _ohlcv(px, idx)

    strat = MomentumRotationStrategy(
        lookback=40, top_k=2, rebalance_days=15, position_pct=0.20
    )
    eng = BacktestEngine(BacktestConfig(initial_cash=100_000.0), strat, data)
    res = eng.run()
    # Multiple rebalances -> we expect both buys and sells over the run
    assert (res.trades["side"] == "buy").sum() >= 2
    assert (res.trades["side"] == "sell").sum() >= 1


def test_momentum_rotation_holds_at_most_top_k():
    n = 200
    idx = pd.bdate_range("2022-01-03", periods=n)
    rng = np.random.default_rng(11)
    data: dict[str, pd.DataFrame] = {}
    for i in range(8):
        rets = rng.normal(0.0003 * (i + 1), 0.01, n)
        px = 10.0 * np.exp(np.cumsum(rets))
        data[f"60002{i}"] = _ohlcv(px, idx)

    top_k = 3
    strat = MomentumRotationStrategy(
        lookback=40, top_k=top_k, rebalance_days=15, position_pct=0.20
    )
    eng = BacktestEngine(BacktestConfig(initial_cash=200_000.0), strat, data)
    res = eng.run()

    # At any point in the positions history, the number of nonzero qty columns
    # should not exceed top_k (modulo T+1 transitions where one extra may show
    # transiently between sell-queued and sell-executed).
    pos = res.positions_history
    qty_cols = [c for c in pos.columns if c.startswith("qty_")]
    if qty_cols:
        max_open = (pos[qty_cols] > 0).sum(axis=1).max()
        # Allow +1 for T+1 transition window where a sell hasn't yet settled
        assert max_open <= top_k + 1
