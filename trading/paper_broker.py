from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from trading.base_broker import (
    AccountSnapshot,
    BaseBroker,
    BrokerOrder,
    BrokerPosition,
)

logger = logging.getLogger(__name__)

PriceFeed = Callable[[str], float]

# Minimal A-share fee model (re-implemented locally; do NOT depend on backtest module).
# Commission: 0.025% per side, min 5 yuan. Stamp duty: 0.05% on sell only.
# Transfer fee (SH only): 0.001% on both sides. Kept simple — no exchange-by-exchange split.
_COMMISSION_RATE = 0.00025
_COMMISSION_MIN = 5.0
_STAMP_DUTY_RATE = 0.0005
_TRANSFER_FEE_RATE = 0.00001
_LOT_SIZE = 100


def _calc_fees(symbol: str, side: str, price: float, qty: int) -> float:
    notional = price * qty
    commission = max(notional * _COMMISSION_RATE, _COMMISSION_MIN)
    stamp = notional * _STAMP_DUTY_RATE if side == "sell" else 0.0
    transfer = notional * _TRANSFER_FEE_RATE if symbol.startswith(("6", "5", "11", "9")) else 0.0
    return commission + stamp + transfer


@dataclass
class _PaperPos:
    symbol: str
    quantity: int = 0
    avg_cost: float = 0.0
    locked_today: dict[date, int] = field(default_factory=dict)

    def available(self, today: date) -> int:
        locked = sum(q for d, q in self.locked_today.items() if d >= today)
        return max(0, self.quantity - locked)


class PaperBroker(BaseBroker):
    def __init__(self, initial_cash: float, price_feed: PriceFeed | None = None) -> None:
        self._initial_cash = float(initial_cash)
        self._cash = float(initial_cash)
        self._latest_prices: dict[str, float] = {}
        if price_feed is None:
            price_feed = lambda s: float(self._latest_prices.get(s, 0.0))
        self._price_feed = price_feed
        self._positions: dict[str, _PaperPos] = defaultdict(lambda: _PaperPos(symbol=""))
        self._orders: dict[str, dict] = {}
        self._connected = False

    def update_price(self, symbol: str, price: float) -> None:
        self._latest_prices[symbol] = float(price)

    def connect(self) -> None:
        self._connected = True
        logger.info("PaperBroker connected, cash=%.2f", self._cash)

    def disconnect(self) -> None:
        self._connected = False
        logger.info("PaperBroker disconnected")

    def _ensure_connected(self) -> None:
        if not self._connected:
            raise RuntimeError("broker not connected; call connect() first")

    def _today(self) -> date:
        return date.today()

    def _resolve_price(self, order: BrokerOrder) -> float:
        if order.order_type == "limit" and order.limit_price is not None:
            return float(order.limit_price)
        return float(self._price_feed(order.symbol))

    def submit_order(self, order: BrokerOrder) -> str:
        self._ensure_connected()
        if order.quantity <= 0 or order.quantity % _LOT_SIZE != 0:
            raise ValueError(f"quantity must be positive multiple of {_LOT_SIZE}")
        price = self._resolve_price(order)
        if price <= 0:
            raise ValueError(f"invalid price feed value for {order.symbol}: {price}")

        oid = order.client_order_id or f"paper-{uuid.uuid4().hex[:12]}"
        record = {
            "broker_order_id": oid,
            "symbol": order.symbol,
            "side": order.side,
            "quantity": order.quantity,
            "order_type": order.order_type,
            "limit_price": order.limit_price,
            "filled_price": None,
            "status": "submitted",
            "ts": time.time(),
        }
        self._orders[oid] = record

        pos = self._positions.get(order.symbol) or _PaperPos(symbol=order.symbol)
        self._positions[order.symbol] = pos

        fees = _calc_fees(order.symbol, order.side, price, order.quantity)
        if order.side == "buy":
            cost = price * order.quantity + fees
            if cost > self._cash:
                record["status"] = "rejected"
                record["reason"] = "insufficient_cash"
                logger.warning("paper order %s rejected: insufficient cash", oid)
                return oid
            self._cash -= cost
            new_qty = pos.quantity + order.quantity
            pos.avg_cost = (pos.avg_cost * pos.quantity + price * order.quantity) / new_qty if new_qty else 0.0
            pos.quantity = new_qty
            pos.locked_today[self._today()] = pos.locked_today.get(self._today(), 0) + order.quantity
        else:
            avail = pos.available(self._today())
            if order.quantity > avail:
                record["status"] = "rejected"
                record["reason"] = "insufficient_available"
                logger.warning("paper order %s rejected: only %d available", oid, avail)
                return oid
            proceeds = price * order.quantity - fees
            self._cash += proceeds
            pos.quantity -= order.quantity
            if pos.quantity == 0:
                pos.avg_cost = 0.0

        record["filled_price"] = price
        record["status"] = "filled"
        record["fees"] = fees
        logger.info(
            "paper order filled: %s %s %d @ %.4f fees=%.2f",
            order.side, order.symbol, order.quantity, price, fees,
        )
        return oid

    def cancel_order(self, broker_order_id: str) -> bool:
        self._ensure_connected()
        rec = self._orders.get(broker_order_id)
        if rec is None:
            return False
        if rec["status"] in ("filled", "cancelled", "rejected"):
            return False
        rec["status"] = "cancelled"
        return True

    def query_orders(self, status: str | None = None) -> list[dict]:
        self._ensure_connected()
        items = list(self._orders.values())
        if status is not None:
            items = [o for o in items if o["status"] == status]
        return items

    def query_positions(self) -> list[BrokerPosition]:
        self._ensure_connected()
        today = self._today()
        out: list[BrokerPosition] = []
        for sym, pos in self._positions.items():
            if pos.quantity <= 0:
                continue
            try:
                mp = float(self._price_feed(sym))
            except Exception:
                mp = pos.avg_cost
            out.append(BrokerPosition(
                symbol=sym,
                quantity=pos.quantity,
                available=pos.available(today),
                avg_cost=pos.avg_cost,
                market_price=mp,
            ))
        return out

    def query_account(self) -> AccountSnapshot:
        self._ensure_connected()
        positions = self.query_positions()
        market_value = sum(p.quantity * p.market_price for p in positions)
        return AccountSnapshot(
            cash_available=self._cash,
            total_assets=self._cash + market_value,
            market_value=market_value,
            positions=positions,
        )
