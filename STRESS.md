# Portfolio stress tests

Build the offline dashboard from a synced checkout.

```sh
uv run --locked --offline python -m quantlab dashboard --stress
```

Open the printed URL. To keep a private copy, add `--out ~/Downloads/quantlab-stress.html` with a new filename. No network, account, archive or provider files are needed. The exercise uses invented prices, shocks and execution assumptions. It cannot qualify historical inputs, select a winner or release a study.

## Read the comparison

Choose risk parity or minimum variance and compare it with equal weights or 80% SPY and 20% BIL. Each pair starts with $100,000 and follows the same returns, schedule, delay and rate assumptions. The comparison portfolios also rebalance when a schedule is selected. Choose **Buy and hold** to let all positions drift through a crisis. The walk-forward comparison schedules target updates every 63 returns.

1. Select **Equity crash**. Switch between **Net return** and **Drawdown** and use the slider or arrow keys to inspect individual closes. Net return is measured from starting cash. Drawdown is a negative percentage from the running high, including pre-entry cash. A positive drawdown gap in percentage points means the selected portfolio lost less at its own worst point. The two lows can occur on different dates.
2. Change **Crisis timing** to **Front-loaded**. Compare the recovery date and the outcome after a delayed rebalance. Select **Joint decline**. An **Open** loss means the path ends before wealth reaches the high preceding its deepest drawdown. Time since the trough is a lower bound. **Underwater** counts sessions from the latest prior high to recovery or the horizon, including the fall itself. Starting cash and the initial fill share the same session. A portfolio can recover from its worst loss and still finish below a later high. Check the final drawdown column separately.
3. Choose **Every 21 sessions**, switch from **Zero** to **Wide spreads** and add two sessions of delay. Compare the initial charge, later charges and compounded cost effect. The cost and delay effects add to the total change in ending wealth against the zero-cost scheduled path. Expand **Trade amounts and charges by fill** to compare both portfolios on every execution date.
4. Select **Walk-forward** and inspect training dates, decisions, scheduled entries, actual fills and both returns for each window. Scroll wide tables horizontally on small screens. Switch the portfolio between risk parity and minimum variance, then change the stability table’s lookback to compare targets on the same eight dates. The table does not retune the portfolios above it.

## Matched portfolios

The four rows share the same returns, trading calendar, costs, initial cash and delay. Select risk parity or minimum variance to change the portfolio. Select equal weight or 80/20 to change the benchmark. The table always covers the full path. Positive loss cushion means the portfolio's largest loss was smaller than the benchmark's. Both losses use their own peaks and troughs. The ETF gaps explain the net return difference in percentage points. Walk-forward intervals describe the mean daily difference in basis points per day.

The buttons below replay the selected pair at three cost settings with and without extra delay. Buy and hold has no later trade, so only three settings appear. Select a button to apply those costs and timing everywhere on the page. All bars use the same scale within the group and extend from zero. A change of settings resets period attribution to the full path.

Select **Walk-forward** to compare newly fitted targets and the original targets across 99 paired synthetic histories. The two bands use the same scale within each metric. The counts show how often refitting beats the selected benchmark on return, drawdown or both. The paired median below compares refit and frozen targets directly on each history. It can differ from subtracting the two displayed medians. Changing cost or delay reuses the same sampled blocks. These descriptive percentiles are separate from the conditional confidence intervals.

The [refit simulation](P8_REFIT.md) can also run separately with more draws. The [tax lot demo](P8_TAX_LOTS.md) uses a different fixed order ledger. The dashboard remains pretax.

## Trace a difference

The [ETF breakdown](P7_ATTRIBUTION.md) compares gains after trading costs. Bars to the right of center favor the portfolio. Bars to the left favor the benchmark. Each chart scales to the largest absolute contribution in the current selection. Expand the dollar table to see both sides.

In **Walk-forward**, select any of the eight period buttons to inspect its ETF return contributions and the targets that actually filled. Select it again for the full path. The buttons and bars use each portfolio’s own pre-trade opening balance for that period. The selected row is highlighted in the fill and window tables. A separate dollar comparison gives the contribution to the full-path gap on the original $100,000. Those measures can differ even in sign when the two portfolios enter a period with different balances. Changing scenarios or execution assumptions resets attribution to the full path.

The [confidence table](P7_CONFIDENCE.md) compares both allocation methods to the selected control. Its daily mean gap, joint interval and range after dropping each period are expressed in basis points per day. Check the selected method over 5-, 21- and 42-session blocks to see whether its interval crosses zero as the dependence assumption changes. The primary block stays at 21 sessions. Statistical comparisons are limited to walk-forward observations. Deterministic shocks do not provide independent samples.

