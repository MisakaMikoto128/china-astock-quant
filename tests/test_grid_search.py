from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.grid_search import (  # noqa: E402
    METRIC_COLUMNS,
    SearchSpec,
    run_search,
)
from backtest.walk_forward import walk_forward  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402


def _synthetic_panel(n_symbols: int, n_days: int, seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start="2021-01-04", periods=n_days)
    out: dict[str, pd.DataFrame] = {}
    # Mix of SH 6xxxxx and SZ 0xxxxx codes
    syms = [
        "000001",
        "000002",
        "600000",
        "600519",
        "000333",
    ][:n_symbols]
    for j, sym in enumerate(syms):
        rets = rng.normal(loc=0.0006 + 0.0002 * j, scale=0.015, size=n_days)
        close = 20.0 * np.cumprod(1.0 + rets)
        df = pd.DataFrame(
            {
                "open": close * 0.998,
                "high": close * 1.012,
                "low": close * 0.988,
                "close": close,
                "volume": np.full(n_days, 1_000_000.0),
            },
            index=idx,
        )
        out[sym] = df
    return out


def test_run_search_basic_grid():
    data = _synthetic_panel(n_symbols=5, n_days=250)
    spec = SearchSpec(
        strategy_cls=DualMAStrategy,
        param_grid={"fast": [5, 10], "slow": [30, 60]},
        capitals=[100_000.0],
        universe=list(data.keys()),
        start="2021-01-04",
        end="2022-12-31",
        fixed_params={
            "atr_window": 14,
            "atr_stop_mult": 2.0,
            "max_positions": 5,
            "position_pct": 0.10,
        },
    )

    res = run_search(spec, data=data, n_jobs=1)

    # 2x2 grid x 1 capital = 4 rows
    assert not res.rows.empty
    assert len(res.rows) == 4

    # Required columns present
    for col in METRIC_COLUMNS:
        assert col in res.rows.columns, f"missing column {col}"
    assert "params" in res.rows.columns
    assert "capital" in res.rows.columns

    # best_per_capital populated
    assert 100_000.0 in res.best_per_capital
    bpc = res.best_per_capital[100_000.0]
    assert "params" in bpc
    assert "metrics" in bpc
    assert "stability_score" in bpc["metrics"]

    # best_overall populated with mean_stability_score
    assert res.best_overall
    assert "mean_stability_score" in res.best_overall
    assert isinstance(res.best_overall["mean_stability_score"], float)


def test_walk_forward_produces_periods():
    # 5 years synthetic -> with train=2, test=1, step=1, expect at least 2 windows.
    # We need data spanning >= start + 4y for two complete (train, test) pairs.
    n_days = 252 * 5 + 30
    data = _synthetic_panel(n_symbols=5, n_days=n_days)
    # Span the data over 4 years
    start = list(data.values())[0].index.min().strftime("%Y-%m-%d")
    end = list(data.values())[0].index.max().strftime("%Y-%m-%d")

    spec = SearchSpec(
        strategy_cls=DualMAStrategy,
        param_grid={"fast": [5], "slow": [30]},
        capitals=[100_000.0],
        universe=list(data.keys()),
        start=start,
        end=end,
        fixed_params={
            "atr_window": 14,
            "atr_stop_mult": 2.0,
            "max_positions": 5,
            "position_pct": 0.10,
        },
    )

    df = walk_forward(spec, data=data, train_years=2, test_years=1, step_years=1)
    assert isinstance(df, pd.DataFrame)
    n_periods = df["period"].nunique() if not df.empty else 0
    assert n_periods >= 2, f"expected >= 2 periods, got {n_periods}"
    assert "train_score" in df.columns
    assert "oos_sharpe" in df.columns
    assert "oos_stability_score" in df.columns
