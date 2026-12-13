# P5.1 · Constrained portfolio construction

Estimate three sets of weights from one complete window of synthetic adjusted closes. These are training estimates on invented paths. The tool has no access to the private research archive, no release authority and no connection to a broker.

## Try the offline demo

```sh
uv run --locked --offline python -m quantlab.allocation demo
uv run --locked --offline python -m quantlab.allocation demo --symbols BIL GLD IEF SPY TLT --cap 0.4 --shrinkage 0.2
```

Both commands write JSON. The first uses SPY, BIL and IEF with a 60% cap and 10% shrinkage. Use `--cap 1` for unrestricted long-only weights. Each run fits the [dashboard fixture](src/quantlab/dashboard/builder.py) from January 3, 2022 through December 29, 2023. The tickers are labels. No observations are estimates of actual ETF performance.

## Fit before simulating

```python
from datetime import date
from decimal import Decimal as D
from quantlab.allocation import construct_allocations
from quantlab.dashboard.builder import synthetic_dataset
from quantlab.portfolio import simulate_portfolio

dataset = synthetic_dataset()
report = construct_allocations(
    dataset, ("SPY", "IEF", "BIL"),
    first_session=date(2022, 1, 3), last_session=date(2023, 12, 29),
    bounds={"BIL": (D(".10"), D(".50")), "SPY": (D(".05"), D(".75"))},
    shrinkage=D(".10"),
)
for name in ("equal_weight", "minimum_variance", "risk_parity"):
    fit = getattr(report, name)
    result = simulate_portfolio(
        dataset, fit.weights,
        first_session=date(2024, 1, 2), last_session=date(2024, 12, 31),
    )
    print(name, fit.weights, fit.variance_shares, result.ending_wealth_usd)
```

Supply an inclusive XNYS training window. Start any subsequent [simulation](PORTFOLIO.md) strictly after the final training close. The fitting step handles only estimation. The caller controls simulation dates, entry costs and rebalance schedules. The example fits once, enters at the next close and holds. Distinct training and simulation intervals help isolate look-ahead errors. Inspecting many combinations on the same later window still risks selection bias.

## How to interpret the report

- `equal_weight` is a control. Project the equal mix onto the same feasible set by finding one common weight for all free assets and clipping the others to their floors or caps.
- `minimum_variance` minimizes estimated daily variance `wᵀ C w`. Estimates can concentrate in low-volatility assets.
- `risk_parity` minimizes portfolio standard deviation divided by the geometric mean of the weights. At an interior optimum all assets contribute equally to variance. Binding constraints can prevent equal contributions. Inspect `max_share_deviation`, the largest absolute distance of a variance share from 1/N. A share can be negative when an asset offsets portfolio fluctuations.
- Each `weights` mapping holds Decimal fractions in alphabetical symbol order. All three sum to exactly one on a 14-decimal grid and respect the specified bounds. Unspecified bounds are zero and one. Supply Decimal pairs with at most ten fractional places. All constraints together must allow strictly positive weights for risk parity. Omit an excluded ticker from the universe.
- The report includes the source snapshot hash, training dates, observation count, symbol order, bounds, shrinkage and fitted covariance matrix `C`. The [shared daily sample estimator](DIVERSIFICATION.md) uses adjusted simple returns. Shrinkage of `s` multiplies off-diagonal terms by `1 − s` and preserves variances. Zero uses sample covariance. One removes all cross-covariances. The demo default is an illustrative choice.
- `daily_volatility` is the square root of fitted variance in fractional units. `variance_shares` reports each asset's weight times its marginal covariance divided by variance, using the fitted matrix. All reported risks describe target weights before trading costs and drift.

The solver transfers weight between the most favorable and least favorable eligible marginals. It uses a quadratic line minimum for variance and bisects the directional derivative for risk parity. After rounding, `optimality_gap` measures the largest feasible first-order reduction in log volatility or the log risk parity objective. The solver rejects gaps above `1e-8`, failed variance reconciliation and failure to converge in 20,000 steps. The control has no optimization gap. A small gap checks numerical fit only.

At least two assets and more return observations than assets are required. A constant asset or fitted minimum eigenvalue at most `1e-12` times the maximum fails the fit. A short window may pass these checks and still yield unstable weights. Check sensitivity to window length, bounds and shrinkage before drawing conclusions.

Run `python -m unittest discover -s tests -p test_allocation.py -v` in the locked environment for hand calculations, an independent constrained grid comparison, invalid inputs and a cutoff-to-ledger replay.

## Check the fitted risk estimate

Compare `daily_volatility` under the fitted covariance model to `sample_daily_volatility` at the same target weights under the unshrunk training covariance. Both describe the training sample. A regularized model can assign positive risk to a perfectly hedged training sample or understate the sample risk of two identical exposures. `fitted_condition_number` is the largest fitted eigenvalue divided by the smallest.

Inspect `at_floor` and `at_cap` for binding limits after rounding. Fixed positions appear in both lists. `effective_holdings` is the reciprocal of the sum of squared weights. This measures capital concentration and ignores correlation. Two identical assets at equal weights still count as two holdings.

## Risk shares before and after shrinkage

The [research lab](RESEARCH_LAB.md) shows each asset’s fitted variance share beside `sample_variance_shares`. Both use the same target weights. A negative sample share indicates a hedge in the training window. The sample breakdown returns `null` if the portfolio has no measurable variance or cancellation makes the decomposition unreliable. Sample shares describe the fitting window only.
