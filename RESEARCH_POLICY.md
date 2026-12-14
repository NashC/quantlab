# Qualifying data for a retrospective portfolio study

Choose the window, instruments, data sources and profile **before** looking at portfolio outcomes. The release workflow supplies provenance, coverage, adjustment, action and correction checks. [The policy](src/quantlab/research_policy.py) preserves every upstream blocker and separately measures sensitivity to the choice of raw closing prices.

| Version 1 profile | Eligible mandate | Maximum absolute gap on every test |
|---|---|---|
| `buy_and_hold` | Entry followed by holding without rebalancing | 1 bp |
| `periodic` | Scheduled rebalancing with fixed target weights | 0.5 bp |

These limits are conservative initial engineering choices. Periodic portfolios can trade at more of the disputed closes. The smaller limit reflects that additional exposure. Neither limit establishes an exchange price, proves vendor independence or bounds execution costs. A change requires a new policy version and a fresh review. Leave the [original study protocol](PORTFOLIO_STUDY.md) and its release rules intact.

## Read the report

For the proposed SPY, IEF and BIL study, the separate [close uncertainty analysis](CLOSE_UNCERTAINTY.md) identifies which disputed prices affect ending value and which affect only interim marks under ex-date reinvestment. It leaves all qualification checks in force.

`sensitivity[SYMBOL]` compares each fund over its full requested window. Both feeds need identical, ordered, unique sessions and positive raw prices. The candidate must pass a separate check of its reconstructed index on consecutive XNYS closes. Missing terms, an inconsistent chain, copied price paths across funds and different windows block qualification. Raw comparisons can remain visible when missing action evidence prevents economic tests.

1. **Raw closes.** Divide candidate close by reference close and subtract one. The report includes the maximum absolute deviation with sign, the count of numerical disagreements, the first five differing observations and a digest of all disagreements in date order. Formatting differences alone count as matches. If one series is missing dates, inspect `candidate_only` and `reference_only`. The raw diagnostics compare shared closes when both series have at least two observations. Any disagreement in dates blocks the path calculations.
2. **Economic return.** Apply the same verified splits and ex-date cash to each price source. Multiply new shares per old share by the sum of close and cash per new share. Divide by the prior close to obtain a growth factor. Reinvest at each source's own close. The opening close earns no return. Show the largest daily difference and list dates when returns have opposite signs.
3. **Cumulative path.** Compound each series from one unit of wealth. Check the largest gap across all session levels and the terminal gap. One unit of difference equals 10,000 bp. Agreement at the endpoint can conceal an intermediate reversal.
4. **Drawdown.** Compare maximum loss magnitudes using each path's own running peak. A positive gap means deeper loss on the candidate.
5. **Volatility.** Compare the sample standard deviations of daily simple returns multiplied by the square root of 252. A single return gives an unavailable volatility estimate and an explicit warning.

All signed economic differences are candidate minus reference in basis points. Equality at the limit passes. Exact fractions govern price and return comparisons through drawdown. Annualized volatility uses a fixed 80-digit decimal context. The `exceeded` field records the decision before display rounding. The earliest session wins ties for largest absolute difference. Counts of price mismatches and individual sign flips remain warnings even below the threshold.

A `PASS` can proceed to owner review. It always has `research_authorized=false`. No strategy is scored by qualification. The alternate panel helper supports the separately approved [portfolio engine](RESEARCH_ENGINE.md) run, holding the action ledger constant and replacing only the raw price path used for accounting. These tests do not address liquidity, volume-dependent strategies, timing of publication, signal thresholds or true historical execution.
