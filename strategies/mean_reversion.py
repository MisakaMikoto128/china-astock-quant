from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pandas as pd

from strategies._indicators import bollinger, rsi, sma
from strategies.base import BaseStrategy

if TYPE_CHECKING:
    from backtest.engine import Order, StrategyContext

logger = logging.getLogger(__name__)


class MeanReversionStrategy(BaseStrategy):
    def __init__(self, **params: Any) -> None:
        defaults: dict[str, Any] = {
            "rsi_window": 14,
            "rsi_oversold": 30.0,
            "rsi_overbought": 70.0,
            "bb_window": 20,
            "bb_mult": 2.0,
            "exit_at_midline": True,
            "time_stop_days": 10,
            "max_positions": 8,
            "position_pct": 0.10,
        }
        defaults.update(params)
        super().__init__(**defaults)
        self.rsi_window: int = int(self.params["rsi_window"])
        self.rsi_oversold: float = float(self.params["rsi_oversold"])
        self.rsi_overbought: float = float(self.params["rsi_overbought"])
        self.bb_window: int = int(self.params["bb_window"])
        self.bb_mult: float = float(self.params["bb_mult"])
        self.exit_at_midline: bool = bool(self.params["exit_at_midline"])
        self.time_stop_days: int = int(self.params["time_stop_days"])
        self.max_positions: int = int(self.params["max_positions"])
        self.position_pct: float = float(self.params["position_pct"])
        # Per-symbol bar count since entry; used for time-stop exits
        self.hold_days: dict[str, int] = {}

        if not (0.0 < self.position_pct <= 0.30):
            raise ValueError("position_pct must be in (0, 0.30]")

    def initialize(self, ctx: "StrategyContext") -> None:
        logger.info(
            "MeanReversionStrategy initialized: rsi=%d/%g bb=%d/%.2f time_stop=%d"
            " max_positions=%d position_pct=%.2f universe=%d",
            self.rsi_window,
            self.rsi_oversold,
            self.bb_window,
            self.bb_mult,
            self.time_stop_days,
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

        holdings = sum(1 for s in ctx.universe if ctx.position(s) > 0)
        # Increment holding-days for any open position
        for sym in list(self.hold_days.keys()):
            if ctx.position(sym) > 0:
                self.hold_days[sym] += 1
            else:
                self.hold_days.pop(sym, None)

        lookback = max(self.bb_window + 5, self.rsi_window * 4)

        for symbol in ctx.universe:
            if symbol not in prices:
                continue
            hist = ctx.history(symbol, lookback)
            if len(hist) < max(self.bb_window, self.rsi_window) + 2:
                continue
            close = hist["close"]
            rsi_series = rsi(close, self.rsi_window)
            lower, mid, _upper = bollinger(close, self.bb_window, self.bb_mult)
            rsi_now = float(rsi_series.iloc[-1])
            lower_now = float(lower.iloc[-1])
            mid_now = float(mid.iloc[-1])
            close_now = float(close.iloc[-1])
            if any(pd.isna(v) for v in (rsi_now, lower_now, mid_now)):
                continue

            cur_pos = ctx.position(symbol)
            price = prices[symbol]

            if cur_pos > 0:
                exit_signal = False
                if self.exit_at_midline and close_now >= mid_now:
                    exit_signal = True
                if rsi_now > self.rsi_overbought:
                    exit_signal = True
                held = self.hold_days.get(symbol, 0)
                if held >= self.time_stop_days:
                    exit_signal = True
                if exit_signal:
                    orders.append(
                        Order(symbol=symbol, side="sell", quantity=cur_pos, order_type="market")
                    )
                    self.hold_days.pop(symbol, None)
            else:
                if rsi_now < self.rsi_oversold and close_now < lower_now:
                    if holdings >= self.max_positions:
                        continue
                    target_notional = equity * self.position_pct
                    if price <= 0:
                        continue
                    raw_qty = int(target_notional / price)
                    qty = (raw_qty // 100) * 100
                    affordable = int((cash * 0.99) / price)
                    affordable = (affordable // 100) * 100
                    qty = min(qty, affordable)
                    if qty >= 100:
                        orders.append(
                            Order(symbol=symbol, side="buy", quantity=qty, order_type="market")
                        )
                        # Set to 0 so the next bar's increment yields 1
                        self.hold_days[symbol] = 0
                        holdings += 1
                        cash -= qty * price

        return orders
