from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import seaborn as sns  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from backtest.engine import BacktestConfig, BacktestEngine  # noqa: E402
from backtest.grid_search import load_universe_data  # noqa: E402
from strategies.dual_ma import DualMAStrategy  # noqa: E402

logger = logging.getLogger("visualize_results")

FIGSIZE: tuple[float, float] = (12.8, 7.2)
DPI: int = 150
DEFAULT_START: str = "2020-01-01"
DEFAULT_END: str = "2025-04-30"
RECOMMENDED_PARAMS: dict[str, Any] = {"fast": 5, "slow": 60, "atr_stop_mult": 2.0}
RECOMMENDED_LABEL: str = "DualMA(5,60,atr=2.0)"

YEAR_PERIODS: list[tuple[str, str]] = [
    ("y2020", "2020"),
    ("y2021", "2021"),
    ("y2022", "2022"),
    ("y2023", "2023"),
    ("y2024", "2024"),
    ("y2025_ytd", "2025YTD"),
]


def _setup_chinese_font() -> bool:
    plt.rcParams["axes.unicode_minus"] = False
    available = {f.name for f in font_manager.fontManager.ttflist}
    for cand in ("Microsoft YaHei", "SimHei", "Microsoft JhengHei", "FZDaHei-B02S"):
        if cand in available:
            plt.rcParams["font.sans-serif"] = [cand, "DejaVu Sans"]
            plt.rcParams["font.family"] = "sans-serif"
            logger.info("using Chinese font: %s", cand)
            return True
    logger.warning("no Chinese font found; falling back to English labels")
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    return False


def _label(zh: str, en: str, has_cn: bool) -> str:
    return zh if has_cn else en


def _run_dualma(
    capital: float,
    data: dict[str, pd.DataFrame],
    params: dict[str, Any],
) -> tuple[pd.Series, float]:
    cfg = BacktestConfig(initial_cash=float(capital))
    strat = DualMAStrategy(**params)
    engine = BacktestEngine(cfg, strat, data)
    res = engine.run()
    return res.equity_curve, float(res.final_equity)


def _equal_weight_benchmark(
    data: dict[str, pd.DataFrame],
    initial: float,
) -> pd.Series:
    closes: list[pd.Series] = []
    for sym, df in data.items():
        s = df["close"].rename(sym)
        closes.append(s)
    if not closes:
        return pd.Series(dtype=float)
    px = pd.concat(closes, axis=1).sort_index()
    px = px.ffill().dropna(how="all")
    rets = px.pct_change().fillna(0.0)
    avg_ret = rets.mean(axis=1)
    eq = (1.0 + avg_ret).cumprod() * float(initial)
    eq.iloc[0] = float(initial)
    return eq


