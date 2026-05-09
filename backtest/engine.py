from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.portfolio import Portfolio  # noqa: E402

if TYPE_CHECKING:
    from strategies.base import BaseStrategy

logger = logging.getLogger(__name__)


@dataclass
class BacktestConfig:
    initial_cash: float
    commission_rate: float = 2.5e-4
    commission_min: float = 5.0
    stamp_duty: float = 1e-3
    transfer_fee: float = 2e-5
    slippage_bps: float = 5.0
    allow_t_plus_1: bool = True
    lot_size: int = 100


@dataclass
class Order:
    symbol: str
    side: str
    quantity: int
    order_type: str = "market"
    limit_price: Optional[float] = None


@dataclass
class Trade:
    date: pd.Timestamp
    symbol: str
    side: str
    quantity: int
    price: float
    fees: float
    cash_after: float


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    trades: pd.DataFrame
    positions_history: pd.DataFrame
    cash_history: pd.Series
    final_equity: float


def _is_sh_symbol(symbol: str) -> bool:
    digits = "".join(ch for ch in symbol if ch.isdigit())
    return digits.startswith("6")


def _round_lot(qty: int, lot_size: int) -> int:
    if qty <= 0:
        return 0
    return (qty // lot_size) * lot_size


def compute_fees(
    config: BacktestConfig,
    symbol: str,
    side: str,
    quantity: int,
    price: float,
) -> float:
    notional = quantity * price
    commission = max(notional * config.commission_rate, config.commission_min)
    stamp = notional * config.stamp_duty if side == "sell" else 0.0
    transfer = notional * config.transfer_fee if _is_sh_symbol(symbol) else 0.0
    return commission + stamp + transfer


class StrategyContext:
    def __init__(self, engine: "BacktestEngine") -> None:
        self._engine = engine

    @property
    def universe(self) -> list[str]:
        return list(self._engine.data.keys())

    @property
    def config(self) -> BacktestConfig:
        return self._engine.config

    @property
    def cash(self) -> float:
        return self._engine.portfolio.cash

    @property
    def equity(self) -> float:
        return self._engine.portfolio.mark_to_market(self._engine._current_prices())

    @property
    def current_date(self) -> pd.Timestamp:
        return self._engine._current_date

    def position(self, symbol: str) -> int:
        if symbol not in self._engine.portfolio.positions:
            return 0
        return self._engine.portfolio.positions[symbol].quantity

    def history(self, symbol: str, lookback: int) -> pd.DataFrame:
        df = self._engine.data.get(symbol)
        if df is None:
            return pd.DataFrame()
        idx = self._engine._current_index
        start = max(0, idx - lookback + 1)
        return df.iloc[start : idx + 1].copy()

    def today_prices(self) -> dict[str, float]:
        return self._engine._current_prices()


class BacktestEngine:
    def __init__(
        self,
        config: BacktestConfig,
        strategy: "BaseStrategy",
        data: dict[str, pd.DataFrame],
    ) -> None:
        if not data:
            raise ValueError("data must contain at least one symbol")
        self.config = config
        self.strategy = strategy
        self.data: dict[str, pd.DataFrame] = {}
        for sym, df in data.items():
            if df is None or df.empty:
                raise ValueError(f"empty dataframe for {sym}")
            required = {"open", "high", "low", "close", "volume"}
            missing = required - set(df.columns)
            if missing:
                raise ValueError(f"data[{sym}] missing columns: {missing}")
            df_sorted = df.copy()
            df_sorted.index = pd.DatetimeIndex(df_sorted.index)
            df_sorted = df_sorted.sort_index()
            self.data[sym] = df_sorted

        all_dates: set[pd.Timestamp] = set()
        for df in self.data.values():
            all_dates.update(df.index.tolist())
        self.dates: list[pd.Timestamp] = sorted(all_dates)

        self.portfolio = Portfolio(cash=config.initial_cash)
        self._pending_orders: list[Order] = []
        self._current_date: pd.Timestamp = self.dates[0]
        self._current_index: int = 0
        self._trades: list[Trade] = []
        self._equity_history: dict[pd.Timestamp, float] = {}
        self._cash_history: dict[pd.Timestamp, float] = {}
        self._positions_rows: list[dict] = []

    def _current_prices(self) -> dict[str, float]:
        prices: dict[str, float] = {}
        date = self._current_date
        for sym, df in self.data.items():
            if date in df.index:
                prices[sym] = float(df.at[date, "close"])
        return prices

    def _bar_for(self, symbol: str, date: pd.Timestamp) -> Optional[pd.Series]:
        df = self.data.get(symbol)
        if df is None or date not in df.index:
            return None
        return df.loc[date]

    def _execute_market_order(
        self, order: Order, date: pd.Timestamp
    ) -> Optional[Trade]:
        bar = self._bar_for(order.symbol, date)
        if bar is None:
            logger.warning("skip market order; no bar for %s on %s", order.symbol, date)
            return None
        open_price = float(bar["open"])
        slip = self.config.slippage_bps / 10_000.0
        if order.side == "buy":
            fill_price = open_price * (1.0 + slip)
        else:
            fill_price = open_price * (1.0 - slip)
        return self._fill(order, date, fill_price)

    def _execute_limit_order(
        self, order: Order, date: pd.Timestamp
    ) -> Optional[Trade]:
        bar = self._bar_for(order.symbol, date)
        if bar is None:
            return None
        if order.limit_price is None:
            logger.warning("limit order missing limit_price")
            return None
        low = float(bar["low"])
        high = float(bar["high"])
        open_price = float(bar["open"])
        if order.side == "buy":
            if low <= order.limit_price:
                fill_price = min(order.limit_price, open_price)
                return self._fill(order, date, fill_price)
            return None
        else:
            if high >= order.limit_price:
                fill_price = max(order.limit_price, open_price)
                return self._fill(order, date, fill_price)
            return None

    def _fill(self, order: Order, date: pd.Timestamp, price: float) -> Optional[Trade]:
        qty = _round_lot(order.quantity, self.config.lot_size)
        if qty <= 0:
            logger.warning("rejected order with zero lot-rounded qty: %s", order)
            return None

        if order.side == "buy":
            fees = compute_fees(self.config, order.symbol, "buy", qty, price)
            cost = qty * price + fees
            if cost > self.portfolio.cash + 1e-9:
                affordable_qty = int((self.portfolio.cash * 0.999) / price)
                affordable_qty = _round_lot(affordable_qty, self.config.lot_size)
                while affordable_qty > 0:
                    test_fees = compute_fees(
                        self.config, order.symbol, "buy", affordable_qty, price
                    )
                    if affordable_qty * price + test_fees <= self.portfolio.cash + 1e-9:
                        break
                    affordable_qty -= self.config.lot_size
                if affordable_qty <= 0:
                    logger.warning(
                        "rejected buy %s qty=%s price=%s cash=%s (insufficient)",
                        order.symbol,
                        qty,
                        price,
                        self.portfolio.cash,
                    )
                    return None
                qty = affordable_qty
                fees = compute_fees(self.config, order.symbol, "buy", qty, price)
            self.portfolio.buy(order.symbol, qty, price, fees)
            return Trade(
                date=date,
                symbol=order.symbol,
                side="buy",
                quantity=qty,
                price=price,
                fees=fees,
                cash_after=self.portfolio.cash,
            )
        elif order.side == "sell":
            available = self.portfolio.available_to_sell(order.symbol)
            if available <= 0:
                logger.warning(
                    "rejected sell %s qty=%s; nothing available (T+1?)",
                    order.symbol,
                    qty,
                )
                return None
            sell_qty = min(qty, available)
            sell_qty = _round_lot(sell_qty, self.config.lot_size)
            if sell_qty <= 0:
                return None
            fees = compute_fees(self.config, order.symbol, "sell", sell_qty, price)
            self.portfolio.sell(order.symbol, sell_qty, price, fees)
            return Trade(
                date=date,
                symbol=order.symbol,
                side="sell",
                quantity=sell_qty,
                price=price,
                fees=fees,
                cash_after=self.portfolio.cash,
            )
        else:
            logger.warning("unknown side: %s", order.side)
            return None

    def _record_state(self, date: pd.Timestamp) -> None:
        prices = self._current_prices()
        equity = self.portfolio.mark_to_market(prices)
        self._equity_history[date] = equity
        self._cash_history[date] = self.portfolio.cash
        row = {"date": date, "cash": self.portfolio.cash, "equity": equity}
        for sym, pos in self.portfolio.positions.items():
            row[f"qty_{sym}"] = pos.quantity
        self._positions_rows.append(row)

    def run(self) -> BacktestResult:
        ctx = StrategyContext(self)
        self.strategy.initialize(ctx)

        for i, date in enumerate(self.dates):
            self._current_date = date
            self._current_index = i

            if self.config.allow_t_plus_1:
                self.portfolio.release_t_plus_1()

            if self._pending_orders:
                executed: list[Trade] = []
                for order in self._pending_orders:
                    if order.order_type == "market":
                        trade = self._execute_market_order(order, date)
                    elif order.order_type == "limit":
                        trade = self._execute_limit_order(order, date)
                    else:
                        logger.warning("unknown order_type: %s", order.order_type)
                        trade = None
                    if trade is not None:
                        executed.append(trade)
                self._trades.extend(executed)
                self._pending_orders = []

            new_orders = self.strategy.on_bar(date, ctx)
            if new_orders:
                for od in new_orders:
                    if od.side not in ("buy", "sell"):
                        logger.warning("invalid order side: %s", od.side)
                        continue
                    if od.order_type not in ("market", "limit"):
                        logger.warning("invalid order_type: %s", od.order_type)
                        continue
                    rounded_qty = _round_lot(int(od.quantity), self.config.lot_size)
                    if rounded_qty <= 0:
                        logger.warning(
                            "order qty %s rounds to 0 lots; rejected", od.quantity
                        )
                        continue
                    od.quantity = rounded_qty
                    self._pending_orders.append(od)

            self._record_state(date)

        equity_curve = pd.Series(self._equity_history, name="equity").sort_index()
        cash_history = pd.Series(self._cash_history, name="cash").sort_index()
        trades_df = pd.DataFrame(
            [
                {
                    "date": t.date,
                    "symbol": t.symbol,
                    "side": t.side,
                    "quantity": t.quantity,
                    "price": t.price,
                    "fees": t.fees,
                    "cash_after": t.cash_after,
                }
                for t in self._trades
            ]
        )
        positions_df = pd.DataFrame(self._positions_rows)
        if not positions_df.empty:
            positions_df = positions_df.set_index("date")
        final_equity = (
            float(equity_curve.iloc[-1]) if len(equity_curve) else self.config.initial_cash
        )
        return BacktestResult(
            equity_curve=equity_curve,
            trades=trades_df,
            positions_history=positions_df,
            cash_history=cash_history,
            final_equity=final_equity,
        )
