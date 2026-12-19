# P39 · Does the mix add value at similar exposure?

The original portfolio combines country and real-asset funds from [P38](P38_MIX.md). The bond test uses a separate basket. Both studies use the same four rules, split equally. Prior results informed the choice of 30% BIL. These are retrospective comparisons on surviving ETFs.

| Workstream | Design |
|---|---|
| P39.1 | Divide the non-BIL balance equally. Fix BIL at 20% or 30%, or copy the mix’s monthly BIL target. Copying the target isolates changes in fund selection while retaining the timing of the reserve. |
| P39.2 | Scale the equal basket to the estimated volatility of the mix above BIL using 63 daily returns through the prior close. Retain at least 20% BIL. A flat basket with positive target risk receives the maximum 80% allocation. A zero target goes to bills. |
| P39.3 | Follow five accounts from 2008 for each eligible universe. Score 2011–2025 monthly at 5 bp, separately at 15 bp and with a one-close delay at 5 bp. |
| P39.4 | Screen two baskets from one checkpoint. Bonds passed (AGG TLT LQD TIP HYG MBB SHY BIV BSV). Equity styles (IVE IVW IJJ IJK IJS IJT RSP DVY SDY) failed because RSP’s June 21, 2022 adjustment breached the consistency test. No replacement. |
| P39.5 | Replay prior receipts, compare both original accounts with P38, and show costs, turnover, closing weights, full-period gaps and strict wins in five three-year windows offline. |

## Monthly results at 5 bp

| Portfolio | Original CAGR | Original max drawdown | Bond CAGR | Bond max drawdown |
|---|---:|---:|---:|---:|
| Four-way mix | 3.79% | 28.90% | 2.67% | 10.44% |
| Fixed 20% BIL | 4.41% | 32.17% | 2.53% | 14.13% |
| Fixed 30% BIL | 4.10% | 28.55% | 2.39% | 12.39% |
| Same BIL target | 3.63% | 29.90% | 2.53% | 11.32% |
| Risk target | 3.46% | 28.57% | 2.35% | 9.28% |

In the original basket, fixing BIL at 30% beat the mix on both measures. Copying the mix’s BIL targets reduced the 20% control’s maximum loss by 2.27 percentage points. The mix reduced it by another 1.00 point. These drawdowns can occur at different times.

Compared with copying its BIL allocation, the mix won on growth in three of five windows for the original basket and two for bonds. A one-session delay preserved both full-period growth leads. Raising costs to 15 bp reversed both, from +0.16 to −0.13 percentage points for the original basket and +0.14 to −0.12 for bonds. Retain simple benchmarks for subsequent work.

The exposure cap bound on 50 original and 124 bond resets out of 216 each. The risk control therefore often undershot its target. An independent covariance calculation checked all 432 allocations and both reserve schedules. Realized risk can differ even without the cap.

## Reproduce

Use the private P38 receipt and pinned bond and style bundles in that order. Use the plan ID returned by freeze and result ID returned by run.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore matched freeze --mix-sha256 "$P38" --pins "$BONDS" "$STYLES"
uv run --offline --locked python -IB -m quantlab explore matched run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore matched replay --sha256 "$RESULT"
```

Local replay at `7b7101d` matched all 30 paths and the dashboard. Integrated at `c6d6bef` after full verification. Encrypted recovery restored 23 files across five bundles, reproduced the dashboard and independently verified all 30 paths. [P40](P40_FRICTION.md) varies reset frequency and costs. No prospective approval.
