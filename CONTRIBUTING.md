# Contributing

> 中文：本项目欢迎任何形式的贡献。报 bug、提 PR、写新策略、补文档都欢迎。

## Quick start for contributors

1. Fork & clone.
2. `python -m venv .venv && .venv/Scripts/python.exe -m pip install -r requirements.txt matplotlib seaborn`
3. `.venv/Scripts/python.exe -m pytest tests/ -q` — should print `63 passed, 2 skipped`.
4. Make your change on a feature branch (`git checkout -b feat/your-thing`).
5. Add or update tests. Keep `pytest -q` green.
6. Open a PR against `main` describing what changed and why.

## What we'd love help with

* **New strategies** — implement `BaseStrategy` in `strategies/`, add a row to the candidate list in `scripts/strategy_search.py`, ship a unit test.
* **New brokers** — implement `BaseBroker` in `trading/`, register in `trading/factory.py`, smoke-test against `PaperBroker`'s contract.
* **Robustness** — corporate-action handling (split / dividend), ST / halt / limit-up rejections, minute-bar engine.
* **Walk-forward CI** — turn `backtest/walk_forward.py` into a scheduled job that emits an OOS report.

## Coding conventions

* Python 3.11+. Type hints throughout.
* No multi-line docstrings. One-line comments only when the *why* is non-obvious.
* `logging`, never `print` (CLI scripts may print a one-line summary).
* Paths via `pathlib.Path`, resolved from `Path(__file__).resolve().parents[1]`.
* No new dependencies without a clear justification in the PR description. AKShare/baostock/backtrader/pandas are the baseline; matplotlib/seaborn for charts; everything else needs a reason.

## Test policy

* New code paths should come with at least one pytest test.
* Network-dependent tests must be gated by `RUN_LIVE_TESTS=1` (see `tests/test_akshare_fetcher.py` for the pattern).
* Backtest correctness tests should use synthetic data with hand-computable expected values, not real market data.

## Issue triage

* **Bug**: include the exact command run, the full traceback, and `python --version` + `pip freeze` of `.venv`.
* **Strategy idea**: explain the hypothesis and how it would be parametrised. We prefer ideas that come with a sketch of how to falsify them on existing data.
* **Broker integration request**: confirm whether the broker has any official API or only GUI/SDK access, and whether you're willing to test the integration on a real account.

## Risk reminder

This is a research tool. Don't rely on backtest numbers without out-of-sample verification, and don't run live without first running `PaperBroker` for several weeks. The repository will not accept PRs that materially loosen the realism of the backtest engine (T+1, lots, fees, slippage) without a paired flag and rationale.
