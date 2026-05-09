"""Bulk-download A-share daily OHLCV for a named universe."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

# allow running as `python scripts/download_data.py` from project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_fetcher.akshare_fetcher import fetch_or_load  # noqa: E402
from data_fetcher.universe import get_universe  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Bulk-download A-share daily OHLCV.")
    p.add_argument("--universe", required=True, help="csi300 | csi500 | sse50")
    p.add_argument("--start", required=True, help="YYYY-MM-DD")
    p.add_argument("--end", required=True, help="YYYY-MM-DD")
    p.add_argument("--adjust", default="qfq", choices=["qfq", "hfq", ""],
                   help="qfq (default), hfq, or empty for raw")
    p.add_argument("--sleep", type=float, default=0.2,
                   help="seconds to sleep between calls (default 0.2)")
    p.add_argument("--refresh", action="store_true",
                   help="ignore existing cache and re-download")
    p.add_argument("--limit", type=int, default=0,
                   help="optional cap on # symbols (0=all)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args(argv)

    print(f"[download_data] universe={args.universe}")
    symbols = get_universe(args.universe)
    if args.limit > 0:
        symbols = symbols[: args.limit]
    total = len(symbols)
    print(f"[download_data] resolved {total} symbols; downloading "
          f"{args.start} -> {args.end} adjust={args.adjust or 'raw'}")

    successes = 0
    failures: list[tuple[str, str]] = []
    t0 = time.time()
    for i, sym in enumerate(symbols, start=1):
        try:
            df = fetch_or_load(
                sym, args.start, args.end,
                adjust=args.adjust, refresh=args.refresh,
            )
            successes += 1
            print(f"[{i}/{total}] {sym} rows={len(df)}")
        except Exception as exc:  # noqa: BLE001
            failures.append((sym, str(exc)))
            print(f"[{i}/{total}] {sym} FAILED: {exc}")
        if args.sleep > 0 and i < total:
            time.sleep(args.sleep)

    dt = time.time() - t0
    print(f"[download_data] done in {dt:.1f}s; "
          f"ok={successes} fail={len(failures)}")
    if failures:
        print("[download_data] failed symbols:")
        for sym, err in failures:
            print(f"  {sym}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
