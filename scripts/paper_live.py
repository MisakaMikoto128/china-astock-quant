from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_fetcher.akshare_fetcher import load_cached  # noqa: E402
from data_fetcher.universe import get_universe  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402
from trading.paper_broker import PaperBroker  # noqa: E402
from trading.replay_runner import PaperRunner  # noqa: E402

logger = logging.getLogger("paper_live")

try:
    from zoneinfo import ZoneInfo
    _SH_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover - very old Python
    _SH_TZ = timezone(timedelta(hours=8))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Paper-broker live snapshot harness")
    p.add_argument("--universe", default="csi300")
    p.add_argument("--max-symbols", type=int, default=5)
    p.add_argument("--capital", type=float, default=50_000.0)
    p.add_argument("--bars", type=int, default=3)
    p.add_argument("--interval-seconds", type=int, default=60)
    p.add_argument("--out", default="reports/paper_live.csv")
    p.add_argument("--log-level", default="INFO")
    return p.parse_args()


def is_a_share_market_open(now: datetime | None = None) -> bool:
    now = now or datetime.now(_SH_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_SH_TZ)
    if now.weekday() >= 5:
        return False
    t = now.time()
    morning = dtime(9, 30) <= t <= dtime(11, 30)
    afternoon = dtime(13, 0) <= t <= dtime(15, 0)
    return morning or afternoon


def load_universe_safely(name: str, limit: int) -> list[str]:
    try:
        symbols = get_universe(name)
    except Exception as exc:
        logger.warning("get_universe(%s) failed (%s); falling back to cached files", name, exc)
        cache_dir = PROJECT_ROOT / "data" / "raw" / "qfq"
        symbols = sorted(p.stem for p in cache_dir.glob("*.parquet"))
    return symbols[:limit]


def load_history_window(symbols: list[str], lookback_days: int = 400) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sym in symbols:
        df = load_cached(sym)
        if df is None or df.empty:
            continue
        out[sym] = df.tail(lookback_days).copy()
    return out


def fetch_spot_with_retry(retries: int = 3, backoff: float = 5.0) -> pd.DataFrame | None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            import akshare as ak

            df = ak.stock_zh_a_spot_em()
            if df is None or df.empty:
                raise RuntimeError("empty spot snapshot")
            return df
        except Exception as exc:
            last_exc = exc
            wait = backoff * (attempt + 1)
            logger.warning(
                "stock_zh_a_spot_em attempt %d/%d failed: %s; sleeping %.1fs",
                attempt + 1, retries, exc, wait,
            )
            time.sleep(wait)
    logger.error("stock_zh_a_spot_em failed after %d retries: %s", retries, last_exc)
    return None


def latest_close_from_spot(spot_df: pd.DataFrame, symbols: list[str]) -> dict[str, float]:
    code_col = next((c for c in ("代码", "code", "symbol") if c in spot_df.columns), None)
    price_col = next((c for c in ("最新价", "latest_price", "price", "close") if c in spot_df.columns), None)
    if code_col is None or price_col is None:
        logger.warning("spot snapshot missing expected columns: %s", list(spot_df.columns))
        return {}
    sub = spot_df[[code_col, price_col]].copy()
    sub[code_col] = sub[code_col].astype(str).str.zfill(6)
    sub[price_col] = pd.to_numeric(sub[price_col], errors="coerce")
    sub = sub.dropna(subset=[price_col])
    sub = sub[sub[code_col].isin(set(symbols))]
    return {row[code_col]: float(row[price_col]) for _, row in sub.iterrows()}


