"""Tests for data_fetcher.akshare_fetcher and data_fetcher.universe."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_fetcher import akshare_fetcher as af  # noqa: E402

LIVE = os.environ.get("RUN_LIVE_TESTS") == "1"


# ---------- non-network unit tests ----------

def test_normalize_symbol_strips_prefix():
    assert af._normalize_symbol("000001") == "000001"
    assert af._normalize_symbol("sh600000") == "600000"
    assert af._normalize_symbol("SZ.000001") == "000001"
    assert af._normalize_symbol(" 600519 ") == "600519"


def test_normalize_symbol_rejects_garbage():
    with pytest.raises(ValueError):
        af._normalize_symbol("abc")
    with pytest.raises(ValueError):
        af._normalize_symbol("12345")
    with pytest.raises(ValueError):
        af._normalize_symbol("1234567")


def test_validate_adjust():
    af._validate_adjust("qfq")
    af._validate_adjust("hfq")
    af._validate_adjust("")
    with pytest.raises(ValueError):
        af._validate_adjust("foo")


def test_normalize_date():
    assert af._normalize_date("2024-01-02") == "20240102"
    assert af._normalize_date("20240102") == "20240102"


def test_cache_path_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    p = af.cache_path("000001", "qfq")
    assert p == tmp_path / "qfq" / "000001.parquet"
    p2 = af.cache_path("600000", "")
    assert p2 == tmp_path / "raw" / "600000.parquet"


def _make_raw_df() -> pd.DataFrame:
    return pd.DataFrame({
        "日期": ["2024-04-01", "2024-04-02", "2024-04-03"],
        "开盘": [10.0, 10.5, 10.2],
        "收盘": [10.5, 10.2, 10.8],
        "最高": [10.6, 10.6, 10.9],
        "最低": [9.9, 10.1, 10.1],
        "成交量": [1000, 1500, 1200],
        "成交额": [10500.0, 15300.0, 12900.0],
        "振幅": [1.0, 1.0, 1.0],
        "涨跌幅": [0.5, -2.8, 5.8],
        "涨跌额": [0.05, -0.3, 0.6],
        "换手率": [0.1, 0.15, 0.12],
    })


def test_normalize_frame_renames_chinese_columns():
    raw = _make_raw_df()
    out = af._normalize_frame(raw)
    assert list(out.columns) == ["open", "high", "low", "close", "volume", "amount"]
    assert out.index.name == "date"
    assert isinstance(out.index, pd.DatetimeIndex)
    assert out.index.is_monotonic_increasing
    assert len(out) == 3
    assert out.loc[pd.Timestamp("2024-04-02"), "close"] == pytest.approx(10.2)


def test_normalize_frame_handles_empty():
    empty = pd.DataFrame()
    out = af._normalize_frame(empty)
    assert out.empty
    assert list(out.columns) == ["open", "high", "low", "close", "volume", "amount"]


def test_save_and_load_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    df = af._normalize_frame(_make_raw_df())
    af.save_cache("000001", df, "qfq")
    p = af.cache_path("000001", "qfq")
    assert p.exists()

    loaded = af.load_cached("000001", "qfq")
    assert loaded is not None
    assert loaded.index.name == "date"
    assert isinstance(loaded.index, pd.DatetimeIndex)
    assert list(loaded.columns) == ["open", "high", "low", "close", "volume", "amount"]
    pd.testing.assert_frame_equal(
        loaded.sort_index(), df.sort_index(), check_freq=False,
    )


def test_load_cached_missing_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    assert af.load_cached("999999", "qfq") is None


def test_save_cache_skips_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    af.save_cache("000001", pd.DataFrame(), "qfq")
    assert not af.cache_path("000001", "qfq").exists()


def test_fetch_or_load_uses_cache_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    df = af._normalize_frame(_make_raw_df())
    af.save_cache("000001", df, "qfq")

    def boom(*a, **kw):
        raise AssertionError("network should not be called")

    monkeypatch.setattr(af, "_fetch_with_retry", boom)
    out = af.fetch_or_load("000001", "2024-04-01", "2024-04-03", "qfq")
    assert len(out) == 3
    assert out.index.min() == pd.Timestamp("2024-04-01")
    assert out.index.max() == pd.Timestamp("2024-04-03")


def test_fetch_or_load_refreshes_when_range_extends(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "RAW_DIR", tmp_path)
    df = af._normalize_frame(_make_raw_df())
    af.save_cache("000001", df, "qfq")

    extended = pd.DataFrame({
        "日期": ["2024-04-03", "2024-04-04", "2024-04-05"],
        "开盘": [10.2, 10.8, 11.0],
        "收盘": [10.8, 11.0, 11.3],
        "最高": [10.9, 11.2, 11.4],
        "最低": [10.1, 10.7, 10.9],
        "成交量": [1200, 1300, 1400],
        "成交额": [12900.0, 14300.0, 15800.0],
        "振幅": [1.0, 1.0, 1.0],
        "涨跌幅": [5.8, 1.8, 2.7],
        "涨跌额": [0.6, 0.2, 0.3],
        "换手率": [0.12, 0.13, 0.14],
    })

    def fake_fetch(symbol, start, end, adjust, retries=3, backoff=1.5):
        return extended

    monkeypatch.setattr(af, "_fetch_with_retry", fake_fetch)
    out = af.fetch_or_load("000001", "2024-04-01", "2024-04-05", "qfq")
    assert len(out) == 5
    assert out.index.min() == pd.Timestamp("2024-04-01")
    assert out.index.max() == pd.Timestamp("2024-04-05")


def test_fetch_with_retry_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def fake_ak_call(**kwargs):
        calls["n"] += 1
        if calls["n"] < 2:
            raise ConnectionError("transient")
        return _make_raw_df()

    fake_ak = type("FakeAK", (), {"stock_zh_a_hist": staticmethod(fake_ak_call)})

    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "akshare":
            return fake_ak
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    monkeypatch.setattr("time.sleep", lambda *_a, **_k: None)

    raw = af._fetch_with_retry("000001", "20240401", "20240403", "qfq")
    assert calls["n"] == 2
    assert "日期" in raw.columns


# ---------- universe tests (non-network) ----------

def test_universe_dispatch_invalid():
    from data_fetcher import universe as uv
    with pytest.raises(ValueError):
        uv.get_universe("notarealindex")


def test_universe_extract_symbols():
    from data_fetcher import universe as uv
    df = pd.DataFrame({"成分券代码": ["000001", "600000", "300750"]})
    assert uv._extract_symbols(df) == ["000001", "300750", "600000"]


# ---------- live (network) tests, gated ----------

@pytest.mark.skipif(not LIVE, reason="set RUN_LIVE_TESTS=1 to enable")
def test_live_fetch_daily_smoke():
    df = af.fetch_daily("000001", "2025-04-01", "2025-04-30", "qfq")
    assert not df.empty
    assert {"open", "high", "low", "close", "volume", "amount"}.issubset(df.columns)
    assert df.index.is_monotonic_increasing


@pytest.mark.skipif(not LIVE, reason="set RUN_LIVE_TESTS=1 to enable")
def test_live_csi300_size():
    from data_fetcher.universe import csi300
    syms = csi300()
    assert 250 <= len(syms) <= 350
    assert all(s.isdigit() and len(s) == 6 for s in syms)
