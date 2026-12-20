# P41 · Can the mix skip small trades?

This retrospective study reuses the two eligible [P40](P40_FRICTION.md) baskets and the same 2011–2025 evaluation period. It retains monthly signals and varies how much the target must change before trading. Equity styles remain blocked on RSP.

| Workstream | Method |
|---|---|
| P41.1 | Compare target weights with actual weights at the preceding close, including BIL. Trade the entire target if half the sum of absolute differences reaches 0%, 5%, 10% or 20%. A skipped reset leaves holdings unchanged. |
| P41.2 | Start with $10,000 in 2008. Execute at the first monthly close and charge 5, 15 or 30 basis points per dollar traded. Keep balances continuous. Require zero threshold to reproduce P40 monthly accounts. |
| P41.3 | Compare quarterly and monthly net log returns by month in the quarter. Verify their sum against the change in relative wealth. |
| P41.4 | Independently advance holdings day by day, verify every reset and reconstruct all 24 paths with a second fee solver. Check growth, loss, turnover, costs and bill weights. |
| P41.5 | Compare each rule with the monthly mix and display quarterly and fixed 30% BIL controls. Retain the plan, result and offline dashboard for replay. |

## Results at 5 basis points

Counts and costs cover the scoring period only. Thresholds measure the fraction that would need to move at the previous close. Actual costs depend on the gross value traded at execution.

| Basket | Threshold | Resets | CAGR | Max drawdown | Costs |
|---|---:|---:|---:|---:|---:|
| Countries and real assets | 0% | 180 | 3.79% | 28.90% | $340.63 |
| | 5% | 169 | 3.75% | 28.76% | $335.45 |
| | 10% | 142 | 3.74% | 28.35% | $320.91 |
| | 20% | 71 | 3.70% | 28.69% | $205.43 |
| Bonds | 0% | 180 | 2.67% | 10.44% | $376.05 |
| | 5% | 129 | 2.66% | 10.61% | $373.62 |
| | 10% | 118 | 2.66% | 10.27% | $364.23 |
| | 20% | 46 | 2.73% | 9.32% | $228.29 |

The 20% rule improved bond growth and maximum drawdown over the full period at all three costs. At 5 bp it won on growth in three of five windows and on loss in two. In the original basket it reduced fees but lost growth at 5 bp. Its growth rose above the monthly mix at 15 and 30 bp with deeper maximum drawdowns. The original basket’s quarterly fixed 30% BIL control still grew faster at every fee.

At 5 bp the second and third months of each quarter together accounted for about 16.69 of the original mix’s 17.29 cumulative log points of quarterly shortfall. September 2011 was the worst relative month in both baskets. The first trading day includes returns on earlier holdings and the current reset cost. Timing alone cannot identify which trades caused the shortfall.

The same history informed the rule design. Treat these comparisons as exploratory. Check sensitivity to individual periods and funds before choosing a threshold.

## Reproduce

Use the private P40 receipt. Pass the plan identifier from freeze to run, then the result identifier to replay.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore bands freeze --friction-sha256 "$P40"
uv run --offline --locked python -IB -m quantlab explore bands run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore bands replay --sha256 "$RESULT"
```

Local replay at `91c039c` reproduced the result and dashboard. Integrated at `8104c93` after full verification. Encrypted recovery restored 27 files, reproduced the dashboard and independently verified all 24 paths. [P42](P42_BOND_CHECK.md) tests bond sensitivity. No prospective approval.
