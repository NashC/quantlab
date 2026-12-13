# P5.2 | Portfolio risk scenarios

Explore how drawdowns and recoveries vary across invented paths. The command uses the [portfolio dashboard](PORTFOLIO.md) synthetic data with initial weights of 60% SPY, 20% IEF and 20% BIL. Tickers are labels. All prices are invented. These simulations provide no historical evidence, investment forecast or study verdict.

```sh
uv run --locked --offline python -m quantlab.risk_simulation \
  --paths 2000 --horizon 252 --block 21 --seed 52
```

Output is JSON on standard output. No archive, provider connection or market credentials are used.

## Reading the report

Both models start with one unit of wealth. Each sleeve compounds its own adjusted returns. Weights drift with prices, with no rebalancing, fees, taxes, deposits or withdrawals. A horizon of 252 means 252 simulated close-to-close intervals. The high-water mark includes initial wealth.

| Field within each model | Interpretation |
|---|---|
| `terminal_wealth_multiple` | Ending wealth divided by starting wealth. A value of 0.85 means a 15% loss. |
| `terminal_loss_frequency` | Fraction of all paths finishing below starting wealth. |
| `maximum_drawdown` | Largest proportional decline from a running high, expressed as a positive magnitude. A high percentile means greater damage. |
| `drawdown_at_least` | Fraction of all paths reaching each loss threshold at least once, including paths that recover. |
| `worst_episode` | Counts of paths with no decline, a recovered worst decline or an unresolved worst decline. The counts sum to paths per model. |

For each path, select the first trough at the largest drawdown, the last matching peak before it and the first later close at or above that peak. The peak-to-recovery and trough-to-recovery durations include **only completed worst episodes**. An unresolved episode is right-censored. Its observed ages at the horizon are lower bounds and appear separately. A trough on the final close has observed age zero. A recovered worst episode can be followed by a smaller open decline.

P05, P50 and P95 are empirical quantiles using the smallest observation whose cumulative frequency reaches the requested fraction. Empty groups return `null`. Durations use trading sessions. Floating-point comparisons allow 1e-12 for ties, recoveries and thresholds to absorb round-trip error.

## How the scenarios differ

- **Circular block bootstrap** draws start rows uniformly with replacement. Each block keeps all assets together and follows the original sequence, wrapping at the end and trimming the last block to fit. A block of one removes time ordering. Longer blocks preserve more within-block dependence but can repeat a small number of episodes. The wrap introduces a synthetic join.
- **Gaussian Monte Carlo** draws independent joint log-return vectors across sessions. It fits the sample mean of log changes and the sample covariance with denominator `n - 1`. A singular value decomposition permits linearly dependent assets and zero dispersion. The model has no volatility regimes or serial dependence.

Neither model accounts for estimation uncertainty. Repeat with several seeds to assess simulation noise. Vary the block length separately to examine sensitivity to dependence. Comparing the two models illustrates how assumptions affect results. Rare or absent losses in the simulation do not establish safety.

## Python interface

```python
from decimal import Decimal
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.risk_simulation import simulate_risk

weights = {"SPY": Decimal(".8"), "BIL": Decimal(".2")}
report = simulate_risk(synthetic_dataset(), weights, paths=1000, horizon=504, block=42, seed=10)
print(report["models"]["circular_block"]["worst_episode"])
```

Use a complete validated synthetic XNYS panel. Optional `first_session` and `last_session` dates select an inclusive calibration window. Weights must be nonnegative Decimals summing to exactly one. At least two calibration returns are required. The block cannot exceed the number of returns. Limits are 100,000 paths per model, 10,000 sessions, 100 million simulated asset returns per model and an integer seed from zero through 2⁶³ − 1.

The report includes the snapshot hash, selected dates, weights, configuration, NumPy version and generator. PCG64 uses separate seeded streams for the two models. Changing only the block size leaves Gaussian draws unchanged. Reproduce with the same checkout, locked dependencies and numerical environment. Different linear algebra libraries can choose different singular vectors.

## Losses still open at the horizon

`underwater_at_horizon` counts paths ending below their running peak. Its frequency uses all paths. Its depth and age quantiles use only paths with an open loss and are null if none qualify. A path can finish above its starting wealth and below a later peak, even after its deepest drawdown has fully recovered.

`longest_underwater_sessions` counts the longest consecutive run of closes below a running peak on each path, including unfinished runs. A recovered close ends the run and is excluded. The statistic is zero for a path with no loss. It differs from peak-to-recovery time for the deepest episode. `effective_block_sessions` reports the block length actually used when the horizon is shorter than the requested block.

## Matched portfolio comparisons

The [research lab](RESEARCH_LAB.md) uses `simulate_mandates` with equal weight first. Every portfolio must supply the same symbols, including zero-weight positions. Within a model, the simulator draws and compounds the asset paths once per batch, then applies every set of starting weights. The shared calculation limits the product of portfolios and paths to one million and the product of portfolios, paths and sessions to 100 million.

When comparing multiple mandates, each model includes `vs_first`. Its three count rows represent higher, equal and lower total return. The columns represent smaller, equal and larger maximum drawdowns. Each path appears in exactly one cell. Differences within 1e-12 count as ties.

`return_gap` subtracts the first portfolio’s total return from the selected portfolio’s return. `drawdown_relief` subtracts the selected portfolio’s maximum drawdown from the first portfolio’s maximum drawdown. Both use fractions, with positive values favoring the selected portfolio. Quantiles summarize these paired differences. The lab displays medians in percentage points.
