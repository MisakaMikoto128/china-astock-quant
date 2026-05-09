from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd

from trading.base_broker import BrokerOrder
from trading.paper_broker import PaperBroker

if TYPE_CHECKING:
    from backtest.engine import Order
    from strategies.base import BaseStrategy

logger = logging.getLogger(__name__)


def order_to_broker_order(order: "Order") -> BrokerOrder:
    order_type = getattr(order, "order_type", "market") or "market"
    return BrokerOrder(
        symbol=order.symbol,
        side=order.side,
        quantity=int(order.quantity),
        order_type=order_type,
        limit_price=getattr(order, "limit_price", None),
    )


@dataclass
class _StepResult:
    date: pd.Timestamp
    equity: float
    cash: float
    positions_count: int
    orders_submitted: int
    orders_filled: int


class _RunnerContext:
    def __init__(
        self,
        runner: "PaperRunner",
        bar_date: pd.Timestamp,
    ) -> None:
        self._runner = runner
        self._bar_date = bar_date

    @property
    def universe(self) -> list[str]:
        return list(self._runner.universe)

    @property
    def current_date(self) -> pd.Timestamp:
        return self._bar_date

    @property
    def cash(self) -> float:
        return self._runner.broker.query_account().cash_available

    @property
    def equity(self) -> float:
        return self._runner.broker.query_account().total_assets

    def position(self, symbol: str) -> int:
        for p in self._runner.broker.query_positions():
            if p.symbol == symbol:
                return int(p.quantity)
        return 0

    def history(self, symbol: str, lookback: int) -> pd.DataFrame:
        df = self._runner.history.get(symbol)
        if df is None or df.empty:
            return pd.DataFrame()
        upto = df.loc[df.index <= self._bar_date]
        if upto.empty:
            return upto
        n = min(lookback, len(upto))
        return upto.iloc[-n:].copy()

    def today_prices(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for sym in self._runner.universe:
            df = self._runner.history.get(sym)
            if df is None or df.empty:
                continue
            if self._bar_date in df.index:
                out[sym] = float(df.at[self._bar_date, "close"])
        return out


class PaperRunner:
    def __init__(
        self,
        strategy: "BaseStrategy",
        broker: PaperBroker,
        universe: list[str],
        history: dict[str, pd.DataFrame],
        lookback_bars: int = 120,
    ) -> None:
        self.strategy = strategy
        self.broker = broker
        self.universe = list(universe)
        self.history: dict[str, pd.DataFrame] = {}
        for sym, df in history.items():
            if df is None or df.empty:
                continue
            d = df.copy()
            d.index = pd.DatetimeIndex(d.index)
            d = d.sort_index()
            self.history[sym] = d
        self.lookback_bars = int(lookback_bars)
        self._snapshots: list[_StepResult] = []
        self._initialized = False
        self._total_orders_submitted = 0
        self._total_orders_filled = 0

    def _ensure_strategy_initialized(self, ctx: _RunnerContext) -> None:
        if self._initialized:
            return
        try:
            self.strategy.initialize(ctx)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("strategy initialize failed: %s", exc)
        self._initialized = True

    def _push_prices(self, bar_date: pd.Timestamp) -> dict[str, float]:
        prices: dict[str, float] = {}
        for sym in self.universe:
            df = self.history.get(sym)
            if df is None or df.empty:
                continue
            if bar_date in df.index:
                close = float(df.at[bar_date, "close"])
                self.broker.update_price(sym, close)
                prices[sym] = close
        return prices

    def step(self, bar_date: pd.Timestamp) -> _StepResult:
        bar_date = pd.Timestamp(bar_date)
        if not self.broker._connected:  # type: ignore[attr-defined]
            self.broker.connect()

        self._push_prices(bar_date)
        ctx = _RunnerContext(self, bar_date)
        self._ensure_strategy_initialized(ctx)

        orders = self.strategy.on_bar(bar_date, ctx) or []
        submitted = 0
        filled = 0
        for od in orders:
            try:
                broker_order = order_to_broker_order(od)
                oid = self.broker.submit_order(broker_order)
                submitted += 1
                rec = self.broker.query_orders().__iter__()
                for r in self.broker.query_orders():
                    if r.get("broker_order_id") == oid and r.get("status") == "filled":
                        filled += 1
                        break
            except Exception as exc:
                logger.warning("submit_order failed for %s: %s", getattr(od, "symbol", "?"), exc)

        self._total_orders_submitted += submitted
        self._total_orders_filled += filled

        account = self.broker.query_account()
        positions = self.broker.query_positions()
        result = _StepResult(
            date=bar_date,
            equity=float(account.total_assets),
            cash=float(account.cash_available),
            positions_count=len(positions),
            orders_submitted=submitted,
            orders_filled=filled,
        )
        self._snapshots.append(result)
        return result

    def run(
        self,
        start_date: str | pd.Timestamp,
        end_date: str | pd.Timestamp,
    ) -> pd.DataFrame:
        start = pd.Timestamp(start_date)
        end = pd.Timestamp(end_date)
        all_dates: set[pd.Timestamp] = set()
        for df in self.history.values():
            all_dates.update(df.index.tolist())
        dates = sorted(d for d in all_dates if start <= d <= end)
        for d in dates:
            self.step(d)
        return self.frame()

    def frame(self) -> pd.DataFrame:
        rows = [
            {
                "date": s.date,
                "equity": s.equity,
                "cash": s.cash,
                "positions_count": s.positions_count,
                "orders_submitted": s.orders_submitted,
                "orders_filled": s.orders_filled,
            }
            for s in self._snapshots
        ]
        return pd.DataFrame(
            rows,
            columns=["date", "equity", "cash", "positions_count", "orders_submitted", "orders_filled"],
        )
