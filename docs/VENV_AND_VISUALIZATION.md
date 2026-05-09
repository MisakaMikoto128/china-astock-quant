# 虚拟环境、对比分析与模拟盘指南

本指南覆盖：用 venv 隔离环境 → 跑测试 → 输出策略对比 → 可视化 → 模拟盘实测。

> 所有命令在项目根目录 `astock_quant/` 下执行。Windows / PowerShell / Git-Bash 都行；本文给出 Bash 风格，PowerShell 用户把 `.venv/Scripts/python.exe` 写法保留即可。

---

## 1. 创建并使用 venv

```bash
# 创建
python -m venv .venv

# 安装依赖 (含可视化)
.venv/Scripts/python.exe -m pip install -r requirements.txt matplotlib seaborn

# 验证
.venv/Scripts/python.exe -c "import akshare, baostock, backtrader, matplotlib, seaborn; print('venv OK')"
```

激活方式 (可选，便于交互):

```bash
# Bash / Git-Bash
source .venv/Scripts/activate
# PowerShell
.\.venv\Scripts\Activate.ps1
```

> 不激活也行——所有脚本都用 `.venv/Scripts/python.exe` 显式调用。

### 在 venv 里跑测试

```bash
.venv/Scripts/python.exe -m pytest tests/ -q
.venv/Scripts/python.exe -m pytest tests/ -v --junitxml=reports/pytest_venv.xml   # 持久化测试报告
```

期望：`63 passed, 2 skipped`。skipped 的两条是网络型 live-fetch 测试，可用 `RUN_LIVE_TESTS=1` 打开。

---

## 2. 一键产出策略对比

```bash
# 1) 完整网格搜索 (~7 分钟; 已有结果可跳过)
.venv/Scripts/python.exe scripts/strategy_search.py \
    --universe csi300 --start 2020-01-01 --end 2025-04-30 \
    --max-symbols 100 --strategies dual_ma,mean_reversion,momentum_rotation \
    --capitals 20000,50000,100000 --out reports/full_search.json

# 2) 子区间稳定性 (4 个候选 × 9 个时间窗 × 3 档资金)
.venv/Scripts/python.exe scripts/evaluate_winners.py

# 3) 统一对比表
.venv/Scripts/python.exe scripts/build_comparison.py
```

产出：

| 文件 | 说明 |
|---|---|
| `reports/full_search.json` / `.md` | 全部 (策略 × 参数 × 资金) 网格 |
| `reports/evaluate_winners.csv` / `.md` | 4 个候选在 2020/21/22/23/24/25YTD/牛市/熊市分别的指标 |
| `reports/strategy_comparison.csv` / `.md` | 含 rank_within_strategy_capital + rank_overall 的统一长表 |

---

## 3. 可视化

```bash
.venv/Scripts/python.exe scripts/visualize_results.py
```

输出 6 张 PNG (~150 DPI) 至 `reports/charts/`：

| 文件 | 内容 |
|---|---|
| `equity_curves.png` | 推荐策略在 2 万 / 5 万 / 10 万下的权益曲线，叠加 CSI300 等权基准 |
| `drawdown.png` | 推荐策略 5 万资金下的回撤面积图 |
| `yearly_returns_bar.png` | 4 个候选策略在每个自然年的收益柱状对比 |
| `metrics_heatmap.png` | 网格搜索 Top-10 配置在 6 项指标上的热力图 (绿好红差) |
| `stability_score_grid.png` | dual_ma 的 fast×slow 网格稳定分热力图 (按 atr 子图) |
| `risk_return_scatter.png` | x=最大回撤、y=CAGR 的策略散点，标注推荐配置和高 CAGR 但不稳的配置 |

CLI 参数 (默认即可工作):

```bash
.venv/Scripts/python.exe scripts/visualize_results.py \
    --report reports/full_search.json \
    --evaluation reports/evaluate_winners.csv \
    --capitals 20000,50000,100000 \
    --out reports/charts
```

> 中文字体优先 `Microsoft YaHei`，找不到时自动回退英文；本机环境下两种 fallback 都已验证。

---

## 4. 模拟盘 (Paper Trading)

模拟盘有两种模式：**回放模式**和**实时快照模式**。两者都共用 `trading/replay_runner.py::PaperRunner`，把策略产生的 `Order` 翻译成 `BrokerOrder` 并通过 `PaperBroker` 撮合，符合 T+1、最小 100 股、佣金/印花税等真实规则。

