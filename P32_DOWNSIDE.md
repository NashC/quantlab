# P32 · How deep and how long were the losses?

The [P31](P31_RESILIENCE.md) growth comparisons left downside risk unresolved. This retrospective study reuses the 2008–2025 history, monthly trading and 5 bp per traded dollar. Each $10,000 account must reproduce its prior daily ledger, ending wealth and maximum loss across 4,529 closes. The sample contains nine strategies, nine allocations fitted to their average holdings with hindsight and three fixed controls.

| Workstream | Interpretation |
|---|---|
| P32.1 · Loss distribution | Use the same 2,000 circular resamples for all accounts with seed 3201. Keep the entry fee once. Draw 126-session blocks from the remaining 4,528 net returns, trimming the last block. Report median and 95th percentile losses and frequencies at 10%, 20%, 30% and 40%. |
| P32.2 · Historical stress | Measure returns and losses from the preceding close or opening cash for 2008, 2008–09, 2020 Q1, 2022 and 2025 Q2. Windows overlap. Recovery may occur after the window. |
| P32.3 · Recovery | Separate the deepest episode from the longest. Count closes strictly below the high, excluding the recovery close. Unfinished episodes end at the sample boundary. |
| P32.4 · Loss differences | Start with 80% SPY and 20% BIL. For relative momentum, first move to the diversified control. Then compare matched holdings and finally the dynamic rule. Positive differences mean smaller losses. The order matters and costs and peak dates can differ. These differences cannot establish causation. |
| P32.5 · Dashboard | Compare all accounts offline. Expand the details to inspect recovery, historical windows and differences in loss. |

## Findings

| Portfolio | Observed maximum loss | Longest time below peak in sessions | Resamples with loss ≥30% |
|---|---:|---:|---:|
| 80% SPY / 20% BIL | 43.51% | 782 | 70.70% |
| 60% SPY / 40% BIL | 34.03% | 764 | 32.85% |
| Diversified control | 28.45% | 664 | 25.15% |
| Relative momentum, 105 sessions | 16.41% | 911 | 7.80% |
| Relative momentum, 126 sessions | 16.85% | 590 | 3.70% |
| Relative momentum, 147 sessions | 25.51% | 699 | 22.20% |

The 105-session rule had the smallest observed loss here but stayed below a prior peak longer than either SPY control. The resamples reorder realized returns including costs without recalculating signals. They depend on the historical regimes, surviving funds and chosen block length. Frequencies describe these scenarios only and cannot forecast future losses or validate a selected rule.

## Reproduce

Use the private P31 and P30 library in a clean checkout. Set P31 to the P31 result digest, PLAN to the freeze digest and RESULT to the run digest.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore downside freeze --resilience-sha256 "$P31"
uv run --offline --locked python -IB -m quantlab explore downside run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore downside replay --sha256 "$RESULT"
```

Retain the source pin, upstream receipts, P32 plan, result and HTML privately. Local replay reproduced the result and dashboard. An independent check derives changes from successive balances, compounds them directly and checks all thresholds and both quantiles. It also checks underwater duration, troughs and recoveries. The revised HTML includes crisis dates, so retain the digest of the saved version separately.

To check encrypted recovery set REPORT to the saved HTML digest and WORK to a new private directory outside the library and Git.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --downside --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$WORK/downside-restore.json"
```
