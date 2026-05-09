# china-astock-quant · A 股量化交易框架

> **中文** · [English](README_EN.md)

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-63%20passed-brightgreen.svg)](#测试)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)](#安装)

一个面向**个人 A 股账户**的量化研究与交易脚手架，端到端覆盖：免费历史数据 → 真实事件驱动回测 (T+1 / 100 股 / 印花税 / 过户费 / 滑点) → 多参数网格搜索 → 子区间稳定性评估 → 模拟盘 → 可插拔实盘券商 (中信 QMT / easytrader)。

三大目标：
1. 通过中信证券账户实现自动化交易 (QMT 或 easytrader 兜底)
2. 用免费数据源 (AKShare) 拉取并本地化 A 股历史日线
3. 在 **2 万 / 5 万 / 10 万**三档资金水位下，用网格搜索与子区间评估找到**稳定收益**的策略组合 (而不是过拟合到某一段行情)

## 目录

- [⚠️ 重要风险提示](#-重要风险提示)
- [功能矩阵](#功能矩阵)
- [推荐策略](#推荐策略-基于-100csi3002020-01--2025-04-回测)
- [安装](#安装)
- [快速上手](#快速上手-4-步)
- [虚拟环境 / 可视化 / 模拟盘](#虚拟环境--可视化--模拟盘)
- [测试](#测试)
- [项目结构](#项目结构)
- [实盘接入](#实盘接入)
- [已知限制](#已知限制)
- [后续路线图](#后续路线图)
- [贡献 / License](#贡献)

## ⚠️ 重要风险提示

* 本项目是一个**研究工具**，不构成任何投资建议。回测表现 ≠ 实盘表现。
* **中信证券对个人客户没有公开的零售 REST API**。本框架通过可插拔 Broker 抽象层接入，实盘走 QMT/MiniQMT (`xtquant`) 或 easytrader 兜底，详见 [`docs/CITIC_TRADING.md`](docs/CITIC_TRADING.md)。
* **务必先用 `PaperBroker` 走通端到端流程**，确认订单、撤单、持仓查询全部符合预期，再切换实盘。
* 任何"破解 / 抓包券商 APP"的方案都属于违反 TOS，本项目不提供也不建议。

## 功能矩阵

| 模块 | 项 | 状态 |
| --- | --- | --- |
| 数据 | AKShare 日线下载 + Parquet 缓存 | ✅ |
| 数据 | CSI300 / CSI500 / SSE50 universe | ✅ |
| 数据 | 分钟线 | ⏳ |
| 回测 | 事件驱动引擎 (T+1、最小 100 股、佣金/印花税/过户费) | ✅ |
| 回测 | 多标的组合、ATR 止损 | ✅ |
| 回测 | 指标 (CAGR / Sharpe / Sortino / MaxDD / Calmar / MWR / stability_score) | ✅ |
| 回测 | 网格搜索 + walk-forward | ✅ |
| 策略 | DualMA + ATR 止损 | ✅ |
| 策略 | RSI + 布林带均值回归 | ✅ |
| 策略 | 动量轮动 (top-k) | ✅ |
| 策略 | 多因子选股 / 风险平价 | ⏳ |
| 实盘 | `PaperBroker` 模拟盘 | ✅ |
| 实盘 | `QMTBroker` (xtquant，需中信开通权限) | ✅ |
| 实盘 | `EasyTraderBroker` (同花顺独立下单兜底) | ✅ |
| 实盘 | 中信公开 REST API 直连 | ❗ 不存在 |

## 安装

需要 Python 3.11+。

```bash
pip install -r requirements.txt
```

可选实盘依赖手动安装 (见 `requirements.txt` 注释行)：

* `xtquant` — 由中信营业部提供 MiniQMT 安装包后从中导出。
* `easytrader` — `pip install easytrader`，仅在走兜底方案时需要。

## 快速上手 (4 步)

```bash
# 1) 下载一周 SSE50 日线 (秒级，验证环境)
python scripts/download_data.py --universe sse50 --start 2025-04-01 --end 2025-04-30 --limit 5

# 2) 跑一个最小回测 demo (见 docs/QUICKSTART.md)
python -c "import sys; sys.exit(0)"  # 占位，详细 demo 在 QUICKSTART

# 3) 跑策略搜索 smoke
python scripts/strategy_search.py --universe sse50 --start 2025-01-01 --end 2025-04-30 \
    --max-symbols 10 --strategies dual_ma --capitals 50000 \
    --out reports/smoke.json

# 4) 切到模拟盘
python -c "from trading.factory import make_broker; b = make_broker('paper', initial_cash=100000, price_feed=lambda s: 10.0); b.connect(); print(b.query_account())"
```

逐步说明见 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)。

## 推荐策略 (基于 100×CSI300，2020-01 ~ 2025-04 回测)

| 资金 | Sharpe | CAGR | MaxDD | Calmar | 月胜率 | 终值 |
|---|---|---|---|---|---|---|
| 2 万 | **1.47** | 39.3% | 27.9% | 1.41 | 58.7% | 116,922 |
| 5 万 | 1.29 | 34.5% | 27.1% | 1.27 | 58.7% | 241,969 |
| 10 万 | 1.21 | 32.8% | 30.7% | 1.07 | 57.1% | 452,318 |

**配置**：`DualMAStrategy(fast=5, slow=60, atr_stop_mult=2.0, position_pct=0.10, max_positions=10)`

为什么不是网格冠军 (`fast=5,slow=30,atr=3.0`，CAGR 47%)？因为后者 2025 YTD 亏损 17%，年内方差大；本推荐配置在 6 个自然年中最坏一年仅 -17%、2025 YTD 持平，**牛市抓得到，熊市少亏**——更符合"稳定收益"定义。完整对比、所有候选的逐年指标和复现脚本见 [`docs/STRATEGY_REPORT.md`](docs/STRATEGY_REPORT.md)。

## 模块概览

| 目录 | 职责 |
| --- | --- |
| `data_fetcher/` | AKShare 拉取、Parquet 缓存、指数成分股 |
| `backtest/` | 引擎、Portfolio、指标、grid_search、walk_forward |
| `strategies/` | `BaseStrategy` + 三个示例策略 + 共用指标 |
| `trading/` | `BaseBroker` 接口 + Paper / QMT / EasyTrader 实现 + factory |
| `scripts/` | `download_data.py`、`strategy_search.py` |
| `tests/` | pytest 单元测试 |

详细分层、扩展指南、不变量 → [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

## 实盘接入

**先 paper，再实盘**。流程：

1. 用 `make_broker('paper', initial_cash=..., price_feed=...)` 走通策略 → 订单 → 持仓查询闭环。
2. 阅读 [`docs/CITIC_TRADING.md`](docs/CITIC_TRADING.md) 了解 QMT 申请门槛 (≈ 50 万日均资产) 与 easytrader 兜底方案。
3. 阅读 [`docs/BROKER_INTERFACE.md`](docs/BROKER_INTERFACE.md) 了解 `BaseBroker` 契约。
4. `make_broker('qmt', ...)` 或 `make_broker('easytrader', ...)` 替换。同一份策略代码在回测、模拟、实盘共用 `BrokerOrder` 接口，无需改动。

## 虚拟环境 / 可视化 / 模拟盘

完整指南：[`docs/VENV_AND_VISUALIZATION.md`](docs/VENV_AND_VISUALIZATION.md)

```bash
# venv + 测试
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt matplotlib seaborn
.venv/Scripts/python.exe -m pytest tests/ -q                                 # 63 passed

# 对比与可视化
.venv/Scripts/python.exe scripts/build_comparison.py                          # 长表 + 排名
.venv/Scripts/python.exe scripts/visualize_results.py                         # 6 张 PNG -> reports/charts/

# 模拟盘
.venv/Scripts/python.exe scripts/paper_replay.py --max-symbols 20 --start 2025-01-01 --end 2025-04-30 --capital 50000   # 任何时间
.venv/Scripts/python.exe scripts/paper_live.py    --max-symbols 5 --bars 3                                              # A股交易时段
```

## 测试

```bash
python -m pytest
```

`tests/` 覆盖 fetcher、portfolio、engine (含 T+1、手数、费用)、metrics、策略与 grid_search。

## 项目结构

```text
china-astock-quant/
├── README.md                      <- 你正在读
├── README_EN.md                   <- English version
├── PLAN.md                        <- 设计与路线图
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE                        <- MIT
├── requirements.txt
├── data_fetcher/
│   ├── akshare_fetcher.py         <- fetch_daily / fetch_or_load / 缓存
│   └── universe.py                <- csi300 / csi500 / sse50
├── backtest/
│   ├── engine.py                  <- BacktestEngine, BacktestConfig, Order, Trade
│   ├── portfolio.py               <- 现金/持仓/T+1 锁定
│   ├── metrics.py                 <- cagr/sharpe/sortino/calmar/stability_score
│   ├── grid_search.py             <- run_search, SearchSpec
│   └── walk_forward.py            <- 滚动 OOS
├── strategies/
│   ├── base.py                    <- BaseStrategy
│   ├── _indicators.py             <- sma / ema / rsi / atr / bollinger
│   ├── dual_ma.py
│   ├── mean_reversion.py
│   └── momentum_rotation.py
├── trading/
│   ├── base_broker.py             <- BaseBroker, BrokerOrder, BrokerPosition
│   ├── paper_broker.py
│   ├── qmt_broker.py              <- xtquant 适配
│   ├── easytrader_broker.py       <- 同花顺独立下单兜底
│   └── factory.py                 <- make_broker(name, **cfg)
├── scripts/
│   ├── download_data.py           <- 拉取 universe 历史日线
│   ├── strategy_search.py         <- 网格搜索
│   ├── evaluate_winners.py        <- 子区间稳定性评估
│   ├── build_comparison.py        <- 对比表生成
│   ├── visualize_results.py       <- 6 张图表
│   ├── paper_replay.py            <- 模拟盘回放
│   └── paper_live.py              <- 模拟盘实时快照
├── docs/
│   ├── QUICKSTART.md
│   ├── ARCHITECTURE.md
│   ├── CITIC_TRADING.md
│   ├── BROKER_INTERFACE.md
│   ├── STRATEGY_REPORT.md
│   └── VENV_AND_VISUALIZATION.md
├── data/raw/{qfq,hfq,raw}/        <- Parquet 缓存 (gitignored)
├── reports/                       <- 搜索结果 .json + .md + charts/*.png
├── configs/                       <- (预留)
└── tests/                         <- 63 passed, 2 skipped (network)
```

## 已知限制

* **数据源单一**：仅 AKShare 日线，分钟线 / 复权除息 / 财务数据未接入；偶发限频需要 `--sleep` 缓冲。
* **回测撮合简化**：市价单按下一开盘价 + 滑点撮合，不模拟涨跌停封板、ST 摘牌、停牌；委托队列也不考虑挂单优先级。
* **股票池静态**：universe 取当前指数成分，未做指数成分历史回溯，存在轻微生存者偏差。
* **实盘门槛**：QMT 需中信开通权限 (≈ 50 万日均资产)；easytrader 依赖客户端 GUI，存在窗口/验证码失稳风险。
* **策略数量有限**：当前内置 3 个示例策略；用户需根据 `BaseStrategy` 自行扩展。

## 后续路线图

引用 [`PLAN.md`](PLAN.md) Phase 4-5：

* **Phase 4 — 实盘接口完善**：QMT 真实账户连接示例、回测 vs paper 一致性测试用例、订单状态回调持久化。
* **Phase 5 — 文档与交付**：参数化主入口 `main.py`、定时调度 (cron / Windows 任务计划) 示例、风控前置层 (单标的最大仓位、日内换手限制、单日亏损阈值)。

更多变更见 [`CHANGELOG.md`](CHANGELOG.md)。

## 贡献

欢迎贡献新策略、新券商适配、稳健性改进和文档修订。规范见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。报 bug 请附上完整命令、traceback、`python --version` 与 `pip freeze`。

## License

[MIT](LICENSE) © 2026 MisakaMikoto128

## 免责声明

本项目仅供学习研究使用，**不构成任何投资建议**。回测结果包含 look-ahead 偏差、生存者偏差、市场摩擦低估等多种风险因素；实盘表现可能显著低于回测。使用本框架进行实盘操作的所有风险由使用者自行承担。
