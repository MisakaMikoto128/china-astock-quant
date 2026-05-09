# 5 分钟快速上手

本文带你从零跑通：**装环境 → 拉数据 → 跑回测 → 跑搜索 → 看报告 → 走模拟盘**。每步给出可粘贴执行的命令与期望输出片段。

---

## 1. 准备环境

```bash
python --version            # 期望 3.11+
pip install -r requirements.txt
```

期望输出片段：

```text
Python 3.11.x
Successfully installed akshare-... pandas-... ...
```

---

## 2. 下载 SSE50 一周日线 (小样本，秒级)

只取 5 只票，4 月份日线，验证网络与缓存目录写权限。

```bash
python scripts/download_data.py --universe sse50 \
    --start 2025-04-01 --end 2025-04-30 --limit 5
```

期望输出片段：

```text
[download_data] universe=sse50
[download_data] resolved 5 symbols; downloading 2025-04-01 -> 2025-04-30 adjust=qfq
[1/5] 600000 rows=...
[2/5] 600036 rows=...
...
[download_data] done in X.Ys; ok=5 fail=0
```

数据落盘位置：`data/raw/qfq/<symbol>.parquet`。

---

## 3. 跑一个 dual_ma 回测 demo

把以下代码保存为 `demo.py` 或直接用 `python -c`，加载刚下载的 5 只票：

```python
from backtest.engine import BacktestConfig, BacktestEngine
from backtest.metrics import sharpe
from backtest.grid_search import load_universe_data
from data_fetcher.akshare_fetcher import RAW_DIR
from strategies.dual_ma import DualMAStrategy

# 复用缓存里的所有票
universe = sorted(p.stem for p in (RAW_DIR / "qfq").glob("*.parquet"))[:5]
data = load_universe_data(universe, "2025-04-01", "2025-04-30", min_bars=10)

cfg = BacktestConfig(initial_cash=100_000)
strat = DualMAStrategy(fast=5, slow=10, atr_window=5, atr_stop_mult=2.0,
                      max_positions=3, position_pct=0.20)
result = BacktestEngine(cfg, strat, data).run()

print(f"final_equity={result.final_equity:.2f}")
print(f"sharpe={sharpe(result.equity_curve):.3f}")
print(f"trades={len(result.trades)}")
```

运行：

```bash
python demo.py
```

期望输出片段 (数据极少，指标本身意义不大，验证流程跑通即可)：

```text
final_equity=100000.00
sharpe=0.000
trades=0
```

> 真正有意义的回测请把日期范围拉到 2-5 年。

---

## 4. 跑策略搜索 smoke

10 只票、4 个月、单一策略 `dual_ma`、单一资金水位，验证 `grid_search` 闭环：

```bash
python scripts/strategy_search.py \
    --universe sse50 \
    --start 2025-01-01 --end 2025-04-30 \
    --max-symbols 10 \
    --strategies dual_ma \
    --capitals 50000 \
    --out reports/smoke.json
```

期望日志片段：

```text
INFO strategy_search resolved universe of 10 symbols
INFO strategy_search loaded N symbols with sufficient history
INFO strategy_search === running strategy: dual_ma ===
INFO strategy_search wrote JSON report -> .../reports/smoke.json
INFO strategy_search wrote markdown report -> .../reports/smoke.md
```

---

## 5. 查看结果文件

```bash
ls reports/
# smoke.json   smoke.md
```

打开 `reports/smoke.md`，包含：

* `## Configuration` — universe / 区间 / 资金水位
* `## Strategy: dual_ma` — 最佳参数 + 各资金 top-5 表格
* `## Overall Best Configuration` — 跨策略综合冠军 + 推荐建议

具体数值请查看 (填写自最新 `reports/full_search.md`)。

---

## 6. 模拟盘下单流程

走一遍 `PaperBroker` 的 `connect → submit_order → query_*` 闭环：

```python
from trading.factory import make_broker
from trading.base_broker import BrokerOrder

# price_feed 在真实使用中应取最新行情；这里用常量演示
broker = make_broker(
    "paper",
    initial_cash=100_000,
    price_feed=lambda symbol: 10.0,
)
broker.connect()

oid = broker.submit_order(
    BrokerOrder(symbol="600000", side="buy", quantity=200,
                order_type="limit", limit_price=10.0)
)
print("order id:", oid)

print("orders:", broker.query_orders())
print("positions:", broker.query_positions())
print("account:", broker.query_account())

broker.disconnect()
```

期望输出片段：

```text
order id: paper-xxxxxxxxxxxx
orders: [{'broker_order_id': 'paper-...', 'symbol': '600000', 'side': 'buy',
          'quantity': 200, ..., 'status': 'filled', ...}]
positions: [BrokerPosition(symbol='600000', quantity=200, available=0, ...)]
account: AccountSnapshot(cash_available=..., total_assets=100000.0, ...)
```

注意：当日买入次日才 `available > 0` (T+1)。

---

## 7. 接实盘前必读

* [`docs/CITIC_TRADING.md`](CITIC_TRADING.md) — 中信开通 QMT 权限的现实门槛、MiniQMT 安装、`xtquant` 连接示例；以及 easytrader 兜底方案的局限。
* [`docs/BROKER_INTERFACE.md`](BROKER_INTERFACE.md) — `BaseBroker` 的契约：异常处理约定、symbol 命名、订单类型支持矩阵。
* 实盘前的检查清单：模拟盘 ≥ 1 周流畅、风控限额已配置、断网/重连测试通过、订单/成交日志落盘。
