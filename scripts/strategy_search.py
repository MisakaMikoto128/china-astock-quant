from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.grid_search import (  # noqa: E402
    SearchResult,
    SearchSpec,
    load_universe_data,
    run_search,
)
from data_fetcher.universe import get_universe  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from strategies.mean_reversion import MeanReversionStrategy  # noqa: E402
from strategies.momentum_rotation import MomentumRotationStrategy  # noqa: E402

logger = logging.getLogger("strategy_search")


STRATEGY_REGISTRY: dict[str, dict[str, Any]] = {
    "dual_ma": {
        "cls": DualMAStrategy,
        "grid": {
            "fast": [5, 10, 20],
            "slow": [30, 60, 120],
            "atr_stop_mult": [2.0, 3.0],
        },
        "fixed": {
            "atr_window": 14,
            "max_positions": 10,
            "position_pct": 0.10,
        },
        "filter": lambda p: p["fast"] < p["slow"],
    },
    "mean_reversion": {
        "cls": MeanReversionStrategy,
        "grid": {
            "rsi_oversold": [25, 30],
            "bb_mult": [1.5, 2.0, 2.5],
            "time_stop_days": [5, 10, 15],
        },
        "fixed": {
            "rsi_window": 14,
            "rsi_overbought": 70.0,
            "bb_window": 20,
            "exit_at_midline": True,
            "max_positions": 8,
            "position_pct": 0.10,
        },
        "filter": None,
    },
    "momentum_rotation": {
        "cls": MomentumRotationStrategy,
        "grid": {
            "lookback": [30, 60, 120],
            "top_k": [3, 5, 10],
            "rebalance_days": [10, 20, 40],
        },
        "fixed": {
            "position_pct": 0.18,
        },
        "filter": None,
    },
}


def _filter_grid(grid: dict[str, list], pred) -> dict[str, list]:
    if pred is None:
        return grid
    # For grids where we need to filter combinations (e.g., fast < slow)
    # we cannot pre-filter the per-axis lists, so we let the grid_search expand
    # everything and skip invalid combos by returning a "valid_combo" filter.
    return grid


def _expand_filtered_combos(
    grid: dict[str, list], pred
) -> list[dict[str, Any]]:
    import itertools

    keys = list(grid.keys())
    values = [list(grid[k]) for k in keys]
    out: list[dict[str, Any]] = []
    for tup in itertools.product(*values):
        params = {k: v for k, v in zip(keys, tup)}
        if pred is None or pred(params):
            out.append(params)
    return out


def _resolve_universe(name: str, max_symbols: int) -> list[str]:
    name_l = name.strip().lower()
    try:
        symbols = get_universe(name_l)
    except Exception as exc:
        logger.warning(
            "could not fetch live universe %s (%s); falling back to cache directory",
            name_l,
            exc,
        )
        symbols = []

    if not symbols:
        # Fallback: enumerate cached parquets
        from data_fetcher.akshare_fetcher import RAW_DIR

        cache_dir = RAW_DIR / "qfq"
        if cache_dir.exists():
            symbols = sorted(p.stem for p in cache_dir.glob("*.parquet"))
        logger.info("using %d cached symbols as universe fallback", len(symbols))

    if max_symbols and max_symbols > 0:
        symbols = symbols[:max_symbols]
    return symbols


def _to_jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, (pd.Timestamp,)):
        return obj.isoformat()
    if isinstance(obj, float):
        if pd.isna(obj):
            return None
        return float(obj)
    if isinstance(obj, (int, str, bool)) or obj is None:
        return obj
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            return str(obj)
    return str(obj)


def _df_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    out: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        out.append({str(k): _to_jsonable(v) for k, v in row.items()})
    return out


