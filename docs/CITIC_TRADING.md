# 中信证券实盘对接指南

本指南面向使用本框架、并在中信证券 (CITIC Securities) 持有 A 股账户的用户。中信证券**没有**面向零售客户的公开 REST API，因此实盘下单必须依赖第三方桥接方案。本文给出三条可行路径，并明确列出各自的代价、门槛与坑。

---

## 1. 现实约束

中信证券零售端**无开放 API**，券商不会给个人用户发 token。能做实盘的只有以下三类：

| 方案 | 是否官方授权 | 门槛 | 稳定性 | 速度 | 推荐度 |
| --- | --- | --- | --- | --- | --- |
| A. QMT (迅投 MiniQMT + xtquant) | 由券商开通 | 账户日均资产 ≈ ≥ 50 万，需向客户经理申请 | 高 (官方支持) | 毫秒级 | ★★★★★ 推荐 |
| B. easytrader + 同花顺独立下单 | 非官方，模拟键鼠 | 零门槛 | 低 (受窗口/验证码影响) | 秒级 | ★★ 兜底 |
| C. PaperBroker 模拟盘 | 不下真实单 | 无 | 高 | 实时 | 必走，作为前置阶段 |

> 任何"破解 / 抓包券商 APP"的方案都属于违反 TOS，本框架不提供也不建议。

---

## 2. 方案 A：QMT (推荐)

QMT (Quant Money Tool) 是迅投 (thinktrader) 提供的一套桌面量化客户端，多家券商 (中信、华泰、国金、银河等) 都基于它给高净值客户开通量化交易接口。Python 端通过 `xtquant` 库与桌面 MiniQMT 进程通信。

### 2.1 申请条件

* 中信证券普通账户，**日均资产通常要求 ≥ 50 万人民币** (各地营业部口径略有差异，以营业部最终批复为准)。
* 通过中信证券 APP / 客户经理 / 营业部柜台申请"量化交易权限 / QMT 权限"。
* 部分营业部要求签署量化交易补充协议、提交策略说明。

### 2.2 申请流程 (典型路径)

1. 联系开户营业部的客户经理，说明要申请 **QMT 量化交易权限**。
2. 提交申请表 + 补充协议，等待审核 (通常 1–5 个工作日)。
3. 审核通过后，客户经理会发送 **MiniQMT 安装包下载链接 / 账号密码**。
4. 安装后首次登录会下发交易权限到该终端。

如果客户经理告知该营业部不支持 QMT，可以走中信证券官网的"量化交易"专区或直接换签到支持的营业部。

### 2.3 安装 MiniQMT

1. 从客户经理给的渠道下载安装包 (一般是 `MiniQMT 中信证券版.exe` 之类)。请勿从来历不明的网盘下载。
2. 默认安装路径示例：`D:\国金QMT交易端\userdata_mini` 或 `C:\中信QMT\userdata_mini`。**记住这个 `userdata_mini` 完整路径，后面 Python 端要用。**
3. 启动客户端，使用资金账号登录；首次登录可能要求设置交易密码、绑定终端。
4. 在客户端中确认能看到资金、持仓数据。

### 2.4 获取并安装 xtquant

`xtquant` 是 MiniQMT 自带的 Python SDK：

```powershell
# 客户端目录下通常有 bin.x64\Lib\site-packages\xtquant
# 把这个 xtquant 文件夹复制到你的 Python 环境的 site-packages 下：
$src = "C:\中信QMT\bin.x64\Lib\site-packages\xtquant"
$dst = (python -c "import site; print(site.getsitepackages()[0])")
Copy-Item -Recurse -Force $src $dst
```

如果客户端里找不到 `xtquant`，去迅投官网 thinktrader.net 的"下载中心"找最新版 SDK，或者向客户经理索要。**注意 xtquant 版本必须与 MiniQMT 版本一致**，否则会出现接口签名不匹配的诡异报错。

验证安装：

```powershell
python -c "from xtquant import xtdata; print(xtdata.get_trading_dates('SH', count=5))"
```

### 2.5 在本框架中使用 QMTBroker

```python
from trading.factory import make_broker

broker = make_broker(
    "qmt",
    account_id="123456789",                   # 资金账号
    mini_qmt_path=r"C:\中信QMT\userdata_mini",   # userdata_mini 完整路径
    # session_id 可不传，框架会随机生成
)
broker.connect()
print(broker.query_account())

from trading.base_broker import BrokerOrder
order = BrokerOrder(symbol="000001", side="buy", quantity=100, order_type="limit", limit_price=10.50)
oid = broker.submit_order(order)
print("order id:", oid)
```

### 2.6 常见问题

* `connect failed rc=-1`：MiniQMT 客户端没启动，或路径错了；先确保桌面客户端登录成功。
* `subscribe failed`：账号被另一个 session 占用，换一个 `session_id` 或重启客户端。
* 下单返回 0：MiniQMT 自身被拒单 (停牌、涨跌停、风控)，看 MiniQMT 客户端日志窗口。

---

## 3. 方案 B：easytrader + 同花顺独立下单 (兜底)

