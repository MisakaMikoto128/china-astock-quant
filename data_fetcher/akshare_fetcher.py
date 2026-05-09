"""AKShare-based daily OHLCV fetcher with on-disk Parquet cache."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
RAW_DIR: Path = PROJECT_ROOT / "data" / "raw"

_VALID_ADJUST = {"qfq", "hfq", ""}

_COLUMN_MAP = {
    "日期": "date",
    "开盘": "open",
    "收盘": "close",
    "最高": "high",
    "最低": "low",
    "成交量": "volume",
    "成交额": "amount",
}

_OUTPUT_COLUMNS = ["open", "high", "low", "close", "volume", "amount"]


def _validate_adjust(adjust: str) -> None:
    if adjust not in _VALID_ADJUST:
        raise ValueError(f"adjust must be one of {_VALID_ADJUST}, got {adjust!r}")


def _normalize_symbol(symbol: str) -> str:
    s = str(symbol).strip().upper()
    for prefix in ("SH", "SZ", "BJ"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.lstrip(".")
    if not s.isdigit() or len(s) != 6:
        raise ValueError(f"invalid A-share symbol: {symbol!r}")
    return s


def _normalize_date(date_str: str) -> str:
    ts = pd.Timestamp(date_str)
    return ts.strftime("%Y%m%d")


def cache_path(symbol: str, adjust: str = "qfq") -> Path:
    _validate_adjust(adjust)
    sym = _normalize_symbol(symbol)
    sub = adjust if adjust else "raw"
    return RAW_DIR / sub / f"{sym}.parquet"


def save_cache(symbol: str, df: pd.DataFrame, adjust: str = "qfq") -> None:
    if df is None or df.empty:
        logger.debug("skip caching empty df for %s", symbol)
        return
    path = cache_path(symbol, adjust)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    if out.index.name == "date" or isinstance(out.index, pd.DatetimeIndex):
        out = out.reset_index()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"])
    out = out.drop_duplicates(subset=["date"]).sort_values("date")
    out.to_parquet(path, index=False)
    logger.debug("cached %d rows for %s -> %s", len(out), symbol, path)


def load_cached(symbol: str, adjust: str = "qfq") -> Optional[pd.DataFrame]:
    path = cache_path(symbol, adjust)
    if not path.exists():
        return None
    try:
        df = pd.read_parquet(path)
    except Exception as exc:
        logger.warning("failed to read cache %s: %s", path, exc)
        return None
    if "date" not in df.columns:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").drop_duplicates(subset=["date"])
    df = df.set_index("date")
    return df


def _fetch_with_retry(
    symbol: str,
    start: str,
    end: str,
    adjust: str,
    retries: int = 3,
    backoff: float = 1.5,
) -> pd.DataFrame:
    import akshare as ak  # lazy import; akshare is slow to import

    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            df = ak.stock_zh_a_hist(
                symbol=symbol,
                period="daily",
                start_date=start,
                end_date=end,
                adjust=adjust,
            )
            return df
        except Exception as exc:  # network / parse failures
            last_exc = exc
            wait = backoff ** attempt
            logger.warning(
                "fetch %s attempt %d/%d failed: %s; sleeping %.2fs",
                symbol, attempt + 1, retries, exc, wait,
            )
            time.sleep(wait)
    assert last_exc is not None
    raise last_exc


def _normalize_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=_OUTPUT_COLUMNS, index=pd.DatetimeIndex([], name="date"))
    cols = {c: _COLUMN_MAP[c] for c in df.columns if c in _COLUMN_MAP}
    out = df.rename(columns=cols).copy()
    if "date" not in out.columns:
        raise RuntimeError(f"unexpected akshare schema: {list(df.columns)}")
    out["date"] = pd.to_datetime(out["date"])
    keep = ["date"] + [c for c in _OUTPUT_COLUMNS if c in out.columns]
    out = out[keep]
    for col in _OUTPUT_COLUMNS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.sort_values("date").drop_duplicates(subset=["date"])
    out = out.set_index("date")
    return out


def fetch_daily(
    symbol: str,
    start: str,
    end: str,
    adjust: str = "qfq",
) -> pd.DataFrame:
    """Fetch a single symbol's daily OHLCV from AKShare."""
    _validate_adjust(adjust)
    sym = _normalize_symbol(symbol)
    s = _normalize_date(start)
    e = _normalize_date(end)
    logger.info("fetch_daily %s %s..%s adjust=%s", sym, s, e, adjust or "raw")
    raw = _fetch_with_retry(sym, s, e, adjust)
    return _normalize_frame(raw)


def fetch_daily_batch(
    symbols: list[str],
    start: str,
    end: str,
    adjust: str = "qfq",
    n_jobs: int = 1,
    sleep: float = 0.2,
) -> dict[str, pd.DataFrame]:
    """Fetch many symbols. Sequential when n_jobs<=1, threaded otherwise."""
    _validate_adjust(adjust)
    results: dict[str, pd.DataFrame] = {}

    if n_jobs <= 1:
        for sym in symbols:
            try:
                results[sym] = fetch_daily(sym, start, end, adjust)
            except Exception as exc:
                logger.error("fetch failed for %s: %s", sym, exc)
                results[sym] = pd.DataFrame(
                    columns=_OUTPUT_COLUMNS,
                    index=pd.DatetimeIndex([], name="date"),
                )
            if sleep > 0:
                time.sleep(sleep)
        return results

    def _worker(sym: str) -> tuple[str, pd.DataFrame]:
        try:
            df = fetch_daily(sym, start, end, adjust)
        except Exception as exc:
            logger.error("fetch failed for %s: %s", sym, exc)
            df = pd.DataFrame(
                columns=_OUTPUT_COLUMNS,
                index=pd.DatetimeIndex([], name="date"),
            )
        if sleep > 0:
            time.sleep(sleep)
        return sym, df

    with ThreadPoolExecutor(max_workers=n_jobs) as pool:
        futures = [pool.submit(_worker, s) for s in symbols]
        for fut in as_completed(futures):
            sym, df = fut.result()
            results[sym] = df
    return results


def fetch_or_load(
    symbol: str,
    start: str,
    end: str,
    adjust: str = "qfq",
    refresh: bool = False,
) -> pd.DataFrame:
    """Return cached slice if it covers [start, end]; else re-fetch and merge."""
    _validate_adjust(adjust)
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)

    cached = None if refresh else load_cached(symbol, adjust)
    if cached is not None and not cached.empty:
        c_min = cached.index.min()
        c_max = cached.index.max()
        if c_min <= start_ts and c_max >= end_ts:
            return cached.loc[start_ts:end_ts].copy()

    fresh = fetch_daily(symbol, start, end, adjust)
    if cached is not None and not cached.empty and not fresh.empty:
        merged = pd.concat([cached, fresh])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    else:
        merged = fresh

    save_cache(symbol, merged, adjust)
    if merged.empty:
        return merged
    return merged.loc[start_ts:end_ts].copy()