def _run_single_strategy(
    strategy_key: str,
    universe: list[str],
    start: str,
    end: str,
    capitals: list[float],
    data: dict[str, pd.DataFrame],
) -> tuple[SearchResult, dict[str, Any]]:
    spec_cfg = STRATEGY_REGISTRY[strategy_key]
    cls = spec_cfg["cls"]
    grid = spec_cfg["grid"]
    fixed = spec_cfg["fixed"]
    pred = spec_cfg["filter"]

    # Pre-filter combos and feed via fixed_params one-at-a-time? No — instead
    # we just hand the grid in and rely on the strategy class to raise on invalid
    # combos (it does so for fast >= slow). The runner records errors but moves on.
    valid_combos = _expand_filtered_combos(grid, pred)
    logger.info(
        "strategy=%s combos=%d (after filter)", strategy_key, len(valid_combos)
    )

    # Convert valid combos into a "synthetic grid" by running them as a flat list.
    # Easiest: run_search with a per-axis grid + accept some failures. But to keep
    # things clean, we feed each combo individually via fixed_params and an empty
    # grid — concatenate rows.
    all_rows: list[pd.DataFrame] = []
    for combo in valid_combos:
        sub_fixed = dict(fixed)
        sub_fixed.update(combo)
        sub_spec = SearchSpec(
            strategy_cls=cls,
            param_grid={},
            capitals=capitals,
            universe=universe,
            start=start,
            end=end,
            fixed_params=sub_fixed,
        )
        sub_res = run_search(sub_spec, data=data, n_jobs=1)
        if not sub_res.rows.empty:
            # Override the params column to reflect just the grid keys
            sub_res.rows = sub_res.rows.copy()
            sub_res.rows["params"] = ",".join(
                f"{k}={combo[k]}" for k in sorted(combo.keys())
            )
            sub_res.rows["params_dict"] = [dict(combo)] * len(sub_res.rows)
            all_rows.append(sub_res.rows)

    if not all_rows:
        empty = SearchResult(rows=pd.DataFrame(), best_per_capital={}, best_overall={})
        return empty, {"top5_per_capital": {}}

    combined = pd.concat(all_rows, ignore_index=True)
    from backtest.grid_search import _select_best_per_capital, _select_best_overall

    best_per_cap = _select_best_per_capital(combined)
    best_overall = _select_best_overall(combined)
    res = SearchResult(
        rows=combined, best_per_capital=best_per_cap, best_overall=best_overall
    )

    # Build top-5 per capital
    top5: dict[str, list[dict[str, Any]]] = {}
    for cap, grp in combined.groupby("capital"):
        grp_sorted = grp.sort_values("stability_score", ascending=False).head(5)
        top5[str(float(cap))] = _df_to_records(
            grp_sorted[
                [
                    "params",
                    "capital",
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
            ]
        )
    return res, {"top5_per_capital": top5}


def _format_pct(x: float) -> str:
    try:
        return f"{x * 100:.2f}%"
    except Exception:
        return str(x)


def _format_num(x: float) -> str:
    try:
        return f"{x:.3f}"
    except Exception:
        return str(x)


def _md_top5_table(top5_rows: list[dict[str, Any]]) -> str:
    if not top5_rows:
        return "_no rows_\n"
    headers = [
        "params",
        "stability",
        "sharpe",
        "cagr",
        "max_dd",
        "calmar",
        "mwr",
        "trades",
        "final_eq",
    ]
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in top5_rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(r.get("params", "")),
                    _format_num(r.get("stability_score", 0.0)),
                    _format_num(r.get("sharpe", 0.0)),
                    _format_pct(r.get("cagr", 0.0)),
                    _format_pct(r.get("max_dd", 0.0)),
                    _format_num(r.get("calmar", 0.0)),
                    _format_pct(r.get("monthly_win_rate", 0.0)),
                    str(r.get("n_trades", 0)),
                    f"{r.get('final_equity', 0.0):.0f}",
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def _build_markdown(
    args_ns: argparse.Namespace,
    per_strategy: dict[str, dict[str, Any]],
    timestamp: str,
) -> str:
    lines: list[str] = []
    lines.append(f"# Strategy Search Report — {timestamp}")
    lines.append("")
    lines.append("## Configuration")
    lines.append("")
    lines.append(f"- universe: `{args_ns.universe}`")
    lines.append(f"- range: `{args_ns.start}` to `{args_ns.end}`")
    lines.append(f"- max_symbols: {args_ns.max_symbols}")
    lines.append(f"- capitals: {args_ns.capitals}")
    lines.append(f"- strategies: {args_ns.strategies}")
    lines.append("")

    overall_candidates: list[tuple[str, dict[str, Any]]] = []

    for strat_key, payload in per_strategy.items():
        lines.append(f"## Strategy: `{strat_key}`")
        lines.append("")
        best_overall = payload.get("best_overall") or {}
        if best_overall:
            lines.append(
                f"- best params (mean stability across capitals): `{best_overall.get('params_str', '')}`"
            )
            lines.append(
                f"- mean stability score: {best_overall.get('mean_stability_score', 0.0):.3f}"
                f", mean sharpe: {best_overall.get('mean_sharpe', 0.0):.3f}"
                f", mean cagr: {_format_pct(best_overall.get('mean_cagr', 0.0))}"
                f", mean max_dd: {_format_pct(best_overall.get('mean_max_dd', 0.0))}"
            )
            overall_candidates.append((strat_key, best_overall))
        else:
            lines.append("- _no results_")
        lines.append("")

        top5 = payload.get("top5_per_capital", {})
        if top5:
            for cap, rows in sorted(top5.items(), key=lambda kv: float(kv[0])):
                lines.append(f"### Top 5 @ capital {float(cap):.0f}")
                lines.append("")
                lines.append(_md_top5_table(rows))
        lines.append("")

    # Overall best across strategies
    lines.append("## Overall Best Configuration")
    lines.append("")
    if overall_candidates:
        overall_candidates.sort(
            key=lambda kv: kv[1].get("mean_stability_score", 0.0), reverse=True
        )
        best_strat, best_cfg = overall_candidates[0]
        lines.append(f"- strategy: **{best_strat}**")
        lines.append(f"- params: `{best_cfg.get('params_str', '')}`")
        lines.append(
            f"- mean stability score: {best_cfg.get('mean_stability_score', 0.0):.3f}"
        )
        lines.append(f"- mean sharpe: {best_cfg.get('mean_sharpe', 0.0):.3f}")
        lines.append(f"- mean cagr: {_format_pct(best_cfg.get('mean_cagr', 0.0))}")
        lines.append(f"- mean max_dd: {_format_pct(best_cfg.get('mean_max_dd', 0.0))}")
        lines.append(f"- mean calmar: {best_cfg.get('mean_calmar', 0.0):.3f}")
        lines.append(
            f"- mean monthly win rate: {_format_pct(best_cfg.get('mean_monthly_win_rate', 0.0))}"
        )
        lines.append("")
        lines.append("### Recommendation")
        lines.append("")
        lines.append(
            f"Based on the search, the **{best_strat}** strategy with parameters "
            f"`{best_cfg.get('params_str', '')}` produced the highest mean stability "
            f"score ({best_cfg.get('mean_stability_score', 0.0):.3f}) across the "
            f"tested capital tiers. Before live deployment, run a walk-forward "
            f"validation on this configuration to confirm out-of-sample robustness; "
            f"the in-sample stability score combines normalized Sharpe, Calmar, "
            f"monthly win rate, and CAGR, so a strong score suggests broad-spectrum "
            f"performance rather than reliance on a single dimension."
        )
    else:
        lines.append("_no overall winner — all strategies returned empty results._")
    lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Strategy grid-search runner")
    parser.add_argument("--universe", default="csi300")
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default="2025-04-30")
    parser.add_argument("--max-symbols", type=int, default=100)
    parser.add_argument(
        "--strategies",
        default="dual_ma,mean_reversion,momentum_rotation",
    )
    parser.add_argument("--capitals", default="20000,50000,100000")
    parser.add_argument(
        "--out",
        default="reports/strategy_search_{ts}.json",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out.format(ts=ts))
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    md_path = out_path.with_suffix(".md")

    capitals = [float(x.strip()) for x in args.capitals.split(",") if x.strip()]
    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    for s in strategies:
        if s not in STRATEGY_REGISTRY:
            logger.error("unknown strategy: %s", s)
            return 2

    universe = _resolve_universe(args.universe, args.max_symbols)
    logger.info("resolved universe of %d symbols", len(universe))

    data = load_universe_data(universe, args.start, args.end)
    if not data:
        logger.error("no usable data after filtering; aborting")
        return 3
    logger.info("loaded %d symbols with sufficient history", len(data))

    per_strategy: dict[str, dict[str, Any]] = {}
    for strat_key in strategies:
        logger.info("=== running strategy: %s ===", strat_key)
        res, extras = _run_single_strategy(
            strategy_key=strat_key,
            universe=list(data.keys()),
            start=args.start,
            end=args.end,
            capitals=capitals,
            data=data,
        )
        per_strategy[strat_key] = {
            "rows": _df_to_records(res.rows.drop(columns=["params_dict"], errors="ignore"))
            if not res.rows.empty
            else [],
            "best_per_capital": _to_jsonable(res.best_per_capital),
            "best_overall": _to_jsonable(res.best_overall),
            "top5_per_capital": extras.get("top5_per_capital", {}),
        }

    payload: dict[str, Any] = {
        "timestamp": ts,
        "args": {
            "universe": args.universe,
            "start": args.start,
            "end": args.end,
            "max_symbols": args.max_symbols,
            "strategies": strategies,
            "capitals": capitals,
            "n_symbols_loaded": len(data),
        },
        "per_strategy": per_strategy,
    }

    out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    logger.info("wrote JSON report -> %s", out_path)

    md_text = _build_markdown(args, per_strategy, ts)
    md_path.write_text(md_text, encoding="utf-8")
    logger.info("wrote markdown report -> %s", md_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