## What the models assume

### Crisis paths

[Three deterministic scenarios](src/quantlab/crisis.py) each last 252 sessions. An equity selloff with a Treasury rally, an inflation shock with further tightening, and a joint stock and bond loss each have three phases. The dashboard lists every phase's cumulative asset returns. For a phase of N sessions with simple return R, the gradual path uses (1 + R)^(1/N) − 1 each day. The front-loaded path delivers half the log return in the first session, giving a first-day gross multiple of √(1 + R). The remaining N − 1 sessions share the other half equally. A buy-and-hold portfolio reaches the same phase endpoints under both timings. Recovery dates and rebalanced wealth can differ. Phases compound from the prior level. The inflation path expresses a nominal rate shock without an inflation index. Both paths omit random intraphase fluctuations. No probability or historical frequency is implied.

Each crisis uses the final scheduled targets fitted on the [synthetic research panel](src/quantlab/dashboard/builder.py) through October 7, 2024. The crisis begins separately from that panel. The portfolio can return to those fixed weights at 21 or 63 session intervals. No order is requested at the horizon.

### Rolling estimation and stability

[Walk-forward testing](src/quantlab/walk_forward.py) validates the synthetic XNYS panel and checks training availability at every decision. Training ends one close before scheduled execution. The optimizer uses 252 daily returns, a 60% cap per asset and 50% shrinkage toward a diagonal covariance matrix. On the original schedule, seven full 63-return windows and a final 58-return window cover 499 returns from the January 5, 2023 entry through December 31, 2024. Training windows overlap and can include earlier test observations once available. Scored returns never overlap.

The ledger carries wealth forward. The table shows actual holding periods. Each starts just before its own trade and runs through the next fill close before that trade’s costs. The last period ends with the final holdings still invested. Under a two-session delay, the first mix earns 65 returns and the last earns 56. The six intervening periods still contain 63 returns each. The original decision dates stay fixed. Multiplying the eight growth factors reproduces total net growth.

The stability grid fits both risk parity and minimum variance on 126 or 252 returns, with caps of 40%, 60% or 100% and covariance shrinkage of 0%, 50% or 100%. The mean and maximum distances compare each setting to the same method’s baseline on matching dates. Distance equals half the sum of absolute weight differences. Mean change measures the same distance between successive targets, excluding drift. Cap hits count the number of decisions where at least one weight reached the cap. Narrow ranges can reflect binding constraints.

### Execution

[Execution](src/quantlab/execution.py) solves for post-cost wealth and targets the resulting balance. Every buy and sell pays on its absolute traded dollar value. Rates below are invented basis points per leg.

| Profile | Commission | Slippage | SPY half spread | IEF half spread | BIL half spread |
|---|---:|---:|---:|---:|---:|
| Zero | 0 | 0 | 0 | 0 | 0 |
| Base | 0.2 | 1 | 0.5 | 1 | 0.5 |
| Wide spreads | 1 | 5 | 3 | 6 | 2 |

Entry is funded immediately. Later orders fill on schedule or two closes later. The engine queues outstanding orders and reports any beyond the horizon. Dashboard generation requires all scheduled orders to fill. Gross turnover sums absolute purchases and sales divided by pre-trade wealth at each fill, including entry. This differs from the one-way target distance above. The model assumes fractional holdings and full fills. It omits market impact, taxes and a terminal sale.

## Independent checks

The [exporter](src/quantlab/dashboard/stress.py) builds 432 crisis configurations and 24 walk-forward configurations. The main ledger solves for charges using Decimal arithmetic and the buy or sell direction of each trade. A second implementation tracks shares and prices in floating point and iterates on charges. It verifies timing, signed trades, holdings, fee components, wealth, turnover, drawdowns and fill-to-fill returns over 121,296 closes. Dollar comparisons use a tolerance of one millionth of a dollar and ratio checks use 1e-10. A disagreement stops export.

[Tests](tests/test_stress.py) reconstruct recovery dates from the exported balances and compare buy-and-hold phase endpoints to compounded asset returns. Additional tests change future prices, check inverse-volatility and inverse-variance weights, solve fees by bisection and confirm open losses. [Chrome tests](tests/browser/README.md) exercise both themes, keyboard and touch emulation. These checks verify the implementation. They cannot establish real-world resilience.
