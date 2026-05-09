from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pandas as pd

from strategies.base import BaseStrategy

if TYPE_CHECKING:
    from backtest.engine import Order, StrategyContext

logger = logging.getLogger(__name__)


class MomentumRotationStrategy(BaseStrategy):
    def __init__(self, **params: Any) -> None:
        defaults: dict[str, Any] = {
            "lookback": 60,
            "top_k": 5,
            "rebalance_days": 20,
            "position_pct": 0.18,
        }
        defaults.update(params)
        super().__init__(**defaults)
        self.lookback: int = int(self.params["lookback"])
        self.top_k: int = int(self.params["top_k"])
        self.rebalance_days: int = int(self.params["rebalance_days"])
        self.position_pct: float = float(self.params["position_pct"])
        # Bar counter so we can rebalance every N bars
        self._bar_count: int = 0

        if not (0.0 < self.position_pct <= 0.30):
            raise ValueError("position_pct must be in (0, 0.30]")
        if self.top_k <= 0:
            raise ValueError("top_k must be positive")
        if self.rebalance_days <= 0:
            raise ValueError("rebalance_days must be positive")

    def initialize(self, ctx: "StrategyContext") -> None:
        logger.info(
            "MomentumRotationStrategy initialized: lookback=%d top_k=%d rebalance_days=%d"
            " position_pct=%.2f universe=%d",
            self.lookback,
            self.top_k,
            self.rebalance_days,
            self.position_pct,
            len(ctx.universe),
        )

    def _compute_returns(
        self, ctx: "StrategyContext", prices: dict[str, float]
    ) -> dict[str, float]:
        rets: dict[str, float] = {}
        for symbol in ctx.universe:
            if symbol not in prices:
                continue
            hist = ctx.history(symbol, self.lookback + 1)
            if len(hist) < self.lookback + 1:
                continue
            close = hist["close"]
            start = float(close.iloc[0])
            end = float(close.iloc[-1])
            if start <= 0:
                continue
            rets[symbol] = (end / start) - 1.0
        return rets

    def on_bar(self, date: pd.Timestamp, ctx: "StrategyContext") -> list["Order"]:
        from backtest.engine import Order

        self._bar_count += 1
        # Only act on rebalance bars; first valid rebalance is once we have lookback history
        if (self._bar_count - 1) % self.rebalance_days != 0:
            return []

        prices = ctx.today_prices()
        rets = self._compute_returns(ctx, prices)
        if not rets:
            return []

        ranked = sorted(rets.items(), key=lambda kv: kv[1], reverse=True)
        target_set = {sym for sym, _ in ranked[: self.top_k]}

        orders: list[Order] = []

        # First: sell anything not in target. This frees cash for buys (T+1 means
        # cash hits next bar; queueing both is still fine since the engine processes
        # them on the next bar in submission order).
        current_holdings = [s for s in ctx.universe if ctx.position(s) > 0]
        sells_freed_cash = 0.0
        for symbol in current_holdings:
            if symbol not in target_set:
                qty = ctx.position(symbol)
                if qty > 0:
                    orders.append(
                        Order(symbol=symbol, side="sell", quantity=qty, order_type="market")
                    )
                    sells_freed_cash += qty * prices.get(symbol, 0.0)

        # Buy newcomers (not currently held). Use current equity as the sizing base
        equity = ctx.equity
        # Approximate cash budget: current cash + cash that today's sells will free.
        # Use this conservatively to avoid over-ordering on the same rebalance bar.
        cash_budget = ctx.cash + sells_freed_cash * 0.99
        for symbol in target_set:
            if ctx.position(symbol) > 0:
                continue
            price = prices.get(symbol)
            if price is None or price <= 0:
                continue
            target_notional = equity * self.position_pct
            raw_qty = int(target_notional / price)
            qty = (raw_qty // 100) * 100
            affordable = int((cash_budget * 0.99) / price)
            affordable = (affordable // 100) * 100
            qty = min(qty, affordable)
            if qty >= 100:
                orders.append(
                    Order(symbol=symbol, side="buy", quantity=qty, order_type="market")
                )
                cash_budget -= qty * price

        return orders
