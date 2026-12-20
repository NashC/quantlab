# P42 · Does the bond result survive changes in funds and periods?

The 20% threshold improved full-period growth and reduced maximum drawdown in the original nine-fund basket. The advantage at 5 basis points depended on which funds and years were included. This is a sensitivity check on previously studied data.

| Workstream | Design |
|---|---|
| P42.1 | Omit each of AGG, BIV, BSV, HYG, LQD, MBB, SHY, TIP and TLT in turn. Keep BIL. Rebuild all four strategies, rerank the remaining eight funds and retain four momentum picks. |
| P42.2 | Remove each calendar year of realized returns separately. Compound the remaining returns with their original elapsed days and carry peaks across the gap. This measures dependence on observed periods without retraining. |
| P42.3 | Group months by whether TLT beat BIL over the 63 sessions through the prior close. This measures relative long-bond performance. It does not identify yield changes. |
| P42.4 | Compare the 20% threshold with monthly resets at 5, 15 and 30 bp. Reconcile all six full-basket paths with P41. Independently verify resets, costs, turnover, bill exposure, growth and drawdown for 60 paths. |
| P42.5 | Retain the plan and result and show all omissions and market groups in an offline report. |

## Where the result changes

Counts show the number of omissions where selective rebalancing improved each metric. The tests share observations and funds, so counts cannot establish statistical significance.

| Fee | Growth improved after fund omission | Drawdown reduced after fund omission | Growth improved after year omission | Drawdown reduced after year omission |
|---|---:|---:|---:|---:|
| 5 bp | 6/9 | 6/9 | 13/15 | 14/15 |
| 15 bp | 6/9 | 7/9 | 15/15 | 14/15 |
| 30 bp | 9/9 | 8/9 | 15/15 | 14/15 |

At 5 bp the full-basket growth advantage was about 0.06 percentage points a year. Omitting AGG reversed it to a deficit of 0.24 points. Removing either LQD or TLT also reversed it. Removing TLT increased the threshold rule’s maximum drawdown relative to monthly trading at all three fees.

Removing 2022 or 2024 erased the 5 bp growth advantage. Without 2022 the drawdown difference was effectively zero for all three fee levels. The dashboard treats magnitude below 10⁻³⁰ in fractional units as a tie to avoid counting ledger rounding residue. The original numerical receipt retains the raw values.

At 5 bp the threshold rule gained 1.46 cumulative log points relative to monthly trading in the 95 months following TLT outperformance and lost 0.56 in the other 85 months. This split is descriptive and cannot validate a trading signal. The larger advantage at higher costs warrants checking actual execution assumptions before further tuning.

## Reproduce

Use the private P41 receipt. Pass the plan identifier from freeze to run, then the result identifier to replay.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore bond-check freeze --bands-sha256 "$P41"
uv run --offline --locked python -IB -m quantlab explore bond-check run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore bond-check replay --sha256 "$RESULT"
```

The plan and original replay used `c061faf`. Replay at `95661fc` reproduced the numerical receipt and corrected how the report counts ties. Integrated at `cc5910a` after full verification. Encrypted recovery restored 29 files, reproduced the dashboard and independently verified all 60 paths. [P43](P43_FEES.md) separates trading costs from before-cost growth. No prospective approval.
