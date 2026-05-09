# Broker Interface (developer notes)

## Contract

All brokers implement `trading.base_broker.BaseBroker`. The interface is intentionally narrow:

| Method | Required behaviour |
| --- | --- |
| `connect()` | Establish session. Raise `RuntimeError` with a clear message if the optional dependency is missing. |
| `disconnect()` | Idempotent. Must not raise on already-disconnected state. |
| `submit_order(BrokerOrder) -> str` | Returns a broker-side order id (string). Reject (do not raise) for business errors (insufficient cash, T+1 lock); raise for programmer errors (zero quantity, missing limit price when required). |
| `cancel_order(broker_order_id) -> bool` | Returns False if the order is unknown or already terminal. |
| `query_orders(status=None) -> list[dict]` | Each dict at minimum has `broker_order_id`, `symbol`, `side`, `quantity`, `status`. |
| `query_positions() -> list[BrokerPosition]` | Skip zero-quantity rows. `available` honours T+1. |
| `query_account() -> AccountSnapshot` | `total_assets == cash_available + market_value` (broker-reported truth wins on mismatch). |

### Symbol convention

* Public API: 6-digit string, no exchange suffix (`"000001"`, `"600000"`).
* xtquant adapters use `normalize_symbol_for_xtquant()` to add the `.SH` / `.SZ` suffix.

### Order types

* `market` — broker chooses the most aggressive market-eligible price type. `limit_price` is ignored.
* `limit` — `limit_price` is mandatory.

EasyTraderBroker does not portably support market orders; callers must always pass a `limit_price`.

## Adding a new broker

1. Subclass `BaseBroker`. Implement all seven abstract methods.
2. Wrap any third-party imports in `try/except` so the module remains importable without the dep.
3. Inside `connect()`, raise `RuntimeError` with a one-line install pointer if the dep is missing.
4. Add a branch in `trading.factory.make_broker` (lazy-import inside the branch).
5. Add a docstring-free type-hinted public surface; logging, no print.
6. Validate against the `PaperBroker` test pattern (see below) plus a hand-run live smoke test.

## Testing

`PaperBroker` is the reference implementation for tests:

```python
from trading.factory import make_broker
from trading.base_broker import BrokerOrder

prices = {"000001": 10.0}
broker = make_broker("paper", initial_cash=100_000, price_feed=lambda s: prices[s])
broker.connect()
oid = broker.submit_order(BrokerOrder("000001", "buy", 100, "market"))
assert broker.query_account().total_assets > 0
```

Use it as a stand-in for live brokers in CI; it mirrors A-share T+1, lot-size, and fee rules.

## Layering

```
strategies/  --signals-->  execution-router (TBD)  --orders-->  trading.BaseBroker
```

Brokers do **not** import from `data_fetcher`, `backtest`, or `strategies`. The fee model is duplicated locally in `paper_broker.py` to keep `trading/` self-contained.
