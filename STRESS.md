# Portfolio stress tests

Build the offline dashboard from a synced checkout.

```sh
uv run --locked --offline python -m quantlab dashboard --stress
```

Open the printed URL. To keep a private copy, add `--out ~/Downloads/quantlab-stress.html` with a new filename. No network, account, archive or provider files are needed. The exercise uses invented prices, shocks and execution assumptions. It cannot qualify historical inputs, select a winner or release a study.

## Read the comparison

Choose risk parity or minimum variance and compare it with equal weights or 80% SPY and 20% BIL. Each pair starts with $100,000 and follows the same returns, schedule, delay and rate assumptions. The comparison portfolios also rebalance when a schedule is selected. Choose **Buy and hold** to let all positions drift through a crisis. The walk-forward comparison always resets targets every 63 returns.

1. Select **Equity crash**. Switch between **Net return** and **Drawdown** and use the slider or arrow keys to inspect individual closes. Net return is measured from starting cash. Drawdown is a negative percentage from the running high, including pre-entry cash. A positive drawdown gap in percentage points means the selected portfolio lost less at its own worst point. The two lows can occur on different dates.
2. Select **Joint decline**. An **Open** loss means the path ends before wealth reaches the high preceding its deepest drawdown. Time since the trough is a lower bound. A portfolio can recover from its worst loss and still finish below a later high. Check the final drawdown column separately.
3. Switch from **Zero** to **Wide spreads** and add two sessions of delay. Compare the initial charge, later charges and compounded cost effect. The cost and delay effects add to the total change in ending wealth against the zero-cost scheduled path.
4. Select **Walk-forward** and inspect training dates, decisions, scheduled entries, actual fills and both returns for each window. Scroll wide tables horizontally on small screens. In **Risk parity stability**, change the lookback to compare targets on the same eight dates. The table does not retune the portfolios above it.

## What the models assume

### Crisis paths

[Three deterministic paths](src/quantlab/crisis.py) each last 252 sessions. An equity selloff with a Treasury rally, an inflation shock with further tightening, and a joint stock and bond loss each have three phases. The dashboard lists every phase's cumulative asset returns. A phase of length N with simple return R uses the constant daily return (1 + R)^(1/N) − 1. Phases compound from the prior level. The inflation path expresses a nominal rate shock without an inflation index. Smooth paths omit intraphase volatility. No probability or historical frequency is implied.

Each crisis uses the final scheduled targets fitted on the [synthetic research panel](src/quantlab/dashboard/builder.py) through October 7, 2024. The crisis begins separately from that panel. The portfolio can return to those fixed weights at 21 or 63 session intervals. No order is requested at the horizon.

### Rolling estimation and stability

[Walk-forward testing](src/quantlab/walk_forward.py) validates the synthetic XNYS panel and checks training availability at every decision. Training ends one close before scheduled execution. The optimizer uses 252 daily returns, a 60% cap per asset and 50% shrinkage toward a diagonal covariance matrix. Seven full 63-return windows and a final 58-return window cover 499 returns from the January 5, 2023 entry through December 31, 2024. Training windows overlap and can include earlier test observations once available. Scored returns never overlap.

The ledger carries wealth forward. The old holdings earn through the fill close. The first window includes opening costs. A trade charged at a shared boundary affects the ending window. A delayed fill inside the following window affects that window. Multiplying the window growth factors reproduces total net growth.

The stability grid fits risk parity on 126 or 252 returns, with caps of 40%, 60% or 100% and covariance shrinkage of 0%, 50% or 100%. The mean and maximum distances compare each setting to the baseline on matching dates. Distance equals half the sum of absolute weight differences. Mean change measures the same distance between successive targets, excluding drift. Narrow ranges can reflect binding constraints.

### Execution

[Execution](src/quantlab/execution.py) solves for post-cost wealth and targets the resulting balance. Every buy and sell pays on its absolute traded dollar value. Rates below are invented basis points per leg.

| Profile | Commission | Slippage | SPY half spread | IEF half spread | BIL half spread |
|---|---:|---:|---:|---:|---:|
| Zero | 0 | 0 | 0 | 0 | 0 |
| Base | 0.2 | 1 | 0.5 | 1 | 0.5 |
| Wide spreads | 1 | 5 | 3 | 6 | 2 |

Entry is funded immediately. Later orders fill on schedule or two closes later. The engine queues outstanding orders and reports any beyond the horizon. Dashboard generation requires all scheduled orders to fill. Gross turnover sums absolute purchases and sales divided by pre-trade wealth at each fill, including entry. This differs from the one-way target distance above. The model assumes fractional holdings and full fills. It omits market impact, taxes and a terminal sale.

## Independent checks

The [exporter](src/quantlab/dashboard/stress.py) builds 216 crisis configurations and 24 walk-forward configurations. The main ledger solves for charges using Decimal arithmetic and the buy or sell direction of each trade. A second implementation tracks shares and prices in floating point and iterates on charges. It verifies timing, traded dollars, fees, wealth, turnover and drawdowns over 66,648 closes. Dollar comparisons use a tolerance of one millionth of a dollar and ratio checks use 1e-10. A disagreement stops export.

[Tests](tests/test_stress.py) reconstruct recovery dates from the exported balances and compare buy-and-hold phase endpoints to compounded asset returns. Additional tests change future prices, check inverse-volatility weights, solve fees by bisection and confirm open losses. [Chrome tests](tests/browser/README.md) exercise both themes, keyboard and touch emulation. These checks verify the implementation. They cannot establish real-world resilience.
