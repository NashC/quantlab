# P31 · How sensitive were the P30 strategies?

This exploratory comparison retains the [P30](P30_DYNAMIC.md) ETF universe and first trade on 2 January 2008. The full signal panel starts on 1 June 2007 to supply 147 return intervals before entry. No strategy is selected. The original study used surviving funds and previously seen history.

| Workstream | Fixed comparison |
|---|---|
| P31.1 · Lookbacks | Trend and relative momentum use 105, 126 and 147 sessions. Volatility targeting uses 42, 63 and 84 sessions. Recalculate all 216 monthly targets for each and check the three original schedules. |
| P31.2 · Execution | Charge 5, 15 or 30 bp per traded dollar on monthly fills. Separately delay resets one additional trading close or trade quarterly at 5 bp. All scenarios share the original entry. The quarterly account follows the first January, April, July and October fills. |
| P31.3 · Exposure | Fit one monthly fixed allocation per rule to the full sample’s average prior-close weights across all funds. Verify actual held weights to within 1e-10. These nine comparisons use hindsight and cannot serve as investable benchmarks. |
| P31.4 · Uncertainty | At 5 bp compare both SPY rules to 60% SPY and 40% BIL. Compare relative momentum with 20% BIL and equal shares of the rest in the other eleven ETFs. |
| P31.5 · Review | Inspect the 45 execution cases, nine matched allocations and two fixed controls. Expand the rule rows to inspect exposure and year omissions. A star identifies the original P30 lookback. |

## Interpretation

Annualized log gaps equal twelve times the mean monthly log return difference. Resample synchronized six-month circular blocks 4,000 times with seed 3104. Use pointwise percentile intervals and two-sided centered bootstrap tests with Holm correction across the nine return comparisons. Circular sampling joins the end to the beginning and assumes approximately stationary differences. Dependence beyond six months and prior research choices can affect coverage. The tests address growth, leaving uncertainty about maximum losses unresolved.

Remove each calendar year separately and the 2008–2009 pair from realized monthly differences. Holdings are never refitted. Omissions measure dependence on those months while later signals retain their actual input history.

## Reproduce

Use the private P30 library in a clean checkout. Set P30 to the original result digest, PLAN to the freeze output and RESULT to the run output. Use the same optional `--out PATH` throughout for a custom library.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore resilience freeze --dynamic-sha256 "$P30"
uv run --offline --locked python -IB -m quantlab explore resilience run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore resilience replay --sha256 "$RESULT"
```

Retain the original three pin files, both P30 receipts, both P31 receipts and the generated dashboard. Local replay checks numerical identity before replacing the report. For encrypted verification use a fresh private proof path outside Git and the library after the backup completes.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --resilience --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$WORK/resilience-restore.json"
```

Compare the seven restored file identities, 56 account hashes, statistical results, original and regenerated report digests. The omission audit independently compounds daily strategy and control changes for every retained year.
