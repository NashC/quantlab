# P25 · Could a fixed ETF weight match the faster forecast?

The [P24 comparison](P24_TRANSFER.md) found that recent weighting could reduce drawdowns while giving up substantial wealth versus passive holding. P25 asks whether a simple monthly allocation could have equaled or improved both outcomes on the same dates. The full history was already seen when we chose this question.

## Five workstreams

| Workstream | Required evidence |
|---|---|
| P25.1 · Lock the comparison | Freeze the original P24 result and plan, four ETFs, 108 reset dates, costs, thresholds and windows. Reproduce P24 and all its underlying input checks first. |
| P25.2 · Run the fixed allocations | Reset the ETF to 0%, 10%, 20%, 30%, 40%, 50%, 60%, 70% or 80% at each first trading close of the month. Hold BIL in the remainder. Rebuild the three P24 reference accounts for every symbol and cost. |
| P25.3 · Reconcile risk and costs | Check the 96 ledgers against raw prices, splits, ex-date distributions, fees and target weights. Match the 24 prior ledger hashes and account summaries to P24. Report growth, risk, drawdown dates, recovery, exposure and trading costs. |
| P25.4 · Compare trade-offs | Check the full history and all 73 overlapping 36-month windows. Count how often a specific fixed allocation equaled or beat the recent forecast on both measures. Count the union of qualifying windows separately. |
| P25.5 · Review and replay | Show every weight, symbol and cost case together, including failures and ties. Rebuild the private result from the original inputs and verify its digest. |

## What counts as a match?

For each ETF and cost, compare every fixed allocation with the P24 recent-weight forecast. A fixed weight qualifies when its ending wealth is at least as high and its maximum daily drawdown is no deeper. An exact tie qualifies. Treat relative growth and drawdown differences within 10⁻⁴⁰ of zero as ties for numerical rounding. The “Both costs” column requires the same allocation to qualify at 5 and 15 basis points. No weight is chosen for future use.

A trade-off means one account earned more while the other had a smaller maximum drawdown. “None” means that none of the nine tested allocations met both conditions. It does not imply that the forecast led on both measures, or exclude untested allocations. Equal weighting uses the slower P24 volatility estimate. Passive holds the original 80/20 purchase without resetting. Neither is part of the fixed grid.

## Calendar and accounting

SPY, QQQ, GLD and EFA each have their own comparison with BIL. Use the existing warm-up and evaluate from January 3, 2017 through December 31, 2025. Each account starts with $10,000. Reinvest distributions on the ex-date. Old holdings earn the return ending on a fill date. Charge 5 basis points on purchases and sales, including entry, with 10 additional basis points in the higher-cost case. No forced liquidation at the end.

Annualized growth uses calendar days with a 365.25-day year. Volatility uses the sample standard deviation of daily net returns after entry times the square root of 252. Entry costs affect wealth and drawdown. Exposure averages the closing ETF weights that earn a subsequent return. Cumulative turnover includes both legs. Recovery is the first close back at or above the preceding peak after the worst loss.

For rolling windows, the first month starts from cash or the prior month’s closing balance. Positions carry forward. Only the drawdown peak resets. Each window compares growth factors from its own starting balances. Adjacent windows overlap by 35 months. The count for any fixed weight can include different weights at different times. It is a hindsight diagnostic and cannot be interpreted as a strategy or probability.

## Independent checks and interpretation

Before freezing, verify the complete P24 calendar including signal dates and the start of each lookback. On run and replay, a second calculation reconstructs monthly fixed holdings from raw closing prices, splits and distributions. It solves directly for the balance left after trading both legs and checks daily wealth, exposure, costs and turnover. For all 96 accounts the audit derives growth and volatility from successive wealth marks. It scans daily peaks and troughs directly for every full and rolling comparison, then checks dates, numerical gaps, outcome labels and totals against the monthly calculation.

Read the full-period trade-off counts before interpreting a missing match. The cross-cost table intersects the matching weights on identical dates. Its middle column follows each full-period match individually. The last column counts each window once if any single weight qualified at both costs in that window. A weight that qualified only at the low cost and a different one that qualified only at the high cost cannot form a match. This additional breakdown describes the original results after seeing them.

## Reproduce the result

Use a clean checkout with locked dependencies and the original P24 library. Set P24 to the independently retained **result** digest. Add the same `--out PATH` to each command when using a custom library.

```sh
umask 077
allocations() { uv run --offline --locked python -IB -m quantlab explore allocations "$@"; }
allocations freeze --transfer-sha256 "$P24"
# Set PLAN to the printed plan digest
allocations run --sha256 "$PLAN"
# Set RESULT to the printed result digest
allocations replay --sha256 "$RESULT"
```

Keep both JSON receipts in `allocations` alongside the P24 recovery chain. The dashboard opens offline. Local replay verifies the frozen result. A separate restore is required to establish encrypted recovery. This exercise uses no provider calls, adds no unseen history and grants no prospective approval.

## Verify encrypted recovery

Use a clean checkout after the research backup has captured the result, its linked inputs and the page. Set RESULT and REPORT to the separately retained result and HTML digests. Set WORK to a private directory outside the library and Git.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --allocations --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/allocations-restore.json"
```

The verifier rebuilds the study from 26 files in one encrypted Pi snapshot. These comprise the protected P18 inputs and six plan/result pairs for P25, P24, P22, P20 and both P19 trials. It checks all 96 ledger identities and records eight comparison digests. The optional HTML check authenticates the archived bytes separately. For the same presentation revision, require the regenerated and saved page hashes to agree. After a presentation change, compare numerical results and input inventories across revisions and check each page against its own digest.
