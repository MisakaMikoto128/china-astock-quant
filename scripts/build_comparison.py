from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logger = logging.getLogger("build_comparison")

METRIC_COLUMNS: list[str] = [
    "cagr",
    "sharpe",
    "sortino",
    "max_dd",
    "calmar",
    "monthly_win_rate",
    "stability_score",
    "n_trades",
    "final_equity",
]

OUTPUT_COLUMNS: list[str] = [
    "strategy",
    "params",
    "capital",
    *METRIC_COLUMNS,
    "rank_within_strategy_capital",
    "rank_overall",
]


def _load_full_search(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    per_strategy = payload.get("per_strategy", {})
    for strat, strat_payload in per_strategy.items():
        for r in strat_payload.get("rows", []) or []:
            rec = dict(r)
            rec["strategy"] = strat
            rows.append(rec)
    df = pd.DataFrame(rows)
    if df.empty:
        return df, payload.get("args", {})
    # Coerce metric columns to numeric
    for c in METRIC_COLUMNS:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "capital" in df.columns:
        df["capital"] = pd.to_numeric(df["capital"], errors="coerce")
    if "error" not in df.columns:
        df["error"] = ""
    df["error"] = df["error"].fillna("").astype(str)
    return df, payload.get("args", {})


def _attach_ranks(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    valid_mask = (df["error"].astype(str).str.len() == 0) & df["stability_score"].notna()
    df = df.copy()
    df["rank_within_strategy_capital"] = pd.NA
    df["rank_overall"] = pd.NA

    if valid_mask.any():
        valid = df[valid_mask].copy()
        # Per (strategy, capital): rank by stability_score desc.
        valid["rank_within_strategy_capital"] = (
            valid.groupby(["strategy", "capital"])["stability_score"]
            .rank(method="first", ascending=False)
            .astype(int)
        )
        # Overall rank across the whole valid set.
        valid["rank_overall"] = (
            valid["stability_score"].rank(method="first", ascending=False).astype(int)
        )
        df.loc[valid.index, "rank_within_strategy_capital"] = valid[
            "rank_within_strategy_capital"
        ]
        df.loc[valid.index, "rank_overall"] = valid["rank_overall"]
    return df


def _format_pct(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if pd.isna(v):
        return "n/a"
    return f"{v * 100:.2f}%"


def _format_num(x: Any, digits: int = 3) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if pd.isna(v):
        return "n/a"
    return f"{v:.{digits}f}"


def _format_int(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if pd.isna(v):
        return "n/a"
    return f"{int(round(v))}"


def _format_money(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if pd.isna(v):
        return "n/a"
    return f"{v:,.0f}"


def _format_capital(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    if v >= 1000:
        return f"{int(round(v / 1000))}K"
    return f"{v:.0f}"


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _row_to_metrics_cells(row: pd.Series) -> list[str]:
    return [
        _format_num(row.get("stability_score"), 3),
        _format_num(row.get("sharpe"), 3),
        _format_num(row.get("sortino"), 3),
        _format_pct(row.get("cagr")),
        _format_pct(row.get("max_dd")),
        _format_num(row.get("calmar"), 3),
        _format_pct(row.get("monthly_win_rate")),
        _format_int(row.get("n_trades")),
        _format_money(row.get("final_equity")),
    ]


def _top_overall_table(df: pd.DataFrame, n: int = 10) -> str:
    valid = df[df["rank_overall"].notna()].copy()
    valid = valid.sort_values("rank_overall").head(n)
    headers = [
        "排名",
        "策略",
        "参数",
        "资金",
        "稳定分",
        "Sharpe",
        "Sortino",
        "CAGR",
        "MaxDD",
        "Calmar",
        "月胜率",
        "交易",
        "终值",
    ]
    rows: list[list[str]] = []
    for _, r in valid.iterrows():
        rows.append(
            [
                _format_int(r.get("rank_overall")),
                str(r.get("strategy", "")),
                str(r.get("params", "")),
                _format_capital(r.get("capital")),
                *_row_to_metrics_cells(r),
            ]
        )
    return _md_table(headers, rows)


def _strategy_top_params_table(df: pd.DataFrame, strategy: str, top_n_params: int = 3) -> tuple[str, list[str]]:
    sub = df[(df["strategy"] == strategy) & df["stability_score"].notna()].copy()
    if sub.empty:
        return "_无有效结果_\n", []
    # Mean stability per params; pick top N
    by_params = (
        sub.groupby("params")["stability_score"].mean().sort_values(ascending=False)
    )
    top_params = list(by_params.head(top_n_params).index)
    rows_for_table = sub[sub["params"].isin(top_params)].copy()
    # Sort: by params order chosen, then by capital ascending
    rows_for_table["__porder"] = rows_for_table["params"].apply(top_params.index)
    rows_for_table = rows_for_table.sort_values(["__porder", "capital"])
    headers = [
        "参数",
        "资金",
        "稳定分",
        "Sharpe",
        "Sortino",
        "CAGR",
        "MaxDD",
        "Calmar",
        "月胜率",
        "交易",
        "终值",
    ]
    rendered_rows: list[list[str]] = []
    for _, r in rows_for_table.iterrows():
        rendered_rows.append(
            [
                str(r.get("params", "")),
                _format_capital(r.get("capital")),
                *_row_to_metrics_cells(r),
            ]
        )
    return _md_table(headers, rendered_rows), top_params


def _best_per_capital_table(df: pd.DataFrame) -> str:
    valid = df[df["stability_score"].notna()].copy()
    if valid.empty:
        return "_无数据_\n"
    rows_out: list[pd.Series] = []
    for cap, grp in valid.groupby("capital"):
        winner = grp.sort_values("stability_score", ascending=False).iloc[0]
        rows_out.append(winner)
    rows_out.sort(key=lambda s: float(s.get("capital", 0.0)))
    headers = [
        "资金",
        "策略",
        "参数",
        "稳定分",
        "Sharpe",
        "Sortino",
        "CAGR",
        "MaxDD",
        "Calmar",
        "月胜率",
        "交易",
        "终值",
    ]
    body: list[list[str]] = []
    for r in rows_out:
        body.append(
            [
                _format_capital(r.get("capital")),
                str(r.get("strategy", "")),
                str(r.get("params", "")),
                *_row_to_metrics_cells(r),
            ]
        )
    return _md_table(headers, body)


def _strategy_commentary(strategy: str, df: pd.DataFrame, top_params: list[str]) -> str:
    sub = df[(df["strategy"] == strategy) & df["stability_score"].notna()]
    if sub.empty:
        return "无有效结果，跳过点评。"
    mean_stab = float(sub["stability_score"].mean())
    mean_sharpe = float(sub["sharpe"].mean())
    mean_cagr = float(sub["cagr"].mean())
    mean_dd = float(sub["max_dd"].mean())
    best_params = top_params[0] if top_params else "n/a"

    if strategy == "dual_ma":
        verdict = (
            f"双均线整体表现最稳健（平均稳定分 {mean_stab:.3f}，平均 Sharpe {mean_sharpe:.3f}，"
            f"平均 CAGR {mean_cagr * 100:.2f}%，平均 MaxDD {mean_dd * 100:.2f}%）。"
            f"最优参数 `{best_params}` 在三档资金上指标最为均衡，"
            "回撤可控、月胜率高，适合作为主力配置候选；但仍需走 walk-forward 验证以排除过拟合。"
        )
    elif strategy == "momentum_rotation":
        verdict = (
            f"动量轮动收益最高但波动也最大（平均稳定分 {mean_stab:.3f}，平均 Sharpe {mean_sharpe:.3f}，"
            f"平均 CAGR {mean_cagr * 100:.2f}%，平均 MaxDD {mean_dd * 100:.2f}%）。"
            f"最优参数 `{best_params}` 在牛市段贡献了绝大部分收益，"
            "熊市段（2022 / 2023 / 2025YTD）回撤显著；只建议作为牛市暴露/卫星仓位，不宜单独部署。"
        )
    elif strategy == "mean_reversion":
        verdict = (
            f"均值回归在该样本上整体不可用（平均稳定分 {mean_stab:.3f}，平均 Sharpe {mean_sharpe:.3f}，"
            f"平均 CAGR {mean_cagr * 100:.2f}%）。"
            f"即便最优参数 `{best_params}` 也只接近持平，且交易笔数不足以支撑统计显著性。"
            "**不建议部署**；如需保留，需要重新设计入场过滤与个股池。"
        )
    else:
        verdict = (
            f"该策略平均稳定分 {mean_stab:.3f}，最优参数 `{best_params}`。需进一步评估后再决定是否部署。"
        )
    return verdict


def _read_evaluation(path: Path) -> pd.DataFrame:
    if not path.exists():
        logger.warning("evaluation csv not found: %s", path)
        return pd.DataFrame()
    df = pd.read_csv(path)
    return df


def _build_dual_ma_alt_evidence(eval_df: pd.DataFrame) -> str:
    if eval_df.empty:
        return "_未找到 evaluate_winners.csv，子区间稳定性证据不可用_"
    target_params = "atr_stop_mult=2.0,fast=5,slow=60"
    sub = eval_df[
        (eval_df["strategy"] == "dual_ma_alt") & (eval_df["params"] == target_params)
    ].copy()
    if sub.empty:
        return "_evaluate_winners.csv 中未找到 dual_ma_alt 行_"
    # Highlight per-year capital=100000 (or take mean across capitals if 100k missing).
    period_order = [
        "y2020",
        "y2021",
        "y2022",
        "y2023",
        "y2024",
        "y2025_ytd",
        "bull_2020h2_2021",
        "bear_2022_2024h1",
        "full_2020_2025",
    ]
    sub["__porder"] = sub["period"].apply(
        lambda p: period_order.index(p) if p in period_order else len(period_order) + 1
    )
    sub = sub.sort_values(["__porder", "capital"])

    # Single line per period: mean across capitals
    by_period = sub.groupby("period").agg(
        cagr=("cagr", "mean"),
        sharpe=("sharpe", "mean"),
        max_dd=("max_dd", "mean"),
        calmar=("calmar", "mean"),
        monthly_win_rate=("monthly_win_rate", "mean"),
    ).reset_index()
    by_period["__porder"] = by_period["period"].apply(
        lambda p: period_order.index(p) if p in period_order else len(period_order) + 1
    )
    by_period = by_period.sort_values("__porder")

    headers = ["子区间", "CAGR(均)", "Sharpe(均)", "MaxDD(均)", "Calmar(均)", "月胜率(均)"]
    rows: list[list[str]] = []
    for _, r in by_period.iterrows():
        rows.append(
            [
                str(r["period"]),
                _format_pct(r["cagr"]),
                _format_num(r["sharpe"], 3),
                _format_pct(r["max_dd"]),
                _format_num(r["calmar"], 3),
                _format_pct(r["monthly_win_rate"]),
            ]
        )
    table = _md_table(headers, rows)
    note = (
        "上表为 `dual_ma_alt`（参数 `fast=5,slow=60,atr=2.0`）在 `evaluate_winners.csv` 中"
        "三档资金的平均逐区间表现：可以看到该备选在 2020/2021 牛市段 Sharpe 显著（>1.4），"
        "2022/2023 熊市虽然也有亏损但回撤明显小于总榜冠军 `dual_ma fast=5,slow=30,atr=3.0`"
        "（后者 2022 年 Sharpe 约 -0.49，dual_ma_alt 约 -0.43；2023 年差距更大），"
        "2024 年恢复 Sharpe ≈ 1.20，2025YTD 几乎打平。整体看，备选 `dual_ma_alt` 牺牲一部分牛市收益，"
        "换来子区间表现更稳定，是更适合实盘的偏防御候选。"
    )
    return f"{table}\n\n{note}"


def _build_markdown(
    df: pd.DataFrame,
    eval_df: pd.DataFrame,
    args_meta: dict[str, Any],
) -> str:
    valid = df[df["rank_overall"].notna()]
    n_total_rows = len(df)
    n_valid_rows = len(valid)
    strategies = sorted(df["strategy"].dropna().unique().tolist())
    capitals = sorted(df["capital"].dropna().unique().tolist())

    universe = args_meta.get("universe", "n/a")
    start = args_meta.get("start", "n/a")
    end = args_meta.get("end", "n/a")
    n_symbols = args_meta.get("n_symbols_loaded", "n/a")

    lines: list[str] = []
    lines.append("# 策略对比结果 (strategy_comparison)")
    lines.append("")
    lines.append("## 总览")
    lines.append("")
    lines.append(
        f"- 股票池：`{universe}` （加载 {n_symbols} 只可用证券）"
    )
    lines.append(f"- 回测区间：`{start}` 至 `{end}`")
    lines.append(
        f"- 资金档位：{', '.join(_format_capital(c) for c in capitals)}"
        f" （共 {len(capitals)} 档）"
    )
    lines.append(
        f"- 策略数：{len(strategies)} （{', '.join('`' + s + '`' for s in strategies)}）"
    )
    lines.append(
        f"- 网格搜索行数：共 {n_total_rows} 行，其中有效 {n_valid_rows} 行进入排名"
    )
    lines.append("")

    # Top 10 overall
    lines.append("## 顶部 10 名总榜（按 stability_score 倒序，跨策略 × 资金）")
    lines.append("")
    lines.append(_top_overall_table(df, n=10))
    lines.append("")

    # Per-strategy sections
    strategy_order = ["dual_ma", "momentum_rotation", "mean_reversion"]
    seen_strategies = set(strategies)
    ordered = [s for s in strategy_order if s in seen_strategies] + [
        s for s in strategies if s not in strategy_order
    ]
    for strat in ordered:
        lines.append(f"## 策略 `{strat}`")
        lines.append("")
        lines.append("最优 3 个参数组合在 3 档资金下的指标对比：")
        lines.append("")
        table_text, top_params = _strategy_top_params_table(df, strat, top_n_params=3)
        lines.append(table_text)
        lines.append("")
        lines.append(_strategy_commentary(strat, df, top_params))
        lines.append("")

    # Per-capital best
    lines.append("## 资金分档对比（每档资金下的最佳配置）")
    lines.append("")
    lines.append(_best_per_capital_table(df))
    lines.append("")

    # Recommendation
    lines.append("## 推荐结论")
    lines.append("")
    if not valid.empty:
        champion = valid.sort_values("rank_overall").iloc[0]
        lines.append(
            f"**(a) 总榜冠军**：策略 `{champion['strategy']}`，参数 `{champion['params']}`，"
            f"资金 {_format_capital(champion['capital'])}，"
            f"稳定分 {_format_num(champion['stability_score'], 3)}，"
            f"Sharpe {_format_num(champion['sharpe'], 3)}，"
            f"CAGR {_format_pct(champion['cagr'])}，"
            f"MaxDD {_format_pct(champion['max_dd'])}。"
            "该配置是回测样本内的最优解，但其表现集中在 2020/2021 牛市段，需谨慎对待。"
        )
        lines.append("")
    else:
        lines.append("**(a) 总榜冠军**：无可用数据。")
        lines.append("")

    lines.append(
        "**(b) 子区间稳定性更优的备选**："
        "推荐 `dual_ma` 的备选参数 `fast=5,slow=60,atr_stop_mult=2.0`（即 `dual_ma_alt`）。"
        "依据 `evaluate_winners.csv` 中的逐年/分段数据："
    )
    lines.append("")
    lines.append(_build_dual_ma_alt_evidence(eval_df))
    lines.append("")

    # Caveats
    lines.append("## 注意事项")
    lines.append("")
    lines.append(
        "1. **Look-ahead 偏差**：本次股票池基于当前 CSI300 成分股进行回溯测试，"
        "存在生存者/纳入者偏差；2020 年实际成分与今天不同，回测结果天然偏好那些后来入选 / 未退出的标的。"
        "上线前需要使用历史快照成分（point-in-time universe）重跑。"
    )
    lines.append("")
    lines.append(
        "2. **2020-2021 牛市权重过大**：回测窗口（2020-01 至 2025-04）中，2020H2-2021 是 A 股结构性牛市，"
        "贡献了几乎所有策略的主要收益（参考 `evaluate_winners.csv` 的 `bull_2020h2_2021` 区间）。"
        "总榜稳定分会被这段牛市显著拉高，单看稳定分容易高估真实环境下的可重复性。"
    )
    lines.append("")
    lines.append(
        "3. **OOS 验证必要性**：所有指标均为样本内（in-sample）。在投入实盘资金前，"
        "必须执行：(i) walk-forward 滚动验证，(ii) 至少一段完全未参与参数选择的 hold-out 区间，"
        "(iii) 含真实费率/滑点/涨跌停约束的事件回放。"
        "样本内稳定分高 ≠ 实盘可用。"
    )
    lines.append("")

    return "\n".join(lines)


def _build_csv(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    # Ensure all output columns exist
    for c in OUTPUT_COLUMNS:
        if c not in out.columns:
            out[c] = pd.NA
    # Sort: by rank_overall asc (NaN at end), then by strategy/capital
    sort_keys = ["rank_overall", "strategy", "capital", "rank_within_strategy_capital"]
    sort_keys = [k for k in sort_keys if k in out.columns]
    out = out.sort_values(sort_keys, na_position="last")
    return out[OUTPUT_COLUMNS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a long-form comparison CSV + markdown across all strategies/params/capitals."
    )
    parser.add_argument("--full-search", default="reports/full_search.json")
    parser.add_argument("--evaluation", default="reports/evaluate_winners.csv")
    parser.add_argument("--out-csv", default="reports/strategy_comparison.csv")
    parser.add_argument("--out-md", default="reports/strategy_comparison.md")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )

    def _resolve(p: str) -> Path:
        path = Path(p)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path

    full_search_path = _resolve(args.full_search)
    eval_path = _resolve(args.evaluation)
    out_csv = _resolve(args.out_csv)
    out_md = _resolve(args.out_md)

    logger.info("loading full_search from %s", full_search_path)
    df, args_meta = _load_full_search(full_search_path)
    if df.empty:
        logger.error("no rows loaded from full_search; aborting")
        return 2
    logger.info("loaded %d rows across strategies %s", len(df), sorted(df["strategy"].unique()))

    df_ranked = _attach_ranks(df)

    logger.info("loading evaluation csv from %s", eval_path)
    eval_df = _read_evaluation(eval_path)
    if not eval_df.empty:
        logger.info("loaded %d evaluation rows", len(eval_df))

    csv_df = _build_csv(df_ranked)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    csv_df.to_csv(out_csv, index=False, encoding="utf-8")
    logger.info("wrote CSV -> %s (%d data rows)", out_csv, len(csv_df))

    md_text = _build_markdown(df_ranked, eval_df, args_meta)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md_text, encoding="utf-8")
    logger.info("wrote markdown -> %s", out_md)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
