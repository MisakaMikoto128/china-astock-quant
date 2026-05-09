# china-astock-quant

> **English** · [中文](README.md)

A research-and-execution scaffolding for **Chinese A-share** quantitative trading on a personal CITIC Securities account. End-to-end: free historical data → realistic event-driven backtest → multi-config grid search → walk-forward style sub-period robustness checks → paper trading → swappable live broker (QMT / easytrader).

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-63%20passed-brightgreen.svg)](#testing)

## ⚠️ Risk Disclaimer

* This project is a **research tool**, not investment advice. Backtest performance ≠ live performance.
* **CITIC Securities offers no public retail REST API.** Live execution must go through QMT/MiniQMT (`xtquant`) or an `easytrader` GUI fallback. See [`docs/CITIC_TRADING.md`](docs/CITIC_TRADING.md).
* Run `PaperBroker` end-to-end first to verify orders, fills, and position queries before connecting a real account.
* Any approach that "cracks" or scrapes broker apps violates the broker's TOS. This project does not provide one.

## Why this exists

Chinese A-share retail quants face two annoying problems:

1. **No first-class API for most retail brokers.** Solutions are fragmented (QMT for qualified accounts, GUI automation for the rest, expensive vendor stacks for institutions). Most open-source frameworks ignore the broker layer entirely.
2. **Backtest engines that ignore market microstructure.** Real A-share trading has T+1 settlement, 100-share lots, asymmetric stamp duty, and per-exchange transfer fees. Most generic backtesters skip these and inflate returns.

This project bundles a microstructure-aware engine, an honest grid search, and a pluggable broker layer — plus an opinionated default strategy that has been validated across multiple sub-periods.

## Features

| Module | Item | Status |
| --- | --- | --- |
| Data | AKShare daily OHLCV + Parquet cache | ✅ |
| Data | CSI300 / CSI500 / SSE50 universes | ✅ |
| Data | Minute bars | ⏳ |
| Backtest | Event-driven engine (T+1, 100-share lot, commission/stamp/transfer fee, slippage) | ✅ |
| Backtest | Multi-symbol portfolio with ATR stop | ✅ |
| Backtest | Metrics (CAGR / Sharpe / Sortino / MaxDD / Calmar / monthly win rate / composite stability) | ✅ |
| Backtest | Grid search + walk-forward | ✅ |
| Strategies | Dual MA + ATR stop | ✅ |
| Strategies | RSI + Bollinger mean reversion | ✅ |
| Strategies | Momentum rotation (top-K) | ✅ |
| Strategies | Multi-factor / risk parity | ⏳ |
| Live | `PaperBroker` (in-memory simulator) | ✅ |
| Live | `QMTBroker` (xtquant; needs CITIC QMT entitlement) | ✅ |
| Live | `EasyTraderBroker` (THS independent trader fallback) | ✅ |
| Live | Direct CITIC public REST API | ❗ does not exist |

## Headline backtest result

`DualMAStrategy(fast=5, slow=60, atr_stop_mult=2.0)` over CSI300 top-100, 2020-01-02 to 2025-04-30:

| Initial capital | Sharpe | CAGR | MaxDD | Calmar | Monthly win rate | Final equity |
|---|---|---|---|---|---|---|
| 20,000 | **1.47** | 39.3% | 27.9% | 1.41 | 58.7% | 116,922 |
| 50,000 | 1.29 | 34.5% | 27.1% | 1.27 | 58.7% | 241,969 |
| 100,000 | 1.21 | 32.8% | 30.7% | 1.07 | 57.1% | 452,318 |

This is **not** the highest-CAGR config (a `slow=30` variant returned 47% CAGR but lost 17% in 2025 YTD). The recommended config trades a few percent CAGR for materially better year-by-year stability. See [`docs/STRATEGY_REPORT.md`](docs/STRATEGY_REPORT.md) for the full comparison and per-year breakdown.

> Both numbers come from in-sample grid search and are subject to look-ahead bias. Run `walk_forward.py` and 4–8 weeks of paper trading before considering real money.

## Install

```bash
git clone https://github.com/MisakaMikoto128/china-astock-quant.git
cd china-astock-quant
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt matplotlib seaborn
```

Tested on Python 3.11 / Windows 11. Linux / macOS should work with `source .venv/bin/activate`.

Optional live-trading deps (install only when you actually need them):

* `xtquant` — comes with the CITIC MiniQMT installer; manual copy.
* `easytrader` — `pip install easytrader`, only when using the GUI fallback.

## Quickstart (4 commands)

```bash
# 1) Download a small sample
.venv/Scripts/python.exe scripts/download_data.py --universe sse50 --start 2025-04-01 --end 2025-04-30 --limit 5

# 2) Run a tiny grid-search smoke
.venv/Scripts/python.exe scripts/strategy_search.py --universe sse50 --start 2025-01-01 --end 2025-04-30 \
    --max-symbols 10 --strategies dual_ma --capitals 50000 --out reports/smoke.json

# 3) Generate visualisations
.venv/Scripts/python.exe scripts/visualize_results.py

# 4) Drive a paper broker
.venv/Scripts/python.exe scripts/paper_replay.py --max-symbols 20 --start 2025-01-01 --end 2025-04-30 --capital 50000
```

Step-by-step walkthrough: [`docs/QUICKSTART.md`](docs/QUICKSTART.md). Virtualenv + visualisation + paper trading: [`docs/VENV_AND_VISUALIZATION.md`](docs/VENV_AND_VISUALIZATION.md).

## Repository layout

```
china-astock-quant/
├── data_fetcher/          AKShare + Parquet cache; CSI300 / CSI500 / SSE50 universes
├── backtest/              Engine, Portfolio, metrics, grid_search, walk_forward
├── strategies/            BaseStrategy + 3 reference strategies + shared indicators
├── trading/               BaseBroker + Paper / QMT / EasyTrader implementations
├── scripts/               CLIs: download_data, strategy_search, evaluate_winners,
│                          build_comparison, visualize_results, paper_replay, paper_live
├── tests/                 pytest (63 tests, 2 skipped network)
├── docs/                  CITIC_TRADING, BROKER_INTERFACE, ARCHITECTURE,
│                          QUICKSTART, STRATEGY_REPORT, VENV_AND_VISUALIZATION
├── reports/               Curated grid-search outputs and PNG charts
└── requirements.txt
```

Architecture, invariants and "how to add a new strategy / broker": [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Live trading

**Paper first, then live.**

1. Use `make_broker('paper', initial_cash=..., price_feed=...)` and run `scripts/paper_replay.py` or `paper_live.py` for at least 4–8 weeks.
2. Read [`docs/CITIC_TRADING.md`](docs/CITIC_TRADING.md) for QMT entitlement (≈ 500K CNY daily-average asset threshold) and the easytrader fallback.
3. Read [`docs/BROKER_INTERFACE.md`](docs/BROKER_INTERFACE.md) for the `BaseBroker` contract.
4. Switch to `make_broker('qmt', ...)` or `make_broker('easytrader', ...)`. Strategy code is unchanged.

## Testing

```bash
.venv/Scripts/python.exe -m pytest tests/ -q                             # 63 passed, 2 skipped
RUN_LIVE_TESTS=1 .venv/Scripts/python.exe -m pytest tests/ -q            # +2 network tests
```

## Known limitations

* Daily bars only; minute bars and corporate-action handling are not implemented.
* Backtest fills market orders at next-bar open + slippage; no limit-order book simulation, no halts/ST/limit-up rejections.
* Universe is the current index membership — mild survivorship bias.
* QMT requires CITIC entitlement (~500K CNY); easytrader depends on the THS GUI being present and stable on Windows.
* Three reference strategies only; users add more via `BaseStrategy`.

## Roadmap

* Walk-forward driver in CI for the recommended config; alarm if OOS Sharpe drops below threshold.
* Multi-factor selection (low-valuation × quality × momentum) via the same engine.
* Risk pre-trade layer: per-symbol cap, daily turnover cap, daily-loss kill switch.
* Scheduled live runner (Windows task scheduler / cron) example.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Issues and PRs welcome.

## License

[MIT](LICENSE).
