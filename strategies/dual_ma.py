from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pandas as pd

from strategies._indicators import atr, sma
from strategies.base import BaseStrategy

if TYPE_CHECKING:
    from backtest.engine import Order, StrategyContext

logger = logging.getLogger(__name__)


class DualMAStrategy(BaseStrategy):
    def __init__(self, **params: Any) -> None:
        defaults: dict[str, Any] = {
            "fast": 10,
            "slow": 30,
            "atr_window": 14,
            "atr_stop_mult": 2.0,
            "max_positions": 10,
            "position_pct": 0.10,
        }
        defaults.update(params)
        super().__init__(**defaults)
        self.fast: int = int(self.params["fast"])
        self.slow: int = int(self.params["slow"])
        self.atr_window: int = int(self.params["atr_window"])
        self.atr_stop_mult: float = float(self.params["atr_stop_mult"])
        self.max_positions: int = int(self.params["max_positions"])
        self.position_pct: float = float(self.params["position_pct"])
        # Per-symbol entry price for ATR-stop logic
        self.entries: dict[str, float] = {}

        if self.fast >= self.slow:
            raise ValueError("fast must be strictly less than slow")
        if not (0.0 < self.position_pct <= 0.30):
            raise ValueError("position_pct must be in (0, 0.30]")

    def initialize(self, ctx: "StrategyContext") -> None:
        logger.info(
            "DualMAStrategy initialized: fast=%d slow=%d atr_window=%d stop_mult=%.2f"
            " max_positions=%d position_pct=%.2f universe=%d",
            self.fast,
            self.slow,
            self.atr_window,
            self.atr_stop_mult,
            self.max_positions,
            self.position_pct,
            len(ctx.universe),
        )

    def on_bar(self, date: pd.Timestamp, ctx: "StrategyContext") -> list["Order"]:
        from backtest.engine import Order

        orders: list[Order] = []
        prices = ctx.today_prices()
        equity = ctx.equity
        cash = ctx.cash

        # Count current holdings (long names)
        holdings = sum(1 for s in ctx.universe if ctx.position(s) > 0)

        # Need fast+1 and slow+1 to detect the cross between t-1 and t
        lookback = max(self.slow + 5, self.atr_window + 5)

        for symbol in ctx.universe:
            if symbol not in prices:
                continue
            hist = ctx.history(symbol, lookback)
            if len(hist) < self.slow + 1:
                continue
            close = hist["close"]
            fast_ma = sma(close, self.fast)
            slow_ma = sma(close, self.slow)
            f_now, f_prev = float(fast_ma.iloc[-1]), float(fast_ma.iloc[-2])
            s_now, s_prev = float(slow_ma.iloc[-1]), float(slow_ma.iloc[-2])
            if any(pd.isna(v) for v in (f_now, f_prev, s_now, s_prev)):
                continue

            golden_cross = f_prev <= s_prev and f_now > s_now
            death_cross = f_prev >= s_prev and f_now < s_now

            cur_pos = ctx.position(symbol)
            price = prices[symbol]

            if cur_pos > 0:
                # ATR stop check
                stop_hit = False
                if len(hist) >= self.atr_window + 1:
                    atr_series = atr(hist["high"], hist["low"], hist["close"], self.atr_window)
                    atr_now = float(atr_series.iloc[-1])
                    entry = self.entries.get(symbol)
                    if entry is not None and not pd.isna(atr_now):
                        if price < entry - self.atr_stop_mult * atr_now:
                            stop_hit = True
                if death_cross or stop_hit:
                    orders.append(
                        Order(symbol=symbol, side="sell", quantity=cur_pos, order_type="market")
                    )
                    self.entries.pop(symbol, None)
            else:
                if golden_cross and holdings < self.max_positions:
                    target_notional = equity * self.position_pct
                    if price <= 0:
                        continue
                    raw_qty = int(target_notional / price)
                    qty = (raw_qty // 100) * 100
                    # Cap by available cash with a small headroom for fees and slippage
                    affordable = int((cash * 0.99) / price)
                    affordable = (affordable // 100) * 100
                    qty = min(qty, affordable)
                    if qty >= 100:
                        orders.append(
                            Order(symbol=symbol, side="buy", quantity=qty, order_type="market")
                        )
                        self.entries[symbol] = price
                        holdings += 1
                        cash -= qty * price

        return orders
