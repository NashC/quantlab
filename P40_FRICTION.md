# P40 · Does trading less often help?

Quarterly resets cut the four-way mix’s trading costs but reduced annualized growth and increased maximum drawdown in both baskets at every tested fee. The fixed 30% BIL control gained slightly in growth under quarterly resets, with slightly deeper drawdowns. This retrospective comparison uses the surviving funds and eligible baskets from [P39](P39_MATCHED.md). Equity styles remain blocked on RSP.

| Workstream | Test |
|---|---|
| P40.1 | Trade the mix, an equal basket with the same BIL target, and an equal basket with 30% BIL. Charge 5, 15 or 30 basis points on each dollar traded. Use the first close of each month or of January, April, July and October. |
| P40.2 | Measure quarterly changes in growth, maximum loss, turnover and dollar costs. Count strict wins across five three-year windows. |
| P40.3 | Independently identify reset dates, reconstruct trades from total indices, solve fees by bisection and verify all 36 paths. Require the 12 overlapping monthly accounts to match P39. |
| P40.4 | Compare growth and drawdown against both controls at each tested fee and frequency. No interpolation or parameter selection. |
| P40.5 | Freeze the prior receipt, replay the study chain and show the accounts, frequency changes and control comparisons in an offline dashboard. |

## Results at 5 basis points

Amounts cover 2011–2025 on continuous accounts started with $10,000 in 2008. Costs are cumulative. The BIL target is matched at resets and can drift between them.

| Basket and strategy | Monthly growth | Quarterly growth | Monthly max loss | Quarterly max loss | Monthly costs | Quarterly costs |
|---|---:|---:|---:|---:|---:|---:|
| Countries and real assets · mix | 3.79% | 2.60% | 28.90% | 37.51% | $340.63 | $164.45 |
| Same BIL target | 3.63% | 3.33% | 29.90% | 31.37% | $72.20 | $44.06 |
| Fixed 30% BIL | 4.10% | 4.20% | 28.55% | 28.78% | $36.64 | $21.81 |
| Bonds · mix | 2.67% | 1.97% | 10.44% | 11.24% | $376.05 | $200.51 |
| Same BIL target | 2.53% | 2.48% | 11.32% | 11.74% | $76.44 | $48.35 |
| Fixed 30% BIL | 2.39% | 2.41% | 12.39% | 12.41% | $9.94 | $6.15 |

The original quarterly mix won on growth in zero of five windows at each cost level. Bonds won in two. Even at 30 bp, growth fell from 2.87% to 2.08% in the original basket and from 1.83% to 1.47% in bonds. Skipping two signals per quarter changes exposures. A useful follow-up would compare the same monthly signals with a trading threshold and examine which skipped trades drove the difference.

## Reproduce

Use the private P39 result identifier. Pass the plan identifier returned by freeze to run, then the resulting receipt identifier to replay.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore friction freeze --matched-sha256 "$P39"
uv run --offline --locked python -IB -m quantlab explore friction run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore friction replay --sha256 "$RESULT"
```

Local replay at `b670b0b` reproduced the receipt and dashboard. Integrated at `0f75370` after full verification. Encrypted recovery restored 25 files, reproduced the dashboard and independently verified all 36 paths. [P41](P41_BANDS.md) tests selective rebalancing. No prospective approval.
