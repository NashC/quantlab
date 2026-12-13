# Cross-asset diversification

`quantlab.diversification.analyze_diversification` measures how a fixed mix of synthetic assets shares risk and whether the relationships differ during benchmark drawdowns. It has no trading or research decision authority. Market data is disabled. Historical trend-v1 runs are outside this tool.

## Try the synthetic accounting case

Run from the repository root inside the locked research environment.

```python
from decimal import Decimal
from pathlib import Path

from quantlab.diversification import analyze_diversification
from quantlab.fixture import load_fixture

files = Path("tests/fixtures").glob("accounting-*")
dataset, *_ = load_fixture({file.name: file.read_bytes() for file in files})
report = analyze_diversification(
    dataset, {"SPY": Decimal(".8"), "BIL": Decimal(".2")},
    benchmark="SPY", window=3, stress_drawdown=Decimal(".10"),
)
print(report.symbols, report.full.correlation, report.full.variance_shares)
print(report.stress.observations, report.ordinary.observations)
print(report.rolling[-1])
```

The report preserves the snapshot hash, data kind, ordered symbols, weights, all close dates, parameters and stress interval end dates. Serialize with `quantlab.codec.json_bytes(report)`.

## Inputs and interpretation

- The [portfolio engine](PORTFOLIO.md) validates the snapshot and requires complete XNYS sessions for every selected symbol. At least two symbols and two closes are required. Weights are nonnegative Decimals summing to one. Include a benchmark at zero weight to observe an asset outside the mix. Optional `first_session` and `last_session` dates are inclusive.
- Each observation uses the adjusted close divided by the preceding adjusted close minus one. The portfolio return is the target-weighted sum each interval. This estimates exposure at constant weights before fees. A buy-and-hold or periodically rebalanced portfolio can exhibit different risk as its weights drift. For realized simulated balances and fees, use `simulate_portfolio`.
- `full`, `ordinary`, `stress` and each trailing window use the same sample estimator. All assets share the same observations. The covariance denominator is the observation count minus one. Volatility is a per-session standard deviation in fractional return units. Correlation is Pearson correlation. Calculations use 50-digit Decimal precision for returns and weights. Each sample subtracts its own first return in Decimal before conversion to NumPy float64. This preserves small differences between nearly equal returns that would otherwise appear constant.
- The diversification ratio divides weighted average asset volatility by portfolio volatility. The variance share of asset i is its weight times its covariance with the portfolio divided by portfolio variance. Shares sum to one within absolute tolerance `1e-10`. A hedge can have a negative share.
- Stress applies to an interval when the benchmark's **preceding close** is at least the specified fraction below its highest adjusted close so far in the selected range. The default is 10%. An initial decline from a peak counts as ordinary. A rebound starting in stress counts as stress. The peak resets at the selected start. These estimates describe observed intervals and establish no forecast or statistical significance.
- The default rolling window contains 63 returns from 64 closes, advancing one session at a time. A window includes its base close and final close, and uses only observations through that date. Overlapping windows share data. Short histories produce no partial windows.
- Fewer than two returns yield a count and unavailable estimates. With two varying observations, correlations have magnitude one by construction. Constant assets have undefined correlations even on the diagonal. A zero-volatility portfolio has undefined variance shares and diversification ratio. Undefined values serialize as `null`.

Run the offline hand cases with `python -m unittest discover -s tests -p test_diversification.py -v`.
