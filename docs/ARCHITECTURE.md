# Architecture

本框架按"数据 → 策略 → 回测 → 实盘"四层划分，加上 `scripts/` 作为入口胶水层。每一层的依赖严格朝下，避免循环。

## 分层图

```text
+----------------------------------------------------------+
|                       scripts/                           |
|     download_data.py        strategy_search.py           |
+-----------------+-----------------------+----------------+
                  |                       |
                  v                       v
        +--------------------+   +-------------------------+
        |   data_fetcher/    |   |       backtest/         |
        | akshare_fetcher.py |   | engine / grid_search /  |
        |   universe.py      |   | walk_forward / metrics  |
        +---------+----------+   +-----------+-------------+
                  |                          |
                  | parquet cache            | uses StrategyContext
                  v                          v
                  +----+--------------+------+
                       |  strategies/ |
                       |  base.py +   |
                       |  3 examples  |
                       +------+-------+
                              |
                              | BrokerOrder (回测引擎自带)
                              v
                       +-------------+
                       |  trading/   |
                       | base_broker |
                       |  + paper /  |
                       |    qmt /    |
                       | easytrader  |
                       +-------------+
```

* `data_fetcher/` 完全独立；不 import 任何业务层。
* `strategies/` 只依赖 `backtest.engine` 里的 `Order` / `StrategyContext` (类型注解用 `TYPE_CHECKING` 隔离)。
* `backtest/` 不知道有实盘 broker；它自己有内部的 `Order`/`Trade` 结构。
* `trading/` 完全独立；通过形状一致的 `BrokerOrder` 让上层策略代码在回测 / 实盘共用。
* `scripts/` 是 CLI 胶水，不被任何模块 import。

## 各模块职责 (一句话)

| 模块 | 文件 | 职责 |
| --- | --- | --- |
| Data | `data_fetcher/akshare_fetcher.py` | 单票/批量日线拉取 + Parquet 增量缓存 + 重试 |
| Data | `data_fetcher/universe.py` | CSI300 / CSI500 / SSE50 成分股解析 |
| Backtest | `backtest/engine.py` | 事件驱动撮合 (T+1、最小 100 股、佣金/印花/过户/滑点) |
| Backtest | `backtest/portfolio.py` | 现金、持仓、T+1 锁定、可卖数量 |
| Backtest | `backtest/metrics.py` | CAGR / Sharpe / Sortino / MaxDD / Calmar / MWR / stability_score |
| Backtest | `backtest/grid_search.py` | 参数笛卡尔积扫描 + 多资金水位 + 排名 |
| Backtest | `backtest/walk_forward.py` | 训练窗 → 测试窗 滚动 OOS |
| Strategies | `strategies/base.py` | `BaseStrategy` 抽象 (`initialize` + `on_bar`) |
| Strategies | `strategies/_indicators.py` | sma / ema / rsi / atr / bollinger |
| Strategies | `strategies/{dual_ma,mean_reversion,momentum_rotation}.py` | 三个示例策略 |
| Trading | `trading/base_broker.py` | `BaseBroker` 抽象 + `BrokerOrder` / `BrokerPosition` / `AccountSnapshot` |
| Trading | `trading/paper_broker.py` | 内存模拟盘，实现完整 6 个抽象方法 |
| Trading | `trading/qmt_broker.py` | xtquant 适配，需中信开通 QMT |
| Trading | `trading/easytrader_broker.py` | 同花顺独立下单兜底 |
| Trading | `trading/factory.py` | `make_broker(name, **cfg)` 派发 |

## 关键数据流

```text
AKShare API ── fetch_or_load ──▶ data/raw/qfq/<sym>.parquet
                                          │
                                          ▼
            load_universe_data (filter by min_bars, align bdays)
                                          │
                                          ▼
                BacktestEngine(BacktestConfig, Strategy, data)
                                          │
                                  loop dates ─┐
                                              │  on each bar:
                                              │    release T+1
                                              │    fill pending orders
                                              │    strategy.on_bar() -> [Order]
                                              │    queue / round to lots
                                              │    record equity
                                              ▼
                              BacktestResult(equity_curve, trades, ...)
                                          │
                                          ▼
                metrics.* / stability_score / monthly_win_rate
                                          │
                                          ▼
              grid_search.run_search ── per-capital + overall ranking
                                          │
                                          ▼
              strategy_search.py ── reports/<ts>.json + .md
```

