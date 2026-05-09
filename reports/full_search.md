# Strategy Search Report — 20260504_234326

## Configuration

- universe: `csi300`
- range: `2020-01-01` to `2025-04-30`
- max_symbols: 100
- capitals: 20000,50000,100000
- strategies: dual_ma,mean_reversion,momentum_rotation

## Strategy: `dual_ma`

- best params (mean stability across capitals): `atr_stop_mult=3.0,fast=5,slow=30`
- mean stability score: 0.535, mean sharpe: 1.237, mean cagr: 44.36%, mean max_dd: 28.48%

### Top 5 @ capital 20000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| atr_stop_mult=3.0,fast=5,slow=30 | 0.575 | 1.329 | 47.35% | 27.43% | 1.726 | 65.08% | 1176 | 157579 |
| atr_stop_mult=2.0,fast=5,slow=60 | 0.532 | 1.466 | 39.32% | 27.94% | 1.407 | 58.73% | 733 | 116922 |
| atr_stop_mult=3.0,fast=5,slow=60 | 0.527 | 1.398 | 39.50% | 28.06% | 1.408 | 60.32% | 737 | 117723 |
| atr_stop_mult=2.0,fast=5,slow=30 | 0.526 | 1.290 | 46.44% | 36.44% | 1.274 | 66.67% | 1225 | 152455 |
| atr_stop_mult=3.0,fast=10,slow=30 | 0.434 | 1.094 | 23.69% | 23.46% | 1.010 | 69.84% | 945 | 62050 |

### Top 5 @ capital 50000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| atr_stop_mult=3.0,fast=5,slow=30 | 0.562 | 1.289 | 47.94% | 28.64% | 1.674 | 63.49% | 1208 | 402430 |
| atr_stop_mult=2.0,fast=5,slow=30 | 0.542 | 1.342 | 49.69% | 37.23% | 1.334 | 65.08% | 1227 | 428369 |
| atr_stop_mult=2.0,fast=5,slow=60 | 0.486 | 1.295 | 34.46% | 27.06% | 1.274 | 58.73% | 786 | 241969 |
| atr_stop_mult=3.0,fast=5,slow=60 | 0.483 | 1.282 | 34.68% | 29.07% | 1.193 | 61.90% | 780 | 244124 |
| atr_stop_mult=2.0,fast=10,slow=30 | 0.482 | 1.221 | 30.51% | 23.80% | 1.282 | 65.08% | 1079 | 206404 |

### Top 5 @ capital 100000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| atr_stop_mult=2.0,fast=5,slow=30 | 0.528 | 1.283 | 46.53% | 36.53% | 1.274 | 68.25% | 1221 | 764801 |
| atr_stop_mult=3.0,fast=5,slow=30 | 0.467 | 1.093 | 37.79% | 29.36% | 1.287 | 58.73% | 1218 | 551320 |
| atr_stop_mult=2.0,fast=5,slow=60 | 0.447 | 1.205 | 32.77% | 30.67% | 1.068 | 57.14% | 780 | 452318 |
| atr_stop_mult=2.0,fast=20,slow=30 | 0.424 | 1.109 | 26.31% | 22.10% | 1.190 | 52.38% | 1085 | 346909 |
| atr_stop_mult=3.0,fast=20,slow=30 | 0.423 | 1.040 | 25.31% | 20.66% | 1.225 | 55.56% | 997 | 332500 |


## Strategy: `mean_reversion`

- best params (mean stability across capitals): `bb_mult=2.5,rsi_oversold=25,time_stop_days=5`
- mean stability score: 0.110, mean sharpe: 0.274, mean cagr: 1.06%, mean max_dd: 8.71%

### Top 5 @ capital 20000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| bb_mult=2.5,rsi_oversold=25,time_stop_days=5 | 0.120 | 0.364 | 1.29% | 6.09% | 0.212 | 23.81% | 186 | 21414 |
| bb_mult=2.0,rsi_oversold=25,time_stop_days=10 | 0.070 | -0.168 | -1.34% | 14.11% | -0.095 | 34.92% | 350 | 18610 |
| bb_mult=1.5,rsi_oversold=30,time_stop_days=15 | 0.067 | -0.797 | -7.97% | 43.02% | -0.185 | 33.33% | 681 | 12849 |
| bb_mult=2.0,rsi_oversold=25,time_stop_days=15 | 0.067 | -0.022 | -0.46% | 14.03% | -0.032 | 33.33% | 326 | 19520 |
| bb_mult=2.5,rsi_oversold=25,time_stop_days=15 | 0.066 | 0.038 | 0.06% | 10.24% | 0.006 | 30.16% | 168 | 20062 |

### Top 5 @ capital 50000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| bb_mult=2.5,rsi_oversold=25,time_stop_days=5 | 0.118 | 0.297 | 1.23% | 9.86% | 0.125 | 31.75% | 281 | 53360 |
| bb_mult=1.5,rsi_oversold=30,time_stop_days=15 | 0.089 | -0.843 | -9.91% | 50.78% | -0.195 | 44.44% | 899 | 28686 |
| bb_mult=1.5,rsi_oversold=25,time_stop_days=10 | 0.083 | -0.527 | -4.92% | 32.65% | -0.151 | 41.27% | 610 | 38216 |
| bb_mult=1.5,rsi_oversold=25,time_stop_days=15 | 0.083 | -0.481 | -4.92% | 34.47% | -0.143 | 41.27% | 548 | 38212 |
| bb_mult=2.5,rsi_oversold=30,time_stop_days=15 | 0.079 | -0.596 | -5.41% | 29.58% | -0.183 | 39.68% | 483 | 37184 |