def _plot_equity_curves(
    capitals: list[float],
    data: dict[str, pd.DataFrame],
    out_path: Path,
    has_cn: bool,
) -> None:
    fig, axes = plt.subplots(
        nrows=len(capitals), ncols=1, figsize=FIGSIZE, dpi=DPI, sharex=True
    )
    if len(capitals) == 1:
        axes = [axes]

    for ax, cap in zip(axes, capitals):
        eq, final_eq = _run_dualma(cap, data, RECOMMENDED_PARAMS)
        bench = _equal_weight_benchmark(data, cap)
        common = eq.index.intersection(bench.index)
        bench_aligned = bench.reindex(common).ffill()
        eq_aligned = eq.reindex(common).ffill()
        ax.plot(
            eq_aligned.index,
            eq_aligned.values,
            color="#1f77b4",
            lw=1.4,
            label=_label("策略权益", "Strategy", has_cn),
        )
        ax.plot(
            bench_aligned.index,
            bench_aligned.values,
            color="#888888",
            lw=1.0,
            alpha=0.85,
            label=_label("CSI300 等权基准", "EW Benchmark", has_cn),
        )
        ax.axhline(cap, color="black", lw=0.6, ls="--", alpha=0.4)
        title = _label(
            f"初始资金 {cap:,.0f} | 最终权益 {final_eq:,.0f}",
            f"Capital {cap:,.0f} | Final Equity {final_eq:,.0f}",
            has_cn,
        )
        ax.set_title(title, fontsize=11)
        ax.set_ylabel(_label("权益", "Equity", has_cn))
        ax.grid(alpha=0.3)
        ax.legend(loc="upper left", fontsize=9)

    axes[-1].set_xlabel(_label("日期", "Date", has_cn))
    suptitle = _label(
        f"推荐策略 {RECOMMENDED_LABEL} 三档资金权益曲线",
        f"Recommended {RECOMMENDED_LABEL} Equity Curves",
        has_cn,
    )
    fig.suptitle(suptitle, fontsize=13, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.985))
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _plot_drawdown(
    capital: float,
    data: dict[str, pd.DataFrame],
    out_path: Path,
    has_cn: bool,
) -> None:
    eq, _ = _run_dualma(capital, data, RECOMMENDED_PARAMS)
    running_max = eq.cummax()
    dd = (eq - running_max) / running_max  # negative values
    dd_pct = dd * 100.0

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    ax.fill_between(
        dd_pct.index,
        dd_pct.values,
        0.0,
        color="#d62728",
        alpha=0.55,
        label=_label("回撤", "Drawdown", has_cn),
    )
    ax.plot(dd_pct.index, dd_pct.values, color="#a31515", lw=0.8)
    ax.axhline(0, color="black", lw=0.5)
    max_dd_pct = float(dd_pct.min())
    max_dd_date = dd_pct.idxmin()
    ax.annotate(
        _label(
            f"最大回撤 {max_dd_pct:.2f}%",
            f"Max DD {max_dd_pct:.2f}%",
            has_cn,
        ),
        xy=(max_dd_date, max_dd_pct),
        xytext=(20, 20),
        textcoords="offset points",
        arrowprops=dict(arrowstyle="->", color="black"),
        fontsize=10,
        bbox=dict(boxstyle="round,pad=0.3", fc="#ffe", ec="black", alpha=0.85),
    )
    title = _label(
        f"{RECOMMENDED_LABEL} @ {capital:,.0f} 回撤曲线 (全样本)",
        f"{RECOMMENDED_LABEL} @ {capital:,.0f} Drawdown",
        has_cn,
    )
    ax.set_title(title, fontsize=12)
    ax.set_xlabel(_label("日期", "Date", has_cn))
    ax.set_ylabel(_label("回撤 (%)", "Drawdown (%)", has_cn))
    ax.grid(alpha=0.3)
    ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _plot_yearly_returns_bar(
    eval_df: pd.DataFrame,
    out_path: Path,
    has_cn: bool,
    capital: float = 50000.0,
) -> None:
    cap_df = eval_df[eval_df["capital"] == capital].copy()
    strategies = ["dual_ma", "dual_ma_alt", "momentum_rotation", "momentum_rotation_alt"]
    label_map = {
        "dual_ma": "DualMA(5,30,atr=3.0)",
        "dual_ma_alt": "DualMA(5,60,atr=2.0)*",
        "momentum_rotation": "MomRot(30,5,10)",
        "momentum_rotation_alt": "MomRot(60,5,10)",
    }
    period_keys = [p[0] for p in YEAR_PERIODS]
    period_labels = [p[1] for p in YEAR_PERIODS]

    matrix: list[list[float]] = []
    for strat in strategies:
        row: list[float] = []
        for pk in period_keys:
            sub = cap_df[(cap_df["strategy"] == strat) & (cap_df["period"] == pk)]
            if sub.empty:
                row.append(0.0)
            else:
                start_eq = float(capital)
                end_eq = float(sub["final_equity"].iloc[0])
                row.append((end_eq / start_eq) - 1.0)
        matrix.append(row)
    arr = np.array(matrix)

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    n_strats = len(strategies)
    bar_w = 0.8 / n_strats
    x = np.arange(len(period_keys))
    colors = ["#1f77b4", "#2ca02c", "#ff7f0e", "#9467bd"]

    for i, strat in enumerate(strategies):
        offset = (i - (n_strats - 1) / 2.0) * bar_w
        vals = arr[i] * 100.0
        bars = ax.bar(
            x + offset,
            vals,
            width=bar_w,
            color=colors[i],
            edgecolor="black",
            linewidth=0.4,
            label=label_map[strat],
        )
        for bar, v in zip(bars, vals):
            va = "bottom" if v >= 0 else "top"
            offset_y = 0.6 if v >= 0 else -0.6
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                v + offset_y,
                f"{v:.1f}%",
                ha="center",
                va=va,
                fontsize=7.5,
                rotation=0,
            )

    ax.axhline(0, color="black", lw=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels(period_labels)
    ax.set_xlabel(_label("年度", "Year", has_cn))
    ax.set_ylabel(_label("年度收益 (%)", "Yearly Return (%)", has_cn))
    title = _label(
        f"四个候选策略 @ 资金 {capital:,.0f} 年度收益对比",
        f"4 Candidates @ Capital {capital:,.0f} - Yearly Returns",
        has_cn,
    )
    ax.set_title(title, fontsize=12)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="best", fontsize=9, ncol=2)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _flatten_full_search(report: dict[str, Any]) -> pd.DataFrame:
    per_strategy = report.get("per_strategy", {})
    frames: list[pd.DataFrame] = []
    for strat_key, payload in per_strategy.items():
        rows = payload.get("rows", [])
        if not rows:
            continue
        df = pd.DataFrame(rows)
        df["strategy"] = strat_key
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _plot_metrics_heatmap(
    full_df: pd.DataFrame,
    out_path: Path,
    has_cn: bool,
) -> None:
    df = full_df[full_df["strategy"] != "mean_reversion"].copy()
    metrics_cols = [
        "sharpe",
        "cagr",
        "max_dd",
        "calmar",
        "monthly_win_rate",
        "stability_score",
    ]

    parts: list[pd.DataFrame] = []
    for strat in ("dual_ma", "momentum_rotation"):
        sub = df[df["strategy"] == strat].copy()
        if sub.empty:
            continue
        sub = sub.sort_values("stability_score", ascending=False).head(5)
        parts.append(sub)
    if not parts:
        logger.warning("metrics_heatmap: no rows")
        return
    top = pd.concat(parts, ignore_index=True)
    top["row_label"] = top.apply(
        lambda r: f"{r['strategy']}({r['params']}) @{int(r['capital'])}", axis=1
    )
    mat = top.set_index("row_label")[metrics_cols].astype(float)

    # Normalize each column to [-1, 1] so a single diverging scale works.
    norm = mat.copy()
    for col in metrics_cols:
        v = norm[col].values.astype(float)
        if col == "max_dd":
            # Larger drawdown is worse -> negate
            v = -v
        vmax = np.max(np.abs(v)) if np.any(v) else 1.0
        if vmax < 1e-12:
            vmax = 1.0
        norm[col] = v / vmax

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    sns.heatmap(
        norm,
        annot=mat.values,
        fmt=".3f",
        cmap="RdYlGn",
        center=0.0,
        vmin=-1.0,
        vmax=1.0,
        cbar_kws={"label": _label("方向归一化得分", "Direction-normalized score", has_cn)},
        linewidths=0.4,
        linecolor="white",
        ax=ax,
        annot_kws={"fontsize": 8.5},
    )
    title = _label(
        "Top10 配置指标热力图 (dual_ma & momentum_rotation, 按 stability_score)",
        "Top 10 Configs Metrics Heatmap (excl. mean_reversion)",
        has_cn,
    )
    ax.set_title(title, fontsize=12)
    ax.set_xlabel(_label("指标", "Metric", has_cn))
    ax.set_ylabel(_label("策略 (参数) @ 资金", "Strategy (params) @ Capital", has_cn))
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    plt.setp(ax.get_yticklabels(), rotation=0)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _plot_stability_score_grid(
    full_df: pd.DataFrame,
    out_path: Path,
    has_cn: bool,
) -> None:
    df = full_df[(full_df["strategy"] == "dual_ma") & (full_df["capital"] == 50000.0)].copy()
    if df.empty:
        logger.warning("stability_score_grid: no rows")
        return

    def _extract(row: pd.Series, key: str) -> Any:
        s = str(row["params"])
        for token in s.split(","):
            if token.startswith(f"{key}="):
                return token.split("=", 1)[1]
        return None

    df["fast"] = df.apply(lambda r: int(_extract(r, "fast")), axis=1)
    df["slow"] = df.apply(lambda r: int(_extract(r, "slow")), axis=1)
    df["atr_stop_mult"] = df.apply(lambda r: float(_extract(r, "atr_stop_mult")), axis=1)

    atr_values = sorted(df["atr_stop_mult"].unique())
    fig, axes = plt.subplots(
        nrows=1,
        ncols=len(atr_values),
        figsize=FIGSIZE,
        dpi=DPI,
        sharey=True,
    )
    if len(atr_values) == 1:
        axes = [axes]

    vmin = float(df["stability_score"].min())
    vmax = float(df["stability_score"].max())

    for ax, atr in zip(axes, atr_values):
        sub = df[df["atr_stop_mult"] == atr]
        pivot = sub.pivot_table(
            index="slow",
            columns="fast",
            values="stability_score",
            aggfunc="mean",
        ).sort_index(ascending=False)
        sns.heatmap(
            pivot,
            annot=True,
            fmt=".3f",
            cmap="viridis",
            vmin=vmin,
            vmax=vmax,
            linewidths=0.4,
            linecolor="white",
            ax=ax,
            cbar=(ax is axes[-1]),
            annot_kws={"fontsize": 10},
        )
        sub_title = _label(
            f"atr_stop_mult = {atr}",
            f"atr_stop_mult = {atr}",
            has_cn,
        )
        ax.set_title(sub_title, fontsize=11)
        ax.set_xlabel(_label("fast (快线)", "fast", has_cn))
        ax.set_ylabel(_label("slow (慢线)", "slow", has_cn))

    suptitle = _label(
        "DualMA 稳定性得分网格 (capital = 50,000)",
        "DualMA Stability Score Grid (capital = 50,000)",
        has_cn,
    )
    fig.suptitle(suptitle, fontsize=13, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _plot_risk_return_scatter(
    full_df: pd.DataFrame,
    out_path: Path,
    has_cn: bool,
    capital: float = 50000.0,
) -> None:
    df = full_df[full_df["capital"] == capital].copy()
    if df.empty:
        logger.warning("risk_return_scatter: no rows")
        return

    strategies = sorted(df["strategy"].unique())
    palette = {
        "dual_ma": "#1f77b4",
        "mean_reversion": "#7f7f7f",
        "momentum_rotation": "#ff7f0e",
    }

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)

    for strat in strategies:
        sub = df[df["strategy"] == strat]
        ax.scatter(
            sub["max_dd"] * 100.0,
            sub["cagr"] * 100.0,
            s=70,
            c=palette.get(strat, "#444444"),
            alpha=0.75,
            edgecolor="black",
            linewidth=0.5,
            label=strat,
        )

    # Calmar = 1 reference line: cagr = max_dd
    max_x = float(df["max_dd"].max() * 100.0)
    xs = np.linspace(0.0, max(max_x, 1.0), 50)
    ax.plot(
        xs,
        xs,
        ls="--",
        color="grey",
        alpha=0.6,
        label=_label("Calmar=1 参考线", "Calmar=1 ref", has_cn),
    )

    rec_mask = (
        (df["strategy"] == "dual_ma")
        & (df["params"] == "atr_stop_mult=2.0,fast=5,slow=60")
    )
    rec = df[rec_mask]
    if not rec.empty:
        rx = float(rec["max_dd"].iloc[0]) * 100.0
        ry = float(rec["cagr"].iloc[0]) * 100.0
        ax.annotate(
            _label("推荐配置", "Recommended", has_cn),
            xy=(rx, ry),
            xytext=(rx + 8, ry + 6),
            fontsize=10,
            fontweight="bold",
            color="darkgreen",
            arrowprops=dict(arrowstyle="->", color="darkgreen", lw=1.2),
            bbox=dict(boxstyle="round,pad=0.3", fc="#e8f7e8", ec="darkgreen"),
        )

    # Highest CAGR but volatile = max cagr row in df
    high_idx = df["cagr"].idxmax()
    high = df.loc[high_idx]
    hx = float(high["max_dd"]) * 100.0
    hy = float(high["cagr"]) * 100.0
    ax.annotate(
        _label("高CAGR, 稳定性较弱", "High CAGR, less stable", has_cn),
        xy=(hx, hy),
        xytext=(hx - 25, hy - 12),
        fontsize=10,
        fontweight="bold",
        color="#a04000",
        arrowprops=dict(arrowstyle="->", color="#a04000", lw=1.2),
        bbox=dict(boxstyle="round,pad=0.3", fc="#fff2e0", ec="#a04000"),
    )

    ax.set_xlabel(_label("最大回撤 (%)", "Max Drawdown (%)", has_cn))
    ax.set_ylabel(_label("CAGR (%)", "CAGR (%)", has_cn))
    title = _label(
        f"风险-收益散点 @ 资金 {capital:,.0f} (按策略着色)",
        f"Risk-Return Scatter @ Capital {capital:,.0f}",
        has_cn,
    )
    ax.set_title(title, fontsize=12)
    ax.grid(alpha=0.3)
    ax.legend(loc="best", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    logger.info("wrote %s", out_path)


def _resolve_universe_symbols(max_symbols: int) -> list[str]:
    from data_fetcher.akshare_fetcher import RAW_DIR

    cache_dir = RAW_DIR / "qfq"
    if not cache_dir.exists():
        return []
    symbols = sorted(p.stem for p in cache_dir.glob("*.parquet"))
    if max_symbols > 0:
        symbols = symbols[:max_symbols]
    return symbols


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate visualization charts")
    parser.add_argument(
        "--report", default=str(PROJECT_ROOT / "reports" / "full_search.json")
    )
    parser.add_argument(
        "--evaluation",
        default=str(PROJECT_ROOT / "reports" / "evaluate_winners.csv"),
    )
    parser.add_argument(
        "--out", default=str(PROJECT_ROOT / "reports" / "charts")
    )
    parser.add_argument("--capitals", default="20000,50000,100000")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=DEFAULT_END)
    parser.add_argument("--max-symbols", type=int, default=100)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )

    has_cn = _setup_chinese_font()

    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = PROJECT_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    capitals = [float(x.strip()) for x in args.capitals.split(",") if x.strip()]

    report_path = Path(args.report)
    if not report_path.is_absolute():
        report_path = PROJECT_ROOT / report_path
    eval_path = Path(args.evaluation)
    if not eval_path.is_absolute():
        eval_path = PROJECT_ROOT / eval_path

    if not report_path.exists():
        logger.error("report file not found: %s", report_path)
        return 2
    if not eval_path.exists():
        logger.error("evaluation file not found: %s", eval_path)
        return 2

    logger.info("loading full_search report: %s", report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    full_df = _flatten_full_search(report)
    logger.info("flattened %d full_search rows across %d strategies", len(full_df), full_df["strategy"].nunique() if not full_df.empty else 0)

    logger.info("loading evaluation csv: %s", eval_path)
    eval_df = pd.read_csv(eval_path)

    symbols = _resolve_universe_symbols(args.max_symbols)
    if not symbols:
        logger.error("no cached symbols found in data/raw/qfq")
        return 3
    logger.info("loading universe data: %d symbols, %s -> %s", len(symbols), args.start, args.end)
    data = load_universe_data(symbols, args.start, args.end)
    if not data:
        logger.error("no usable data")
        return 3
    logger.info("loaded %d symbols with sufficient history", len(data))

    # Chart 1: equity curves at 3 capitals
    _plot_equity_curves(capitals, data, out_dir / "equity_curves.png", has_cn)

    # Chart 2: drawdown at 50k
    drawdown_cap = 50000.0 if 50000.0 in capitals else capitals[len(capitals) // 2]
    _plot_drawdown(drawdown_cap, data, out_dir / "drawdown.png", has_cn)

    # Chart 3: yearly bars
    _plot_yearly_returns_bar(eval_df, out_dir / "yearly_returns_bar.png", has_cn)

    # Chart 4: metrics heatmap (top-10 across dual_ma + momentum_rotation)
    _plot_metrics_heatmap(full_df, out_dir / "metrics_heatmap.png", has_cn)

    # Chart 5: stability score grid for dual_ma at 50k
    _plot_stability_score_grid(full_df, out_dir / "stability_score_grid.png", has_cn)

    # Chart 6: risk-return scatter at 50k
    _plot_risk_return_scatter(full_df, out_dir / "risk_return_scatter.png", has_cn)

    logger.info("all charts saved under %s", out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
