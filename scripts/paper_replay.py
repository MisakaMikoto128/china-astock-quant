from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_fetcher.akshare_fetcher import load_cached  # noqa: E402
from data_fetcher.universe import get_universe  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from strategies.mean_reversion import MeanReversionStrategy  # noqa: E402
from strategies.momentum_rotation import MomentumRotationStrategy  # noqa: E402
from trading.paper_broker import PaperBroker  # noqa: E402
from trading.replay_runner import PaperRunner  # noqa: E402

logger = logging.getLogger("paper_replay")

STRATEGY_REGISTRY: dict[str, dict[str, Any]] = {
    "dual_ma": {
        "cls": DualMAStrategy,
        "params": {"fast": 5, "slow": 60, "atr_stop_mult": 2.0},
    },
    "mean_reversion": {
        "cls": MeanReversionStrategy,
        "params": {},
    },
    "momentum_rotation": {
        "cls": MomentumRotationStrategy,
        "params": {"lookback": 30, "rebalance_days": 10, "top_k": 5},
    },
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Paper-broker replay harness")
    p.add_argument("--universe", default="csi300")
    p.add_argument("--max-symbols", type=int, default=30)
    p.add_argument("--start", default="2025-01-01")
    p.add_argument("--end", default="2025-04-30")
    p.add_argument("--capital", type=float, default=50_000.0)
    p.add_argument("--strategy", default="dual_ma", choices=list(STRATEGY_REGISTRY))
    p.add_argument("--out", default="reports/paper_replay.csv")
    p.add_argument("--log-level", default="INFO")
    return p.parse_args()


def load_universe_safely(name: str, limit: int) -> list[str]:
    try:
        symbols = get_universe(name)
    except Exception as exc:
        logger.warning("get_universe(%s) failed (%s); falling back to cached files", name, exc)
        cache_dir = PROJECT_ROOT / "data" / "raw" / "qfq"
        symbols = sorted(p.stem for p in cache_dir.glob("*.parquet"))
    return symbols[:limit]


def load_history(symbols: list[str], start: str, end: str) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    s = pd.Timestamp(start)
    e = pd.Timestamp(end)
    for sym in symbols:
        df = load_cached(sym)
        if df is None or df.empty:
            continue
        sl = df.loc[(df.index >= s) & (df.index <= e)]
        if len(sl) < 5:
            continue
        out[sym] = sl
    return out


def build_strategy(name: str) -> Any:
    spec = STRATEGY_REGISTRY[name]
    return spec["cls"](**spec["params"])


def latest_close_factory(history: dict[str, pd.DataFrame]) -> dict[str, float]:
    out: dict[str, float] = {}
    for sym, df in history.items():
        if not df.empty:
            out[sym] = float(df["close"].iloc[-1])
    return out


def write_markdown(
    md_path: Path,
    args: argparse.Namespace,
    frame: pd.DataFrame,
    broker: PaperBroker,
) -> None:
    orders = broker.query_orders()
    fills = [o for o in orders if o.get("status") == "filled"]
    bars = len(frame)
    final_equity = float(frame["equity"].iloc[-1]) if not frame.empty else float(args.capital)
    init_equity = float(args.capital)
    pnl = final_equity - init_equity
    last5 = frame.tail(5)[["date", "equity", "cash", "positions_count"]] if not frame.empty else frame

    # Naive per-symbol P&L: for each filled symbol, sum sell_proceeds - buy_cost
    sym_pnl: dict[str, float] = {}
    for o in fills:
        sym = o["symbol"]
        side = o["side"]
        qty = int(o["quantity"])
        price = float(o.get("filled_price") or 0.0)
        fees = float(o.get("fees") or 0.0)
        sign = -1 if side == "buy" else 1
        sym_pnl[sym] = sym_pnl.get(sym, 0.0) + sign * (price * qty) - fees
    top_trades = sorted(sym_pnl.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]

    lines: list[str] = []
    lines.append("# Paper Replay Report")
    lines.append("")
    lines.append(f"- strategy: `{args.strategy}`")
    lines.append(f"- universe: `{args.universe}` (max_symbols={args.max_symbols})")
    lines.append(f"- range: {args.start} .. {args.end}")
    lines.append(f"- capital (initial): {init_equity:,.2f}")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- bars run: {bars}")
    lines.append(f"- orders submitted: {len(orders)}")
    lines.append(f"- orders filled: {len(fills)}")
    lines.append(f"- final equity: {final_equity:,.2f}")
    lines.append(f"- P&L: {pnl:,.2f} ({(pnl / init_equity * 100):+.2f}%)")
    lines.append("")
    lines.append("## Last 5 equity-curve rows")
    lines.append("")
    if not last5.empty:
        lines.append("| date | equity | cash | positions |")
        lines.append("|---|---:|---:|---:|")
        for _, r in last5.iterrows():
            lines.append(
                f"| {pd.Timestamp(r['date']).date()} | {r['equity']:,.2f} | "
                f"{r['cash']:,.2f} | {int(r['positions_count'])} |"
            )
    lines.append("")
    lines.append("## Top 5 trades by |P&L|")
    lines.append("")
    if top_trades:
        lines.append("| symbol | net P&L |")
        lines.append("|---|---:|")
        for sym, v in top_trades:
            lines.append(f"| {sym} | {v:,.2f} |")
    else:
        lines.append("_(no fills)_")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    symbols = load_universe_safely(args.universe, args.max_symbols)
    logger.info("requested %d symbols from %s", len(symbols), args.universe)
    history = load_history(symbols, args.start, args.end)
    logger.info("loaded %d cached symbols (skipped %d missing)", len(history), len(symbols) - len(history))
    if not history:
        logger.error("no cached data found in range; aborting")
        return 2

    broker = PaperBroker(initial_cash=args.capital)
    broker.connect()
    strategy = build_strategy(args.strategy)
    runner = PaperRunner(
        strategy=strategy,
        broker=broker,
        universe=list(history.keys()),
        history=history,
        lookback_bars=180,
    )
    frame = runner.run(args.start, args.end)

    out_csv = (PROJECT_ROOT / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_csv, index=False)

    md_path = out_csv.with_suffix(".md")
    write_markdown(md_path, args, frame, broker)

    final_eq = float(frame["equity"].iloc[-1]) if not frame.empty else float(args.capital)
    submitted = int(frame["orders_submitted"].sum()) if not frame.empty else 0
    filled = int(frame["orders_filled"].sum()) if not frame.empty else 0
    print(
        f"paper_replay done: bars={len(frame)} symbols={len(history)} "
        f"submitted={submitted} filled={filled} final_equity={final_eq:,.2f} csv={out_csv}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
