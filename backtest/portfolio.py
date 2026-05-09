from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]

logger = logging.getLogger(__name__)


@dataclass
class Position:
    quantity: int = 0
    avg_cost: float = 0.0
    t_plus_1_locked: int = 0


@dataclass
class Portfolio:
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)

    def _get_or_create(self, symbol: str) -> Position:
        if symbol not in self.positions:
            self.positions[symbol] = Position()
        return self.positions[symbol]

    def buy(self, symbol: str, qty: int, price: float, fees: float) -> None:
        if qty <= 0:
            raise ValueError("buy qty must be positive")
        cost = qty * price + fees
        if cost > self.cash + 1e-9:
            raise ValueError(
                f"insufficient cash for buy {symbol} qty={qty} price={price} fees={fees} cash={self.cash}"
            )
        pos = self._get_or_create(symbol)
        prior_qty = pos.quantity
        prior_cost_total = pos.avg_cost * prior_qty
        new_qty = prior_qty + qty
        new_cost_total = prior_cost_total + qty * price + fees
        pos.quantity = new_qty
        pos.avg_cost = new_cost_total / new_qty if new_qty > 0 else 0.0
        pos.t_plus_1_locked += qty
        self.cash -= cost

    def sell(self, symbol: str, qty: int, price: float, fees: float) -> float:
        if qty <= 0:
            raise ValueError("sell qty must be positive")
        if symbol not in self.positions:
            raise ValueError(f"no position for {symbol}")
        pos = self.positions[symbol]
        available = pos.quantity - pos.t_plus_1_locked
        if qty > available:
            raise ValueError(
                f"cannot sell {qty} of {symbol}; available={available} (locked={pos.t_plus_1_locked})"
            )
        proceeds = qty * price - fees
        pos.quantity -= qty
        if pos.quantity == 0:
            pos.avg_cost = 0.0
        self.cash += proceeds
        return proceeds

    def available_to_sell(self, symbol: str) -> int:
        if symbol not in self.positions:
            return 0
        pos = self.positions[symbol]
        return max(pos.quantity - pos.t_plus_1_locked, 0)

    def release_t_plus_1(self) -> None:
        for pos in self.positions.values():
            pos.t_plus_1_locked = 0

    def mark_to_market(self, prices: dict[str, float]) -> float:
        equity = self.cash
        for symbol, pos in self.positions.items():
            if pos.quantity == 0:
                continue
            price = prices.get(symbol)
            if price is None:
                price = pos.avg_cost
            equity += pos.quantity * price
        return equity
