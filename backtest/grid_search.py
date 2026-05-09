from __future__ import annotations

import itertools
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import BacktestConfig, BacktestEngine, BacktestResult  # noqa: E402
from backtest import metrics as M  # noqa: E402

logger = logging.getLogger(__name__)


METRIC_COLUMNS: list[str] = [
    "cagr",
    "sharpe",
    "sortino",
    "max_dd",
    "calmar",
    "monthly_win_rate",
    "stability_score",
    "n_trades",
    "final_equity",
]


@dataclass
class SearchSpec:
    strategy_cls: type
    param_grid: dict[str, list]
    capitals: list[float]
    universe: list[str]
    start: str
    end: str
    fixed_params: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    rows: pd.DataFrame
    best_per_capital: dict[float, dict]
    best_overall: dict


def _bdate_range(start: str, end: str) -> pd.DatetimeIndex:
    return pd.bdate_range(start=start, end=end)


def load_universe_data(
    universe: list[str],
    start: str,
    end: str,
    min_bars: int = 200,
    adjust: str = "qfq",
) -> dict[str, pd.DataFrame]:
    from data_fetcher.akshare_fetcher import cache_path, load_cached

    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    bidx = _bdate_range(start, end)
    out: dict[str, pd.DataFrame] = {}
    skipped_missing = 0
    skipped_short = 0
    for sym in universe:
        try:
            p: Path = cache_path(sym, adjust)
        except Exception as exc:
            logger.debug("invalid symbol %s: %s", sym, exc)
            continue
        if not p.exists():
            skipped_missing += 1
            continue
        df = load_cached(sym, adjust)
        if df is None or df.empty:
            skipped_missing += 1
            continue
        df = df.sort_index()
        df = df.loc[(df.index >= start_ts) & (df.index <= end_ts)].copy()
        required = {"open", "high", "low", "close", "volume"}
        if not required.issubset(set(df.columns)):
            skipped_missing += 1
            continue
        # Reindex to business-day intersection to align symbols
        df = df.reindex(df.index.intersection(bidx))
        df = df.dropna(subset=["open", "high", "low", "close"])
        if len(df) < min_bars:
            skipped_short += 1
            continue
        out[sym] = df
    logger.info(
        "load_universe_data: kept=%d skipped_missing=%d skipped_short=%d",
        len(out),
        skipped_missing,
        skipped_short,
    )
    return out


def _expand_grid(grid: dict[str, list]) -> list[dict[str, Any]]:
    if not grid:
        return [{}]
    keys = list(grid.keys())
    values = [list(grid[k]) for k in keys]
    combos: list[dict[str, Any]] = []
    for tup in itertools.product(*values):
        combos.append({k: v for k, v in zip(keys, tup)})
    return combos


def _params_to_str(params: dict[str, Any]) -> str:
    items = sorted(params.items())
    return ",".join(f"{k}={v}" for k, v in items)


