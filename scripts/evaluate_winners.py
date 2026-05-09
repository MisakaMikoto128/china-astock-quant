"""Evaluate the in-sample winning configurations on multiple OOS sub-periods.

Faster than full walk-forward: runs each (strategy, params, capital) combo
on (a) full 2020-2025 IS, (b) yearly buckets, (c) bull vs bear sub-periods.
"""
from __future__ import annotations
import json
import logging
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_fetcher.universe import csi300  # noqa: E402
from backtest.engine import BacktestEngine, BacktestConfig  # noqa: E402
from backtest.grid_search import load_universe_data  # noqa: E402
from backtest.metrics import (  # noqa: E402
    cagr,
    sharpe,
    max_drawdown,
    calmar,
    monthly_win_rate,
    sortino,
)
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from strategies.momentum_rotation import MomentumRotationStrategy  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("evaluate_winners")

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)

UNIVERSE_LIMIT = 100
START = "2020-01-01"
END = "2025-04-30"
CAPITALS = [20000, 50000, 100000]

WINNERS = [
    ("dual_ma", DualMAStrategy, {"fast": 5, "slow": 30, "atr_stop_mult": 3.0}),
    ("dual_ma_alt", DualMAStrategy, {"fast": 5, "slow": 60, "atr_stop_mult": 2.0}),
    ("momentum_rotation", MomentumRotationStrategy, {"lookback": 30, "rebalance_days": 10, "top_k": 5}),
    ("momentum_rotation_alt", MomentumRotationStrategy, {"lookback": 60, "rebalance_days": 10, "top_k": 5}),
]

PERIODS = [
    ("full_2020_2025", "2020-01-01", "2025-04-30"),
    ("y2020", "2020-01-01", "2020-12-31"),
    ("y2021", "2021-01-01", "2021-12-31"),
    ("y2022", "2022-01-01", "2022-12-31"),
    ("y2023", "2023-01-01", "2023-12-31"),
    ("y2024", "2024-01-01", "2024-12-31"),
    ("y2025_ytd", "2025-01-01", "2025-04-30"),
    ("bull_2020h2_2021", "2020-07-01", "2021-12-31"),
    ("bear_2022_2024h1", "2022-01-01", "2024-06-30"),
]


def slice_data(data: dict, start: str, end: str) -> dict:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    out = {}
    for sym, df in data.items():
        sl = df.loc[(df.index >= s) & (df.index <= e)]
        if len(sl) >= 60:
            out[sym] = sl
    return out


def run_one(strategy_cls, params: dict, capital: float, data: dict) -> dict:
    cfg = BacktestConfig(initial_cash=capital)
    res = BacktestEngine(cfg, strategy_cls(**params), data).run()
    eq = res.equity_curve
    return {
        "final_equity": float(res.final_equity),
        "n_trades": int(len(res.trades)),
        "cagr": float(cagr(eq)),
        "sharpe": float(sharpe(eq)),
        "sortino": float(sortino(eq)),
        "max_dd": float(max_drawdown(eq)),
        "calmar": float(calmar(eq)),
        "monthly_win_rate": float(monthly_win_rate(eq)),
    }


def main() -> None:
    universe = csi300()[:UNIVERSE_LIMIT]
    full_data = load_universe_data(universe, START, END)
    log.info("loaded %d symbols", len(full_data))

    rows: list[dict] = []
    for period_name, p_start, p_end in PERIODS:
        sub = slice_data(full_data, p_start, p_end)
        log.info("period %s -> %d symbols, %s..%s", period_name, len(sub), p_start, p_end)
        for label, cls, params in WINNERS:
            for cap in CAPITALS:
                try:
                    m = run_one(cls, params, cap, sub)
                    rows.append({
                        "strategy": label,
                        "params": ",".join(f"{k}={v}" for k, v in sorted(params.items())),
                        "capital": cap,
                        "period": period_name,
                        "p_start": p_start,
                        "p_end": p_end,
                        **m,
                    })
                    log.info("  %s/%s cap=%s sharpe=%.2f cagr=%.1f%% mdd=%.1f%% trades=%d",
                             label, ",".join(f"{k}={v}" for k, v in sorted(params.items())),
                             cap, m["sharpe"], m["cagr"]*100, m["max_dd"]*100, m["n_trades"])
                except Exception as e:
                    log.exception("failed %s %s cap=%s period=%s: %s", label, params, cap, period_name, e)

    df = pd.DataFrame(rows)
    out_csv = REPORTS / "evaluate_winners.csv"
    df.to_csv(out_csv, index=False)

    # Markdown summary
    md_lines = ["# Winner Evaluation Across Sub-Periods", ""]
    md_lines.append(f"Universe: top {UNIVERSE_LIMIT} CSI300 symbols. Capitals: {CAPITALS}.\n")
    for label in df["strategy"].unique():
        md_lines.append(f"\n## {label}")
        sub = df[df["strategy"] == label]
        params_str = sub["params"].iloc[0]
        md_lines.append(f"- params: `{params_str}`\n")
        for cap in CAPITALS:
            md_lines.append(f"\n### Capital {cap}\n")
            md_lines.append("| period | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |")
            md_lines.append("|---|---|---|---|---|---|---|---|")
            for _, r in sub[sub["capital"] == cap].iterrows():
                md_lines.append(
                    f"| {r['period']} | {r['sharpe']:.2f} | {r['cagr']*100:.1f}% | "
                    f"{r['max_dd']*100:.1f}% | {r['calmar']:.2f} | {r['monthly_win_rate']*100:.1f}% | "
                    f"{r['n_trades']} | {r['final_equity']:.0f} |"
                )
    out_md = REPORTS / "evaluate_winners.md"
    out_md.write_text("\n".join(md_lines), encoding="utf-8")

    log.info("wrote %s and %s", out_csv, out_md)


if __name__ == "__main__":
    main()