### 4.1 回放模式 (任何时间都能跑)

```bash
.venv/Scripts/python.exe scripts/paper_replay.py \
    --max-symbols 20 --start 2025-01-01 --end 2025-04-30 \
    --capital 50000 --strategy dual_ma \
    --out reports/paper_replay.csv
```

- 用本地 parquet 缓存逐日喂给 `PaperRunner`
- 每日喂 `update_price` → `on_bar` → `submit_order` → 累积权益
- 输出：`reports/paper_replay.csv` (逐日权益/现金/持仓数/订单数) + `reports/paper_replay.md` (摘要 + Top-5 P&L)

样例输出 (2025-01..04，20 只 CSI300，5 万资金)：
```
bars=78  submitted=5  filled=4  final_equity=50,145.00 (+0.29%)
```

### 4.2 实时快照模式 (A 股交易时段)

```bash
.venv/Scripts/python.exe scripts/paper_live.py \
    --max-symbols 5 --bars 3 --interval-seconds 60 \
    --capital 50000 --out reports/paper_live.csv
```

- 自动检测 A 股交易时段 (周一到周五 9:30–11:30 / 13:00–15:00 上海时间)
- 时段内：每 `--interval-seconds` 调一次 `akshare.stock_zh_a_spot_em()` 拉全市场快照，把对应标的的最新成交价 append 到内存历史，跑一次 `step()`
- 时段外：自动回退到回放模式，用最近 `--bars` 根缓存日线运行
- 报告：`reports/paper_live.csv` + `reports/paper_live.md` (含 mode 字段以分辨两种模式)

> 实战建议：先用 `--bars 60 --interval-seconds 300` 跑 4–8 周，复核策略行为；确信无误再考虑接 QMT 实盘。

### 4.3 自定义策略到模拟盘

`PaperRunner` 接受任何 `BaseStrategy` 子类。例：

```python
from trading.factory import make_broker
from trading.replay_runner import PaperRunner
from strategies.momentum_rotation import MomentumRotationStrategy
from data_fetcher.akshare_fetcher import load_cached

universe = ["600000", "600036", "601318"]   # 浦发、招行、中国平安
history = {s: load_cached(s) for s in universe}
broker = make_broker("paper", initial_cash=100000)
broker.connect()

runner = PaperRunner(
    strategy=MomentumRotationStrategy(lookback=30, top_k=2, rebalance_days=10),
    broker=broker, universe=universe, history=history,
)
df = runner.run("2025-01-01", "2025-04-30")
print(df.tail())
```

---

## 5. 一条命令复现全部产物

```bash
.venv/Scripts/python.exe -m pytest tests/ -q && \
.venv/Scripts/python.exe scripts/strategy_search.py --universe csi300 --start 2020-01-01 --end 2025-04-30 --max-symbols 100 --strategies dual_ma,mean_reversion,momentum_rotation --capitals 20000,50000,100000 --out reports/full_search.json && \
.venv/Scripts/python.exe scripts/evaluate_winners.py && \
.venv/Scripts/python.exe scripts/build_comparison.py && \
.venv/Scripts/python.exe scripts/visualize_results.py && \
.venv/Scripts/python.exe scripts/paper_replay.py --max-symbols 20 --start 2025-01-01 --end 2025-04-30 --capital 50000 --out reports/paper_replay.csv
```

预期总耗时：≈ 10–15 分钟 (不含 CSI300 数据下载，那个只在初次需要)。

---

## 6. 常见问题

**Q: pandas 3.0 报错 `'M' is no longer supported for offsets`？**
A: 已修复 (`backtest/metrics.py` 在 pandas ≥ 2.2 时自动用 `'ME'`)。

**Q: 中文字体在图里变方块？**
A: 安装 Microsoft YaHei 或 SimHei；脚本会自动检测，找不到时回退英文。

**Q: paper_live.py 报 akshare 网络错误？**
A: 已内置 3 次重试；如果还是失败，等几秒再跑；A股交易时段 akshare 有偶发超时。

**Q: 真实盘怎么接？**
A: 见 `docs/CITIC_TRADING.md`；先 paper 跑 4–8 周再考虑实盘。