适用于 **不满足 QMT 申请条件** 的小资金账户。原理是用 `easytrader` 操控桌面下单软件 (同花顺独立下单 / 银河客户端) 的窗口与控件，相当于自动化键鼠。

> easytrader **没有官方中信证券适配器**。可行的桥接方式是：用同花顺独立下单程序，登录时选择"中信证券"作为券商接入。

### 3.1 安装步骤

1. 下载安装"**同花顺独立下单程序**" (注意是独立下单，不是普通同花顺行情软件)。可在同花顺官网搜索"独立下单"；该程序支持多家券商。
2. 启动后选择中信证券作为券商，填入资金账号 / 密码 / 交易密码 / 验证码登录。
3. 安装 easytrader：
   ```powershell
   pip install easytrader
   ```
4. 准备配置文件 `ths.json`：
   ```json
   {
     "user": "你的资金账号",
     "password": "交易密码",
     "exe_path": "C:\\同花顺独立下单\\xiadan.exe"
   }
   ```

### 3.2 在本框架中使用

```python
from trading.factory import make_broker
from trading.base_broker import BrokerOrder

broker = make_broker(
    "easytrader",
    client_type="ths",
    config_path=r"C:\path\to\ths.json",
    exe_path=r"C:\同花顺独立下单\xiadan.exe",
)
broker.connect()

# easytrader 不支持市价单，必须给 limit_price
order = BrokerOrder(symbol="000001", side="buy", quantity=100, order_type="limit", limit_price=10.50)
broker.submit_order(order)
print(broker.query_positions())
```

### 3.3 注意事项 (重要)

* **窗口必须前置 / 不能最小化**，否则点击会丢失。建议放副屏。
* 登录时遇到验证码会失败；同花顺独立下单偶尔会弹窗。
* 风控弹窗、行情断线弹窗都会卡住 easytrader。
* 自动化下单可能违反券商客户协议 (TOS)，封号风险自担。**生产环境慎用**。
* 不能开杀毒 / 不能开输入法状态栏挡住下单窗口；很多机器需要关闭 UAC、缩放设为 100%。
* 调用 `today_entrusts` / `position` 实际走的是软件界面表格，遇到分页或排序变化可能数据不全。

如果同花顺独立下单跑不通，可以试 `client_type="yh_client"` (银河证券客户端，前提是用户有银河账户) 或 `client_type="ht_client"` (海通)。**这些客户端无法登录中信账户**，请勿期望直接用银河客户端去下中信的单。

---

## 4. 方案 C：PaperBroker 模拟盘 (必经阶段)

在接真实券商前，**强烈建议先用 PaperBroker 跑 4-8 周**：相同策略、实时行情、虚拟账户。

```python
from trading.factory import make_broker
from trading.base_broker import BrokerOrder

# 接入你自己的实时行情源；这里用 lambda 占位
def live_price(symbol: str) -> float:
    # 接 data_fetcher.live 模块，返回最新成交价
    return 10.0

broker = make_broker("paper", initial_cash=1_000_000, price_feed=live_price)
broker.connect()
broker.submit_order(BrokerOrder(symbol="000001", side="buy", quantity=100, order_type="market"))
print(broker.query_account())
```

PaperBroker 复用与回测相同的费率与 T+1 锁仓约束 (印花税 0.05% 卖出收取，佣金 0.025% 双边、最低 5 元，沪市过户费 0.001%)。

---

## 5. 常见 A 股交易规则提醒

| 规则 | 说明 |
| --- | --- |
| **T+1** | 当日买入的股票当日不可卖出，次个交易日方可卖出。可转债、ETF 多为 T+0。 |
| **印花税** | 卖出方按 0.05% 单边收取 (买入不收)。 |
| **佣金** | 中信证券默认万 2.5，最低 5 元 / 笔；可向客户经理申请下调。 |
| **过户费** | 沪市股票 0.001% 双边；深市免收。 |
| **最小手数** | 买入最小 100 股 (1 手) 且为 100 整数倍；卖出最后零股可一次性卖出。 |
| **申报价格档位** | A 股最小价格变动 0.01 元；申报价格不能超过现价 ± 10% (创业板/科创板 ± 20%) 涨跌停限制。 |
| **集合竞价** | 9:15-9:25 集合竞价，9:30 开盘，11:30 午休，13:00-15:00 下午，14:57-15:00 收盘集合竞价。 |
| **新股** | 中签后系统自动扣款，不需要主动下单。 |

---

## 6. 推荐工作流

1. **第 1-2 周**：本地回测 + PaperBroker 单元测试，跑通策略 → 信号 → 下单链路。
2. **第 3-8 周**：PaperBroker 接实时行情，模拟盘运行 4-8 周；记录滑点、手续费、信号衰减。
3. **第 9 周起**：
   * 满足 QMT 申请条件 → 方案 A，先用最小仓位 (1-2 手) 跑 2 周。
   * 否则 → 方案 B，先用最小仓位、严格人工监控，跑 2 周。
4. 任何方案都要做：日终对账 (broker.query_account vs 本地账本)、断网重连、风控止损上限。

> 警告：上线实盘前确保策略代码冻结、订阅了交易日历、配置了"未平仓 / 持仓 / 现金"三项熔断阈值。
