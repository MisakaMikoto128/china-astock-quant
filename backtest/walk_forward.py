from __future__ import annotations

import logging
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest import metrics as M  # noqa: E402
from backtest.engine import BacktestConfig, BacktestEngine  # noqa: E402
from backtest.grid_search import (  # noqa: E402
    SearchSpec,
    SearchResult,
    run_search,
)

logger = logging.getLogger(__name__)


def _slice_data(
    data: dict[str, pd.DataFrame],
    start: pd.Timestamp,
    end: pd.Timestamp,
    min_bars: int = 30,
) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        sub = df.loc[(df.index >= start) & (df.index <= end)]
        if len(sub) >= min_bars:
            out[sym] = sub.copy()
    return out


def _evaluate_oos(
    strategy_cls: type,
    params: dict[str, Any],
    capital: float,
    data: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    if not data:
        return {
            "oos_cagr": 0.0,
            "oos_sharpe": 0.0,
            "oos_sortino": 0.0,
            "oos_max_dd": 0.0,
            "oos_calmar": 0.0,
            "oos_monthly_win_rate": 0.0,
            "oos_stability_score": 0.0,
            "oos_n_trades": 0,
            "oos_final_equity": float(capital),
            "oos_error": "empty_data",
        }
    cfg = BacktestConfig(initial_cash=float(capital))
    try:
        strat = strategy_cls(**params)
        engine = BacktestEngine(cfg, strat, data)
        result = engine.run()
    except Exception as exc:
        logger.warning("OOS eval failed for %s: %s", params, exc)
        return {
            "oos_cagr": 0.0,
            "oos_sharpe": 0.0,
            "oos_sortino": 0.0,
            "oos_max_dd": 0.0,
            "oos_calmar": 0.0,
            "oos_monthly_win_rate": 0.0,
            "oos_stability_score": 0.0,
            "oos_n_trades": 0,
            "oos_final_equity": float(capital),
            "oos_error": str(exc),
        }
    eq = result.equity_curve
    score = M.stability_score(eq)
    return {
        "oos_cagr": M.cagr(eq),
        "oos_sharpe": M.sharpe(eq),
        "oos_sortino": M.sortino(eq),
        "oos_max_dd": M.max_drawdown(eq),
        "oos_calmar": M.calmar(eq),
        "oos_monthly_win_rate": M.monthly_win_rate(eq),
        "oos_stability_score": float(score.get("score", 0.0)),
        "oos_n_trades": int(len(result.trades)) if result.trades is not None else 0,
        "oos_final_equity": float(result.final_equity),
        "oos_error": "",
    }


def _build_windows(
    start: pd.Timestamp,
    end: pd.Timestamp,
    train_years: int,
    test_years: int,
    step_years: int,
) -> list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]]:
    windows: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]] = []
    cur = start
    while True:
        train_start = cur
        train_end = train_start + pd.DateOffset(years=train_years) - pd.Timedelta(days=1)
        test_start = train_end + pd.Timedelta(days=1)
        test_end = test_start + pd.DateOffset(years=test_years) - pd.Timedelta(days=1)
        if test_end > end:
            break
        windows.append((train_start, train_end, test_start, test_end))
        cur = cur + pd.DateOffset(years=step_years)
    return windows


def walk_forward(
    spec: SearchSpec,
    data: dict[str, pd.DataFrame],
    train_years: int = 2,
    test_years: int = 1,
    step_years: int = 1,
) -> pd.DataFrame:
    overall_start = pd.Timestamp(spec.start)
    overall_end = pd.Timestamp(spec.end)
    windows = _build_windows(
        overall_start, overall_end, train_years, test_years, step_years
    )
    logger.info("walk_forward: %d windows generated", len(windows))

    rows: list[dict[str, Any]] = []
    for i, (tr_s, tr_e, te_s, te_e) in enumerate(windows):
        period_label = f"{tr_s.date()}_{tr_e.date()}__{te_s.date()}_{te_e.date()}"
        train_data = _slice_data(data, tr_s, tr_e)
        test_data = _slice_data(data, te_s, te_e)
        if not train_data:
            logger.warning("period %s skipped: empty train data", period_label)
            continue

        train_spec = SearchSpec(
            strategy_cls=spec.strategy_cls,
            param_grid=spec.param_grid,
            capitals=spec.capitals,
            universe=list(train_data.keys()),
            start=str(tr_s.date()),
            end=str(tr_e.date()),
            fixed_params=dict(spec.fixed_params),
        )
        train_result: SearchResult = run_search(train_spec, data=train_data, n_jobs=1)

        for capital in spec.capitals:
            best = train_result.best_per_capital.get(float(capital))
            if best is None:
                logger.warning(
                    "period %s capital=%s: no best params found", period_label, capital
                )
                continue
            best_params = best["params"]
            train_score = best["metrics"].get("stability_score", 0.0)

            oos_metrics = _evaluate_oos(
                spec.strategy_cls, best_params, float(capital), test_data
            )
            row: dict[str, Any] = {
                "period": period_label,
                "period_idx": i,
                "train_start": str(tr_s.date()),
                "train_end": str(tr_e.date()),
                "test_start": str(te_s.date()),
                "test_end": str(te_e.date()),
                "capital": float(capital),
                "params": best.get("params_str", ""),
                "params_dict": best_params,
                "train_score": float(train_score),
            }
            row.update(oos_metrics)
            rows.append(row)

    return pd.DataFrame(rows)
