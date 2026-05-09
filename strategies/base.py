from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]

if TYPE_CHECKING:
    from backtest.engine import Order, StrategyContext


class BaseStrategy(ABC):
    def __init__(self, **params: Any) -> None:
        self.params: dict[str, Any] = dict(params)

    def initialize(self, ctx: "StrategyContext") -> None:
        return None

    @abstractmethod
    def on_bar(self, date: pd.Timestamp, ctx: "StrategyContext") -> list["Order"]:
        ...
