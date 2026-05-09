from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from trading.base_broker import (
    AccountSnapshot,
    BaseBroker,
    BrokerOrder,
    BrokerPosition,
)

logger = logging.getLogger(__name__)

# easytrader does NOT ship an official 中信证券 (CITIC) adapter. Realistic options:
#   1. Install 同花顺独立下单程序 (THS), log in with the user's CITIC credentials,
#      then use easytrader.use("ths") + prepare(config_path).
#   2. Use 银河证券 client easytrader.use("yh_client") if user has that broker too.
#   3. Use 海通e海通财 ("ht_client"). NONE of these guarantee CITIC compatibility -
#      they screen-scrape / send Win32 messages to a desktop GUI.
# Because the GUI is fragile (window focus, captcha, driver versions), this adapter
# is recommended only as a fallback. Prefer QMT (see docs/CITIC_TRADING.md).

try:
    import easytrader  # type: ignore
    _ET_AVAILABLE = True
except Exception:
    _ET_AVAILABLE = False
    easytrader = None  # type: ignore


class EasyTraderBroker(BaseBroker):
    def __init__(
        self,
        client_type: str = "ths",
        config_path: str | None = None,
        exe_path: str | None = None,
    ) -> None:
        self._client_type = client_type
        self._config_path = config_path
        self._exe_path = exe_path
        self._user: Any = None
        self._connected = False
        # In-memory order log because easytrader's order history coverage is uneven.
        self._orders: dict[str, dict] = {}

    def connect(self) -> None:
        if not _ET_AVAILABLE:
            raise RuntimeError("easytrader not installed - see docs/CITIC_TRADING.md")
        self._user = easytrader.use(self._client_type)
        if self._exe_path is not None:
            try:
                self._user.connect(self._exe_path)
            except Exception as exc:
                raise RuntimeError(f"easytrader.connect({self._exe_path}) failed: {exc}") from exc
        if self._config_path is not None:
            self._user.prepare(self._config_path)
        self._connected = True
        logger.info("EasyTraderBroker connected client_type=%s", self._client_type)

    def disconnect(self) -> None:
        self._connected = False
        # easytrader does not expose a clean disconnect; let GC reclaim the user object.
        self._user = None
        logger.info("EasyTraderBroker disconnected")

    def _ensure_connected(self) -> None:
        if not self._connected or self._user is None:
            raise RuntimeError("easytrader broker not connected; call connect() first")

    def submit_order(self, order: BrokerOrder) -> str:
        self._ensure_connected()
        if order.order_type == "market":
            # easytrader has no portable market-order API; require a limit price.
            if order.limit_price is None:
                raise ValueError("easytrader requires a limit_price; market orders not supported portably")
        if order.limit_price is None:
            raise ValueError("limit_price is required")
        price = float(order.limit_price)
        amount = int(order.quantity)
        try:
            if order.side == "buy":
                resp = self._user.buy(order.symbol, price=price, amount=amount)
            else:
                resp = self._user.sell(order.symbol, price=price, amount=amount)
        except Exception as exc:
            raise RuntimeError(f"easytrader {order.side} failed: {exc}") from exc

        broker_oid = ""
        if isinstance(resp, dict):
            broker_oid = str(resp.get("entrust_no") or resp.get("order_id") or "")
        if not broker_oid:
            broker_oid = order.client_order_id or f"et-{uuid.uuid4().hex[:12]}"

        self._orders[broker_oid] = {
            "broker_order_id": broker_oid,
            "symbol": order.symbol,
            "side": order.side,
            "quantity": amount,
            "limit_price": price,
            "status": "submitted",
            "ts": time.time(),
            "raw": resp,
        }
        return broker_oid

    def cancel_order(self, broker_order_id: str) -> bool:
        self._ensure_connected()
        try:
            self._user.cancel_entrust(broker_order_id)
        except Exception as exc:
            logger.error("easytrader cancel_entrust failed: %s", exc)
            return False
        rec = self._orders.get(broker_order_id)
        if rec is not None:
            rec["status"] = "cancelled"
        return True

    def query_orders(self, status: str | None = None) -> list[dict]:
        self._ensure_connected()
        try:
            entrusts = self._user.today_entrusts or []
        except Exception as exc:
            logger.warning("today_entrusts query failed: %s", exc)
            entrusts = []
        out: list[dict] = []
        for e in entrusts:
            item = {
                "broker_order_id": str(e.get("合同编号") or e.get("entrust_no") or ""),
                "symbol": str(e.get("证券代码") or e.get("stock_code") or ""),
                "side": "buy" if "买" in str(e.get("操作", "")) else "sell",
                "quantity": int(e.get("委托数量") or e.get("entrust_amount") or 0),
                "filled": int(e.get("成交数量") or 0),
                "limit_price": float(e.get("委托价格") or e.get("entrust_price") or 0.0),
                "status": str(e.get("备注") or e.get("entrust_status") or ""),
                "raw": e,
            }
            if status is not None and item["status"] != status:
                continue
            out.append(item)
        return out

    def query_positions(self) -> list[BrokerPosition]:
        self._ensure_connected()
        try:
            raw = self._user.position or []
        except Exception as exc:
            logger.warning("position query failed: %s", exc)
            raw = []
        out: list[BrokerPosition] = []
        for p in raw:
            qty = int(p.get("股票余额") or p.get("current_amount") or p.get("amount") or 0)
            if qty <= 0:
                continue
            avail = int(p.get("可用余额") or p.get("enable_amount") or qty)
            avg_cost = float(p.get("成本价") or p.get("cost_price") or 0.0)
            market_price = float(p.get("市价") or p.get("last_price") or avg_cost)
            symbol = str(p.get("证券代码") or p.get("stock_code") or "")
            out.append(BrokerPosition(
                symbol=symbol,
                quantity=qty,
                available=avail,
                avg_cost=avg_cost,
                market_price=market_price,
            ))
        return out

    def query_account(self) -> AccountSnapshot:
        self._ensure_connected()
        try:
            balance = self._user.balance or {}
        except Exception as exc:
            logger.warning("balance query failed: %s", exc)
            balance = {}
        if isinstance(balance, list) and balance:
            balance = balance[0]
        cash = float(balance.get("可用金额") or balance.get("enable_balance") or 0.0)
        market_value = float(balance.get("最新市值") or balance.get("market_value") or 0.0)
        total = float(balance.get("总资产") or balance.get("asset_balance") or (cash + market_value))
        positions = self.query_positions()
        return AccountSnapshot(
            cash_available=cash,
            total_assets=total,
            market_value=market_value,
            positions=positions,
        )
