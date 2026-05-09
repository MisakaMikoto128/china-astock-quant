# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-05-09

Initial public release.

### Added

* Event-driven A-share backtest engine respecting T+1, 100-share lots, commission (万 2.5 / min ¥5), 0.1% sell-side stamp duty, 0.002% SH transfer fee, and configurable slippage.
* AKShare-based data fetcher with Parquet caching, plus CSI300 / CSI500 / SSE50 universe helpers.
* Three reference strategies: `DualMAStrategy` (MA cross + ATR stop), `MeanReversionStrategy` (RSI + Bollinger), `MomentumRotationStrategy` (top-K rotation).
* Pluggable broker layer: `BaseBroker` interface with `PaperBroker` (working in-memory), `QMTBroker` (xtquant), `EasyTraderBroker` (THS independent trader). All importable without optional deps.
* Grid search + walk-forward + sub-period evaluation pipelines (`scripts/strategy_search.py`, `scripts/evaluate_winners.py`, `scripts/build_comparison.py`).
* Six matplotlib visualisations (equity curves, drawdown, yearly returns, metrics heatmap, stability grid, risk/return scatter) via `scripts/visualize_results.py`.
* Paper-trading harness: `scripts/paper_replay.py` (works any time) and `scripts/paper_live.py` (live snapshot during A-share market hours, fallback to replay otherwise).
* Documentation: `docs/CITIC_TRADING.md`, `docs/BROKER_INTERFACE.md`, `docs/ARCHITECTURE.md`, `docs/QUICKSTART.md`, `docs/STRATEGY_REPORT.md`, `docs/VENV_AND_VISUALIZATION.md`.
* 63 pytest tests (2 network tests gated by `RUN_LIVE_TESTS=1`).

### Recommended configuration

`DualMAStrategy(fast=5, slow=60, atr_stop_mult=2.0)` on CSI300 top-100, 2020-2025: Sharpe 1.21–1.47, CAGR 32.8%–39.3%, MaxDD 27.1%–30.7% across capital tiers 20K / 50K / 100K CNY. Stable across years (worst single year -17%, 2025 YTD ≈ flat). See `docs/STRATEGY_REPORT.md` for the full evidence and the rationale for not picking the higher-CAGR variant.

### Known limitations

* Daily bars only — minute-bar engine pending.
* No corporate-action handling, no halt / ST / limit-up rejection in the engine.
* Universe is current index membership; mild survivorship bias.
* CITIC live trading requires either QMT entitlement (~500K CNY threshold) or easytrader on a Windows host with the THS GUI installed.