def _evaluate_one(
    strategy_cls: type,
    params: dict[str, Any],
    capital: float,
    data: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    cfg = BacktestConfig(initial_cash=float(capital))
    try:
        strat = strategy_cls(**params)
    except Exception as exc:
        logger.warning("strategy construction failed for %s: %s", params, exc)
        return _empty_metrics_row(params, capital, error=str(exc))

    if not data:
        return _empty_metrics_row(params, capital, error="empty_data")

    try:
        engine = BacktestEngine(cfg, strat, data)
        result: BacktestResult = engine.run()
    except Exception as exc:
        logger.warning("backtest failed for %s capital=%s: %s", params, capital, exc)
        return _empty_metrics_row(params, capital, error=str(exc))

    eq = result.equity_curve
    score_dict = M.stability_score(eq)
    row: dict[str, Any] = {
        "params": _params_to_str(params),
        "params_dict": dict(params),
        "capital": float(capital),
        "cagr": M.cagr(eq),
        "sharpe": M.sharpe(eq),
        "sortino": M.sortino(eq),
        "max_dd": M.max_drawdown(eq),
        "calmar": M.calmar(eq),
        "monthly_win_rate": M.monthly_win_rate(eq),
        "stability_score": float(score_dict.get("score", 0.0)),
        "n_trades": int(len(result.trades)) if result.trades is not None else 0,
        "final_equity": float(result.final_equity),
        "error": "",
    }
    return row


def _empty_metrics_row(
    params: dict[str, Any], capital: float, error: str = ""
) -> dict[str, Any]:
    return {
        "params": _params_to_str(params),
        "params_dict": dict(params),
        "capital": float(capital),
        "cagr": 0.0,
        "sharpe": 0.0,
        "sortino": 0.0,
        "max_dd": 0.0,
        "calmar": 0.0,
        "monthly_win_rate": 0.0,
        "stability_score": 0.0,
        "n_trades": 0,
        "final_equity": float(capital),
        "error": error,
    }


def _select_best_per_capital(rows: pd.DataFrame) -> dict[float, dict]:
    if rows.empty:
        return {}
    out: dict[float, dict] = {}
    for cap, grp in rows.groupby("capital"):
        grp = grp.sort_values("stability_score", ascending=False)
        top = grp.iloc[0]
        out[float(cap)] = {
            "params": top["params_dict"] if "params_dict" in top else {},
            "params_str": top.get("params", ""),
            "metrics": {c: _scalar(top[c]) for c in METRIC_COLUMNS if c in top},
        }
    return out


def _select_best_overall(rows: pd.DataFrame) -> dict:
    if rows.empty:
        return {}
    grp = rows.groupby("params").agg(
        mean_stability_score=("stability_score", "mean"),
        mean_sharpe=("sharpe", "mean"),
        mean_cagr=("cagr", "mean"),
        mean_max_dd=("max_dd", "mean"),
        mean_calmar=("calmar", "mean"),
        mean_monthly_win_rate=("monthly_win_rate", "mean"),
        mean_final_equity=("final_equity", "mean"),
        n_capitals=("capital", "count"),
    )
    grp = grp.sort_values("mean_stability_score", ascending=False)
    if grp.empty:
        return {}
    top_key = grp.index[0]
    top_row = grp.iloc[0]
    # Recover params dict from any matching row
    sample = rows[rows["params"] == top_key].iloc[0]
    return {
        "params": sample["params_dict"] if "params_dict" in sample else {},
        "params_str": top_key,
        "mean_stability_score": float(top_row["mean_stability_score"]),
        "mean_sharpe": float(top_row["mean_sharpe"]),
        "mean_cagr": float(top_row["mean_cagr"]),
        "mean_max_dd": float(top_row["mean_max_dd"]),
        "mean_calmar": float(top_row["mean_calmar"]),
        "mean_monthly_win_rate": float(top_row["mean_monthly_win_rate"]),
        "mean_final_equity": float(top_row["mean_final_equity"]),
        "n_capitals": int(top_row["n_capitals"]),
    }


def _scalar(v: Any) -> Any:
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:
            return v
    return v


def run_search(
    spec: SearchSpec,
    data: Optional[dict[str, pd.DataFrame]] = None,
    n_jobs: int = 1,
) -> SearchResult:
    if n_jobs and n_jobs > 1:
        logger.warning(
            "n_jobs=%d requested but parallel execution is disabled; running serially",
            n_jobs,
        )

    if data is None:
        data = load_universe_data(spec.universe, spec.start, spec.end)

    combos = _expand_grid(spec.param_grid)
    rows: list[dict[str, Any]] = []
    total = len(combos) * len(spec.capitals)
    logger.info(
        "run_search: strategy=%s combos=%d capitals=%d total=%d universe=%d",
        spec.strategy_cls.__name__,
        len(combos),
        len(spec.capitals),
        total,
        len(data),
    )
    for combo in combos:
        params = dict(spec.fixed_params)
        params.update(combo)
        for capital in spec.capitals:
            row = _evaluate_one(spec.strategy_cls, params, float(capital), data)
            rows.append(row)
            logger.info(
                "  eval %s @ %s -> sharpe=%.3f cagr=%.3f stab=%.3f trades=%d",
                row["params"],
                capital,
                row.get("sharpe", 0.0),
                row.get("cagr", 0.0),
                row.get("stability_score", 0.0),
                row.get("n_trades", 0),
            )

    rows_df = pd.DataFrame(rows)
    if rows_df.empty:
        return SearchResult(rows=rows_df, best_per_capital={}, best_overall={})

    best_per_capital = _select_best_per_capital(rows_df)
    best_overall = _select_best_overall(rows_df)
    return SearchResult(
        rows=rows_df,
        best_per_capital=best_per_capital,
        best_overall=best_overall,
    )
