# P43 · How much of the bond result comes from trading costs?

The 20% threshold’s annualized growth advantage over monthly resets came from lower modeled costs. Before costs, the threshold lagged by 0.0051 percentage points per year. With an assumed 5 bp charge, the difference in cost drag added 0.0671 points, leaving a net advantage of 0.0619 points using unrounded values. Its smaller maximum drawdown was also present before costs.

## Design

| Workstream | Test |
|---|---|
| P43.1 | Hold each rule’s reset dates fixed. Charge 0, 1, 5, 15 or 30 basis points on purchases and sales. |
| P43.2 | Compare the monthly and selective four-way mix with three quarterly controls. Allocate 80% to AGG or divide 80% or 70% equally among the nine bond funds. Keep the balance in BIL. |
| P43.3 | Reconcile purchases, sales and modeled charges by fund. Count one net trade per fund per close. Ignore amounts below $10⁻³⁰ for counts and largest order only. |
| P43.4 | Separate the before-cost growth gap from the difference in annualized cost drag. Independently reconstruct all 25 paths and require six overlapping accounts to reproduce [P42](P42_BOND_CHECK.md). |
| P43.5 | Freeze and replay the comparison and display costs, trade sizes, performance gaps and five three-year window counts offline. |

The frozen panel supplies daily closes and total returns. Historical bid–ask quotes and broker fills are absent. These are assumed all-in rates per dollar traded. The ledger assigns the first 5 bp to fees and any remainder to slippage for compatibility. That split is an accounting convention. The test does not estimate actual execution prices or a precise break-even rate.

## Results at 5 basis points

Accounts started with $10,000 in 2008. The scoring period covers 2011–2025. Gross trading volume and costs are cumulative. Growth is annualized.

| Strategy | Growth | Maximum drawdown | Mean BIL | Gross traded | Costs |
|---|---:|---:|---:|---:|---:|
| Monthly mix | 2.67% | 10.44% | 24.73% | $752,102 | $376.05 |
| 20% threshold | 2.73% | 9.32% | 24.12% | $456,589 | $228.29 |
| 80% AGG | 2.15% | 14.89% | 19.99% | $4,823 | $2.41 |
| 80% equal | 2.56% | 14.16% | 19.98% | $12,941 | $6.47 |
| 70% equal | 2.41% | 12.41% | 29.97% | $12,303 | $6.15 |

At 5 bp the threshold beat the 80% equal control on growth and maximum drawdown over the full period, but won on each measure in only two of five windows. It traded about 35 times as many dollars. Its annualized growth gap versus that control changed from +0.171 points at 5 bp to −0.026 at 15 bp and −0.321 at 30 bp. The controls have different cash and duration exposures. These retrospective results do not establish a repeatable advantage.

## Reproduce

Use the private P42 receipt. Pass the plan ID returned by freeze to run and the result ID returned by run to replay.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore fees freeze --bond-check-sha256 "$P42"
uv run --offline --locked python -IB -m quantlab explore fees run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore fees replay --sha256 "$RESULT"
```

Local replay at `4d0f48b` reproduced the receipt and dashboard. Integrated at `fc6d9dc` after full verification. Encrypted recovery restored 31 files, reproduced the dashboard and independently verified all 25 paths. [P44](P44_LIQUIDITY.md) checks order size and modeled growth crossovers. No prospective approval.
