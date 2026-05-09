from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

logger = logging.getLogger(__name__)

OrderSide = Literal["buy", "sell"]
OrderType = Literal["market", "limit"]


@dataclass
class BrokerOrder:
    symbol: str
    side: OrderSide
    quantity: int
    order_type: OrderType = "market"
    limit_price: float | None = None
    client_order_id: str | None = None


@dataclass
class BrokerPosition:
    symbol: str
    quantity: int
    available: int
    avg_cost: float
    market_price: float


@dataclass
class AccountSnapshot:
    cash_available: float
    total_assets: float
    market_value: float
    positions: list[BrokerPosition] = field(default_factory=list)


class BaseBroker(ABC):
    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def submit_order(self, order: BrokerOrder) -> str: ...

    @abstractmethod
    def cancel_order(self, broker_order_id: str) -> bool: ...

    @abstractmethod
    def query_orders(self, status: str | None = None) -> list[dict]: ...

    @abstractmethod
    def query_positions(self) -> list[BrokerPosition]: ...

    @abstractmethod
    def query_account(self) -> AccountSnapshot: ...


def normalize_symbol_for_xtquant(symbol: str) -> str:
    # Rule:
    #   Shanghai (.SH): codes starting with 6 (sh main board, e.g. 600xxx, 601xxx, 603xxx, 605xxx),
    #                   688xxx (sci-tech innovation), 11xxxx (SH convertible bonds),
    #                   5xxxxx (SH ETF), 9xxxxx (SH B-share).
    #   Shenzhen (.SZ): everything else with 0/1/2/3 prefix incl. 000/001/002/003 main, 30x ChiNext,
    #                   12xxxx (SZ convertible bonds), 15xxxx/16xxxx (SZ ETF/LOF), 2xxxxx (SZ B-share).
    s = symbol.strip().upper()
    if "." in s:
        return s
    if not s.isdigit() or len(s) != 6:
        raise ValueError(f"invalid A-share symbol: {symbol}")
    if s.startswith(("60", "68", "11", "51", "52", "56", "58", "9")):
        return f"{s}.SH"
    return f"{s}.SZ"
