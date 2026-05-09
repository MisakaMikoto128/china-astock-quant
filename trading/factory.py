from __future__ import annotations

import logging
from typing import Any

from trading.base_broker import BaseBroker

logger = logging.getLogger(__name__)


def make_broker(name: str, **cfg: Any) -> BaseBroker:
    key = (name or "").strip().lower()
    if key == "paper":
        from trading.paper_broker import PaperBroker
        return PaperBroker(**cfg)
    if key == "qmt":
        from trading.qmt_broker import QMTBroker
        return QMTBroker(**cfg)
    if key in ("easytrader", "et"):
        from trading.easytrader_broker import EasyTraderBroker
        return EasyTraderBroker(**cfg)
    raise ValueError(
        f"unknown broker name: {name!r}; expected one of {{'paper', 'qmt', 'easytrader'}}"
    )