def write_markdown(
    md_path: Path,
    args: argparse.Namespace,
    frame: pd.DataFrame,
    broker: PaperBroker,
    mode: str,
) -> None:
    orders = broker.query_orders()
    fills = [o for o in orders if o.get("status") == "filled"]
    bars = len(frame)
    final_equity = float(frame["equity"].iloc[-1]) if not frame.empty else float(args.capital)
    init_equity = float(args.capital)
    pnl = final_equity - init_equity

    lines: list[str] = []
    lines.append("# Paper Live Report")
    lines.append("")
    lines.append(f"- mode: **{mode}**")
    lines.append(f"- universe: `{args.universe}` (max_symbols={args.max_symbols})")
    lines.append(f"- bars: {args.bars} (interval={args.interval_seconds}s)")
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
    if not frame.empty:
        lines.append("## Run frame")
        lines.append("")
        lines.append("| date | equity | cash | positions | submitted | filled |")
        lines.append("|---|---:|---:|---:|---:|---:|")
        for _, r in frame.iterrows():
            lines.append(
                f"| {pd.Timestamp(r['date']).strftime('%Y-%m-%d %H:%M:%S')} "
                f"| {r['equity']:,.2f} | {r['cash']:,.2f} | {int(r['positions_count'])} "
                f"| {int(r['orders_submitted'])} | {int(r['orders_filled'])} |"
            )
        lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def run_fallback_replay(args: argparse.Namespace, history: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, PaperBroker, str]:
    all_dates: set[pd.Timestamp] = set()
    for df in history.values():
        all_dates.update(df.index.tolist())
    sorted_dates = sorted(all_dates)
    if not sorted_dates:
        logger.error("no cached dates available for fallback replay")
        return pd.DataFrame(), PaperBroker(initial_cash=args.capital), "fallback (no data)"
    n = max(1, args.bars)
    last_dates = sorted_dates[-n:]
    start = last_dates[0]
    end = last_dates[-1]

    broker = PaperBroker(initial_cash=args.capital)
    broker.connect()
    strategy = DualMAStrategy(fast=5, slow=60, atr_stop_mult=2.0)
    runner = PaperRunner(
        strategy=strategy,
        broker=broker,
        universe=list(history.keys()),
        history=history,
        lookback_bars=180,
    )
    frame = runner.run(start, end)
    return frame, broker, f"fallback-replay (last {len(last_dates)} cached bars: {start.date()}..{end.date()})"


def run_live_polling(args: argparse.Namespace, history: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, PaperBroker, str]:
    symbols = list(history.keys())
    broker = PaperBroker(initial_cash=args.capital)
    broker.connect()
    strategy = DualMAStrategy(fast=5, slow=60, atr_stop_mult=2.0)
    runner = PaperRunner(
        strategy=strategy,
        broker=broker,
        universe=symbols,
        history=history,
        lookback_bars=180,
    )

    for i in range(args.bars):
        spot = fetch_spot_with_retry()
        if spot is None:
            logger.warning("snapshot %d/%d skipped (network failure)", i + 1, args.bars)
        else:
            closes = latest_close_from_spot(spot, symbols)
            now = pd.Timestamp(datetime.now(_SH_TZ).replace(tzinfo=None))
            # Append synthetic "live bar" to in-memory history so MAs are computed over real history + tick.
            for sym, px in closes.items():
                df = runner.history.get(sym)
                if df is None or df.empty:
                    continue
                last_row = df.iloc[-1]
                new_row = pd.DataFrame(
                    {"open": [px], "high": [px], "low": [px], "close": [px], "volume": [last_row.get("volume", 0)]},
                    index=pd.DatetimeIndex([now]),
                )
                runner.history[sym] = pd.concat([df, new_row])
                broker.update_price(sym, px)
            runner.step(now)
            logger.info("snapshot %d/%d processed: %d symbols priced", i + 1, args.bars, len(closes))

        if i + 1 < args.bars:
            time.sleep(max(1, args.interval_seconds))

    return runner.frame(), broker, "live-snapshot"


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    symbols = load_universe_safely(args.universe, args.max_symbols)
    history = load_history_window(symbols)
    logger.info("loaded %d cached symbols", len(history))
    if not history:
        logger.error("no cached data; cannot proceed")
        return 2

    market_open = is_a_share_market_open()
    if market_open:
        logger.info("A-share market is OPEN; running live snapshot polling")
        frame, broker, mode = run_live_polling(args, history)
    else:
        logger.info("A-share market is CLOSED; running FALLBACK replay over last %d cached bars", args.bars)
        frame, broker, mode = run_fallback_replay(args, history)

    out_csv = (PROJECT_ROOT / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_csv, index=False)

    md_path = out_csv.with_suffix(".md")
    write_markdown(md_path, args, frame, broker, mode)

    final_eq = float(frame["equity"].iloc[-1]) if not frame.empty else float(args.capital)
    submitted = int(frame["orders_submitted"].sum()) if not frame.empty else 0
    filled = int(frame["orders_filled"].sum()) if not frame.empty else 0
    print(
        f"paper_live done [{mode}]: bars={len(frame)} symbols={len(history)} "
        f"submitted={submitted} filled={filled} final_equity={final_eq:,.2f} csv={out_csv}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