### Top 5 @ capital 100000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| bb_mult=2.5,rsi_oversold=25,time_stop_days=5 | 0.093 | 0.161 | 0.65% | 10.17% | 0.064 | 31.75% | 316 | 103526 |
| bb_mult=1.5,rsi_oversold=25,time_stop_days=15 | 0.086 | -0.564 | -6.19% | 39.48% | -0.157 | 42.86% | 591 | 71176 |
| bb_mult=1.5,rsi_oversold=25,time_stop_days=10 | 0.086 | -0.582 | -6.08% | 36.98% | -0.165 | 42.86% | 667 | 71592 |
| bb_mult=1.5,rsi_oversold=30,time_stop_days=10 | 0.086 | -1.101 | -13.08% | 58.36% | -0.224 | 42.86% | 1163 | 47395 |
| bb_mult=2.5,rsi_oversold=30,time_stop_days=15 | 0.079 | -0.651 | -6.87% | 35.74% | -0.192 | 39.68% | 540 | 68456 |


## Strategy: `momentum_rotation`

- best params (mean stability across capitals): `lookback=30,rebalance_days=10,top_k=5`
- mean stability score: 0.514, mean sharpe: 1.207, mean cagr: 61.09%, mean max_dd: 47.01%

### Top 5 @ capital 20000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| lookback=30,rebalance_days=10,top_k=5 | 0.514 | 1.215 | 59.13% | 45.14% | 1.310 | 60.32% | 635 | 237309 |
| lookback=60,rebalance_days=10,top_k=3 | 0.466 | 1.095 | 42.04% | 36.57% | 1.150 | 60.32% | 283 | 129596 |
| lookback=120,rebalance_days=40,top_k=5 | 0.464 | 1.092 | 50.94% | 44.69% | 1.140 | 52.38% | 135 | 179113 |
| lookback=60,rebalance_days=10,top_k=5 | 0.463 | 1.108 | 44.72% | 46.80% | 0.955 | 65.08% | 427 | 143154 |
| lookback=30,rebalance_days=10,top_k=3 | 0.455 | 1.097 | 41.56% | 43.68% | 0.952 | 65.08% | 395 | 127302 |

### Top 5 @ capital 50000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| lookback=60,rebalance_days=10,top_k=5 | 0.542 | 1.272 | 69.25% | 48.80% | 1.419 | 65.08% | 489 | 823983 |
| lookback=30,rebalance_days=10,top_k=5 | 0.512 | 1.201 | 61.29% | 47.95% | 1.278 | 61.90% | 695 | 637448 |
| lookback=30,rebalance_days=10,top_k=3 | 0.484 | 1.150 | 47.21% | 44.54% | 1.060 | 65.08% | 445 | 392031 |
| lookback=60,rebalance_days=10,top_k=3 | 0.481 | 1.116 | 46.21% | 40.00% | 1.155 | 61.90% | 307 | 377977 |
| lookback=30,rebalance_days=20,top_k=3 | 0.476 | 1.062 | 42.50% | 31.53% | 1.348 | 57.14% | 291 | 329630 |

### Top 5 @ capital 100000

| params | stability | sharpe | cagr | max_dd | calmar | mwr | trades | final_eq |
|---|---|---|---|---|---|---|---|---|
| lookback=30,rebalance_days=10,top_k=5 | 0.515 | 1.204 | 62.85% | 47.94% | 1.311 | 61.90% | 721 | 1342001 |
| lookback=30,rebalance_days=10,top_k=3 | 0.482 | 1.141 | 47.86% | 44.54% | 1.075 | 63.49% | 461 | 802543 |
| lookback=60,rebalance_days=10,top_k=3 | 0.479 | 1.112 | 46.70% | 41.23% | 1.133 | 61.90% | 313 | 769648 |
| lookback=30,rebalance_days=20,top_k=3 | 0.476 | 1.060 | 43.38% | 32.52% | 1.334 | 57.14% | 299 | 681278 |
| lookback=60,rebalance_days=10,top_k=5 | 0.454 | 1.068 | 45.58% | 48.59% | 0.938 | 63.49% | 501 | 738771 |


## Overall Best Configuration

- strategy: **dual_ma**
- params: `atr_stop_mult=3.0,fast=5,slow=30`
- mean stability score: 0.535
- mean sharpe: 1.237
- mean cagr: 44.36%
- mean max_dd: 28.48%
- mean calmar: 1.563
- mean monthly win rate: 62.43%

### Recommendation

Based on the search, the **dual_ma** strategy with parameters `atr_stop_mult=3.0,fast=5,slow=30` produced the highest mean stability score (0.535) across the tested capital tiers. Before live deployment, run a walk-forward validation on this configuration to confirm out-of-sample robustness; the in-sample stability score combines normalized Sharpe, Calmar, monthly win rate, and CAGR, so a strong score suggests broad-spectrum performance rather than reliance on a single dimension.
