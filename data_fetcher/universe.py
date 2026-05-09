"""Index constituent (universe) fetchers for CSI300 / CSI500 / SSE50."""

from __future__ import annotations

import logging
from typing import Callable

import pandas as pd

logger = logging.getLogger(__name__)

_INDEX_CODES = {
    "csi300": "000300",
    "csi500": "000905",
    "sse50": "000016",
}

_SYMBOL_COL_CANDIDATES = ("成分券代码", "成份券代码", "成份股代码", "证券代码", "代码", "stock_code")


def _extract_symbols(df: pd.DataFrame) -> list[str]:
    if df is None or df.empty:
        return []
    col = next((c for c in _SYMBOL_COL_CANDIDATES if c in df.columns), None)
    if col is None:
        raise RuntimeError(f"could not find symbol column in: {list(df.columns)}")
    out = (
        df[col]
        .astype(str)
        .str.extract(r"(\d{6})", expand=False)
        .dropna()
        .tolist()
    )
    return sorted(set(out))


def _fetch_index_constituents(symbol: str) -> list[str]:
    import akshare as ak  # lazy import

    df = ak.index_stock_cons_csindex(symbol=symbol)
    return _extract_symbols(df)


def csi300() -> list[str]:
    return _fetch_index_constituents(_INDEX_CODES["csi300"])


def csi500() -> list[str]:
    return _fetch_index_constituents(_INDEX_CODES["csi500"])


def sse50() -> list[str]:
    return _fetch_index_constituents(_INDEX_CODES["sse50"])


_DISPATCH: dict[str, Callable[[], list[str]]] = {
    "csi300": csi300,
    "csi500": csi500,
    "sse50": sse50,
    "hs300": csi300,
    "zz500": csi500,
    "sz50": sse50,
}


def get_universe(name: str) -> list[str]:
    key = name.strip().lower()
    if key not in _DISPATCH:
        raise ValueError(
            f"unknown universe {name!r}; expected one of {sorted(_DISPATCH)}"
        )
    return _DISPATCH[key]()
