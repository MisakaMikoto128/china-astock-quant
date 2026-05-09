from __future__ import annotations

import logging
import random
import time
from typing import Any

from trading.base_broker import (
    AccountSnapshot,
    BaseBroker,
    BrokerOrder,
    BrokerPosition,
    normalize_symbol_for_xtquant,
)

logger = logging.getLogger(__name__)

try:
    from xtquant import xtconstant  # type: ignore
    from xtquant.xttrader import XtQuantTrader, XtQuantTraderCallback  # type: ignore
    from xtquant.xttype import StockAccount  # type: ignore
    _XTQUANT_AVAILABLE = True
except Exception:
    _XTQUANT_AVAILABLE = False
    xtconstant = None  # type: ignore
    XtQuantTrader = None  # type: ignore
    XtQuantTraderCallback = object  # type: ignore
    StockAccount = None  # type: ignore


class _QMTCallback(XtQuantTraderCallback):  # type: ignore[misc]
    def __init__(self, broker: "QMTBroker") -> None:
        self._broker = broker

    def on_disconnected(self) -> None:
        logger.warning("QMT disconnected")
        self._broker._connected = False

    def on_stock_order(self, order: Any) -> None:
        logger.info("QMT order update: %s", getattr(order, "order_id", order))

    def on_stock_trade(self, trade: Any) -> None:
        logger.info("QMT trade: %s", getattr(trade, "traded_id", trade))

    def on_order_error(self, err: Any) -> None:
        logger.error("QMT order error: %s", err)

    def on_cancel_error(self, err: Any) -> None:
        logger.error("QMT cancel error: %s", err)


class QMTBroker(BaseBroker):
    def __init__(
        self,
        account_id: str,
        mini_qmt_path: str,
        session_id: int | None = None,
        account_type: str = "STOCK",
    ) -> None:
        self._account_id = account_id
        self._mini_qmt_path = mini_qmt_path
        self._session_id = session_id if session_id is not None else random.randint(100000, 999999)
        self._account_type = account_type
        self._trader: Any = None
        self._account: Any = None
        self._connected = False

    def connect(self) -> None:
        if not _XTQUANT_AVAILABLE:
            raise RuntimeError("xtquant not installed - see docs/CITIC_TRADING.md")
        self._trader = XtQuantTrader(self._mini_qmt_path, self._session_id)
        self._trader.register_callback(_QMTCallback(self))
        self._trader.start()
        connect_rc = self._trader.connect()
        if connect_rc != 0:
            raise RuntimeError(f"XtQuantTrader.connect failed rc={connect_rc}")
        self._account = StockAccount(self._account_id, self._account_type)
        sub_rc = self._trader.subscribe(self._account)
        if sub_rc != 0:
            raise RuntimeError(f"XtQuantTrader.subscribe failed rc={sub_rc}")
        self._connected = True
        logger.info("QMTBroker connected account=%s session=%s", self._account_id, self._session_id)

    def disconnect(self) -> None:
        if self._trader is not None:
            try:
                self._trader.stop()
            except Exception as exc:
                logger.warning("XtQuantTrader.stop raised: %s", exc)
        self._connected = False
        logger.info("QMTBroker disconnected")

    def _ensure_connected(self) -> None:
        if not self._connected:
            raise RuntimeError("QMT broker not connected; call connect() first")

    def _to_xt_order_type(self, side: str, order_type: str) -> int:
        if side == "buy":
            return xtconstant.STOCK_BUY
        return xtconstant.STOCK_SELL

    def _to_xt_price_type(self, order_type: str) -> int:
        if order_type == "limit":
            return xtconstant.FIX_PRICE
        # Market order: prefer best-five-then-cancel for both exchanges; xtquant exposes
        # MARKET_PEER_PRICE_FIRST as a reasonable cross-exchange default.
        return getattr(xtconstant, "MARKET_PEER_PRICE_FIRST", xtconstant.FIX_PRICE)

    def submit_order(self, order: BrokerOrder) -> str:
        self._ensure_connected()
        xt_symbol = normalize_symbol_for_xtquant(order.symbol)
        order_type_code = self._to_xt_order_type(order.side, order.order_type)
        price_type = self._to_xt_price_type(order.order_type)
        price = float(order.limit_price) if order.order_type == "limit" and order.limit_price is not None else 0.0
        strategy_name = "astock_quant"
        remark = order.client_order_id or f"cli-{int(time.time() * 1000)}"
        rc = self._trader.order_stock(
            self._account,
            xt_symbol,
            order_type_code,
            int(order.quantity),
            price_type,
            price,
            strategy_name,
            remark,
        )
        if rc is None or (isinstance(rc, int) and rc < 0):
            raise RuntimeError(f"order_stock failed rc={rc}")
        return str(rc)

    def cancel_order(self, broker_order_id: str) -> bool:
        self._ensure_connected()
        try:
            rc = self._trader.cancel_order_stock(self._account, int(broker_order_id))
        except Exception as exc:
            logger.error("cancel_order_stock raised: %s", exc)
            return False
        return rc == 0

    def query_orders(self, status: str | None = None) -> list[dict]:
        self._ensure_connected()
        raw = self._trader.query_stock_orders(self._account) or []
        out: list[dict] = []
        for o in raw:
            item = {
                "broker_order_id": str(getattr(o, "order_id", "")),
                "symbol": getattr(o, "stock_code", ""),
                "side": "buy" if getattr(o, "order_type", None) == getattr(xtconstant, "STOCK_BUY", 23) else "sell",
                "quantity": int(getattr(o, "order_volume", 0)),
                "filled": int(getattr(o, "traded_volume", 0)),
                "limit_price": float(getattr(o, "price", 0.0) or 0.0),
                "status": int(getattr(o, "order_status", -1)),
                "remark": getattr(o, "order_remark", ""),
            }
            if status is not None and str(item["status"]) != status:
                continue
            out.append(item)
        return out

    def query_positions(self) -> list[BrokerPosition]:
        self._ensure_connected()
        raw = self._trader.query_stock_positions(self._account) or []
        out: list[BrokerPosition] = []
        for p in raw:
            qty = int(getattr(p, "volume", 0))
            if qty <= 0:
                continue
            symbol = getattr(p, "stock_code", "")
            short_symbol = symbol.split(".")[0] if "." in symbol else symbol
            out.append(BrokerPosition(
                symbol=short_symbol,
                quantity=qty,
                available=int(getattr(p, "can_use_volume", qty)),
                avg_cost=float(getattr(p, "open_price", 0.0) or 0.0),
                market_price=float(getattr(p, "market_value", 0.0) or 0.0) / qty if qty else 0.0,
            ))
        return out

    def query_account(self) -> AccountSnapshot:
        self._ensure_connected()
        asset = self._trader.query_stock_asset(self._account)
        positions = self.query_positions()
        cash = float(getattr(asset, "cash", 0.0) or 0.0)
        market_value = float(getattr(asset, "market_value", 0.0) or 0.0)
        total_assets = float(getattr(asset, "total_asset", cash + market_value) or (cash + market_value))
        return AccountSnapshot(
            cash_available=cash,
            total_assets=total_assets,
            market_value=market_value,
            positions=positions,
        )