## 添加新策略 (5 步)

1. **新建文件** `strategies/my_strategy.py`，子类化 `BaseStrategy`。
2. **实现 `__init__`**：把超参 merge 到 `defaults`，调用 `super().__init__(**defaults)`，做参数边界校验 (例如 `position_pct` ∈ (0, 0.30])。
3. **实现 `on_bar(date, ctx) -> list[Order]`**：用 `ctx.history(symbol, lookback)` 取窗口，用 `ctx.position(symbol)` / `ctx.cash` / `ctx.equity` 决定下单；返回 `Order` 列表 (`from backtest.engine import Order`)。所有 `quantity` 必须是 100 的倍数。
4. **写测试** `tests/test_strategies.py`：构造一段合成行情，断言能产出至少一个 buy / sell；并跑一次 `BacktestEngine.run()` 不抛错。
5. **注册到搜索器**：在 `scripts/strategy_search.py` 的 `STRATEGY_REGISTRY` 字典里加一项 — 给 `cls`、`grid` (网格)、`fixed` (固定参数)、`filter` (可选合法性谓词，如 `lambda p: p["fast"] < p["slow"]`)；然后跑 `python scripts/strategy_search.py --strategies my_strategy ...`。

## 添加新 Broker (4 步)

1. **新建文件** `trading/my_broker.py`，子类化 `BaseBroker`。
2. **实现 6 个抽象方法**：`connect` / `disconnect` / `submit_order` / `cancel_order` / `query_orders` / `query_positions` / `query_account`。语义契约见 [`BROKER_INTERFACE.md`](BROKER_INTERFACE.md) — 业务错误 (现金不足、T+1 锁) 走"reject 不抛"，编程错误 (qty=0、缺 limit_price) 走异常。
3. **注册到 factory**：在 `trading/factory.py::make_broker` 里加 `if key == "my_broker": from trading.my_broker import MyBroker; return MyBroker(**cfg)`。
4. **比照 PaperBroker 自测**：用同一段下单脚本切 `make_broker('paper', ...)` ↔ `make_broker('my_broker', ...)`，断言订单 id 非空、买入后 `query_positions` 返回该标的、`query_account.total_assets ≈ cash + market_value`。

## 重要不变量

* **T+1**：当日买入的股票不能当日卖。`Portfolio.t_plus_1_locked` 在 `engine` 每个新 bar 头部 `release_t_plus_1()` 释放，`PaperBroker._PaperPos.locked_today` 通过 `available()` 过滤。任何新 broker 实现都必须保证 `available <= quantity` 且尊重 T+1。
* **100 股最小手数**：`BacktestConfig.lot_size = 100`。引擎在 `_round_lot()` 强制下取整，不足 100 股直接拒单。`PaperBroker.submit_order` 也校验 `quantity % 100 == 0`。
* **资金/仓位独立追踪**：`Portfolio.cash` 和 `Portfolio.positions` 在每笔 fill 后同步更新；`mark_to_market(prices)` 计算 equity = cash + Σ(qty × price)。回测和实盘各自维护，不共享状态。
* **回测 vs 实盘共用 BrokerOrder 接口的好处**：`Order` (回测内部) 与 `BrokerOrder` (实盘) 形状一致 (symbol/side/quantity/order_type/limit_price)；策略产出的指令对象只需做轻量 dataclass 转换即可投递到任意 broker。这意味着同一份 `on_bar` 写完就能在三层 (回测 / paper / 真实 QMT) 复用，唯一差别是上游撮合 vs 下游下单。
* **Symbol 公共 API 是 6 位无后缀**：所有面向用户的接口 (`fetch_daily`、`PaperBroker.submit_order`) 都吃 `"600000"` / `"000001"`；只有 xtquant 适配层会调 `normalize_symbol_for_xtquant` 加 `.SH`/`.SZ`。
* **失败模式**：`fetch_or_load` 失败抛异常但 `fetch_daily_batch` 吞错为空 DataFrame；`grid_search._evaluate_one` 把策略构造异常和回测异常都收敛成 0 指标行 (`error` 列存原因)，避免单格失败拖垮整轮搜索。
