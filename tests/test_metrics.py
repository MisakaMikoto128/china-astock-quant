from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest import metrics  # noqa: E402


def _daily_index(n: int, start: str = "2024-01-01") -> pd.DatetimeIndex:
    return pd.date_range(start=start, periods=n, freq="B")


def test_max_drawdown_simple():
    idx = _daily_index(5)
    eq = pd.Series([100, 120, 60, 90, 100], index=idx, dtype=float)
    # peak 120 -> trough 60 -> dd = 0.5
    assert metrics.max_drawdown(eq) == pytest.approx(0.5)


def test_max_drawdown_no_drawdown():
    idx = _daily_index(5)
    eq = pd.Series([100, 101, 102, 103, 104], index=idx, dtype=float)
    assert metrics.max_drawdown(eq) == pytest.approx(0.0)


def test_sharpe_constant_daily_return():
    # constant daily return -> std==0 -> sharpe=0
    idx = _daily_index(252)
    eq = pd.Series([100 * (1.01 ** i) for i in range(252)], index=idx, dtype=float)
    s = metrics.sharpe(eq)
    assert s == 0.0


def test_sharpe_positive_when_returns_positive_with_variance():
    # alternate +2% / +0.5% so std is nonzero, mean positive
    rng = np.random.default_rng(seed=42)
    rets = rng.normal(loc=0.001, scale=0.01, size=252)
    eq_vals = 100.0 * np.cumprod(1.0 + rets)
    idx = _daily_index(252)
    eq = pd.Series(eq_vals, index=idx)
    s = metrics.sharpe(eq)
    assert s > 0


def test_sharpe_known_formula():
    # construct returns with known mean / std
    idx = _daily_index(252)
    rets = np.array([0.01 if i % 2 == 0 else -0.005 for i in range(251)])
    eq_vals = np.empty(252)
    eq_vals[0] = 100.0
    for i, r in enumerate(rets):
        eq_vals[i + 1] = eq_vals[i] * (1.0 + r)
    eq = pd.Series(eq_vals, index=idx)
    rets_series = eq.pct_change().dropna()
    expected = (
        rets_series.mean() / rets_series.std(ddof=1) * math.sqrt(252)
    )
    s = metrics.sharpe(eq)
    assert s == pytest.approx(expected, rel=1e-6)


def test_sortino_only_downside():
    idx = _daily_index(10)
    # mostly small losses, one big gain -> sortino should be defined
    rets = [0.01, -0.01, 0.005, -0.005, 0.02, -0.005, 0.01, -0.01, 0.015, -0.005]
    eq_vals = [100.0]
    for r in rets:
        eq_vals.append(eq_vals[-1] * (1.0 + r))
    eq = pd.Series(eq_vals, index=_daily_index(len(eq_vals)))
    so = metrics.sortino(eq)
    assert math.isfinite(so)


def test_cagr_basic():
    # 1 year, double the equity -> CAGR ~ 100%
    idx = pd.date_range(start="2024-01-01", end="2024-12-31", freq="D")
    eq = pd.Series(np.linspace(100, 200, len(idx)), index=idx)
    cg = metrics.cagr(eq)
    # roughly: years = 365/365.25, factor 2 -> ~ 0.997 in years -> approx 100.3%
    assert cg == pytest.approx(2.0 ** (365.25 / 365) - 1.0, rel=1e-3)


def test_calmar_uses_cagr_and_mdd():
    idx = _daily_index(252)
    vals = [100.0]
    for i in range(1, 252):
        vals.append(vals[-1] * 1.001)
    eq = pd.Series(vals, index=idx)
    # no drawdown -> calmar should return 0 (mdd is 0)
    assert metrics.calmar(eq) == 0.0


def test_monthly_returns_and_win_rate():
    idx = pd.date_range(start="2024-01-01", periods=120, freq="D")
    # equity that doubles every 30 days approximately
    eq = pd.Series(np.linspace(100, 200, 120), index=idx)
    mr = metrics.monthly_returns(eq)
    assert len(mr) >= 2
    win = metrics.monthly_win_rate(eq)
    assert win == 1.0


def test_monthly_win_rate_handles_short_series():
    idx = _daily_index(2)
    eq = pd.Series([100.0, 101.0], index=idx)
    assert metrics.monthly_win_rate(eq) == 0.0


def test_stability_score_keys_and_range():
    idx = _daily_index(252)
    rng = np.random.default_rng(seed=1)
    rets = rng.normal(loc=0.0008, scale=0.012, size=252)
    eq_vals = 100.0 * np.cumprod(1.0 + rets)
    eq = pd.Series(eq_vals, index=idx)
    s = metrics.stability_score(eq)
    assert set(s.keys()) == {
        "sharpe",
        "calmar",
        "monthly_win_rate",
        "cagr",
        "max_dd",
        "score",
    }
    assert 0.0 <= s["score"] <= 1.0


def test_max_drawdown_50pct_then_recovery():
    idx = _daily_index(5)
    eq = pd.Series([100.0, 200.0, 100.0, 150.0, 200.0], index=idx)
    # peak 200 -> 100 = 50% dd
    assert metrics.max_drawdown(eq) == pytest.approx(0.5)
