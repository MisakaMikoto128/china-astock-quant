from __future__ import annotations

import logging
import math
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]

logger = logging.getLogger(__name__)


def _returns(equity: pd.Series) -> pd.Series:
    if len(equity) < 2:
        return pd.Series(dtype=float)
    return equity.pct_change().dropna()


def cagr(equity: pd.Series) -> float:
    if len(equity) < 2:
        return 0.0
    start_val = float(equity.iloc[0])
    end_val = float(equity.iloc[-1])
    if start_val <= 0 or end_val <= 0:
        return 0.0
    start_date = pd.Timestamp(equity.index[0])
    end_date = pd.Timestamp(equity.index[-1])
    days = (end_date - start_date).days
    if days <= 0:
        return 0.0
    years = days / 365.25
    if years <= 0:
        return 0.0
    return (end_val / start_val) ** (1.0 / years) - 1.0


def sharpe(equity: pd.Series, rf: float = 0.0, periods: int = 252) -> float:
    rets = _returns(equity)
    if len(rets) < 2:
        return 0.0
    excess = rets - rf / periods
    std = float(excess.std(ddof=1))
    if std < 1e-12 or math.isnan(std):
        return 0.0
    mean = float(excess.mean())
    return mean / std * math.sqrt(periods)


def sortino(equity: pd.Series, rf: float = 0.0, periods: int = 252) -> float:
    rets = _returns(equity)
    if len(rets) < 2:
        return 0.0
    excess = rets - rf / periods
    downside = excess[excess < 0]
    if len(downside) == 0:
        return 0.0
    dd_std = float(np.sqrt((downside ** 2).mean()))
    if dd_std < 1e-12 or math.isnan(dd_std):
        return 0.0
    mean = float(excess.mean())
    return mean / dd_std * math.sqrt(periods)


def max_drawdown(equity: pd.Series) -> float:
    if len(equity) == 0:
        return 0.0
    running_max = equity.cummax()
    drawdown = (running_max - equity) / running_max
    dd = float(drawdown.max())
    if math.isnan(dd):
        return 0.0
    return dd


def calmar(equity: pd.Series) -> float:
    mdd = max_drawdown(equity)
    if mdd == 0.0:
        return 0.0
    return cagr(equity) / mdd


def monthly_returns(equity: pd.Series) -> pd.Series:
    if len(equity) == 0:
        return pd.Series(dtype=float)
    eq = equity.copy()
    eq.index = pd.DatetimeIndex(eq.index)
    freq = "ME" if pd.__version__ >= "2.2" else "M"
    monthly = eq.resample(freq).last().dropna()
    if len(monthly) < 2:
        return pd.Series(dtype=float)
    return monthly.pct_change().dropna()


def monthly_win_rate(equity: pd.Series) -> float:
    mr = monthly_returns(equity)
    if len(mr) == 0:
        return 0.0
    return float((mr > 0).sum() / len(mr))


def stability_score(equity: pd.Series) -> dict:
    s = sharpe(equity)
    c = calmar(equity)
    mwr = monthly_win_rate(equity)
    cg = cagr(equity)
    mdd = max_drawdown(equity)

    normalized_sharpe = max(0.0, min(s / 3.0, 1.0))
    normalized_calmar = max(0.0, min(c / 3.0, 1.0))
    cagr_clip = max(0.0, min(cg / 0.5, 1.0))

    score = (
        0.4 * normalized_sharpe
        + 0.3 * normalized_calmar
        + 0.2 * mwr
        + 0.1 * cagr_clip
    )
    return {
        "sharpe": s,
        "calmar": c,
        "monthly_win_rate": mwr,
        "cagr": cg,
        "max_dd": mdd,
        "score": score,
    }
