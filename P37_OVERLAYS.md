# P37 · Can momentum risk controls preserve growth?

This exploratory study retains the [P36](P36_GENERAL.md) groups, 2011–2025 measurement period, continuous monthly accounts and 5 bp costs. The sector group remains blocked. The 126-session rule is a previously examined baseline.

| Workstream | Calculation |
|---|---|
| P37.1 | Divide each fund’s summed daily gains before trades by starting wealth. Subtract costs to reconcile cumulative return. Separately divide net gains between reset and hold days. Neither breakdown establishes causality. |
| P37.2 | Label each day using the diversified control’s preceding 126-session return. Nonnegative is up. Report annualized mean daily log growth relative to the control within each regime. |
| P37.3 | Keep only selected funds that strictly beat BIL over 126 sessions through the preceding close. Move rejected weights to BIL. |
| P37.4 | Estimate the target mix’s daily excess returns over BIL for the preceding 63 sessions. Annualize sample volatility using 252 sessions. Above 10%, scale risky weights by 10% divided by estimated volatility. Hold the residual in BIL. No leverage. This limits estimated risk at reset and cannot guarantee realized volatility. |
| P37.5 | Compare the diversified control, original momentum, annual switch, filter, cap and filter followed by cap. Reproduce the three existing accounts per group before comparing changes. |

## Annualized growth / maximum loss

| Strategy | Countries | Real assets |
|---|---:|---:|
| Diversified | 5.04% / 34.27% | 3.48% / 40.73% |
| 126 sessions | 3.97% / 36.76% | 4.47% / 39.25% |
| Annual switch | 3.35% / 40.53% | 4.16% / 41.45% |
| BIL filter | 0.98% / 36.96% | 5.10% / 34.09% |
| Risk cap | 2.76% / 28.41% | 2.55% / 34.41% |
| Both | 1.36% / 27.85% | 3.48% / 29.20% |

The country filter’s annualized log growth gap against its diversified control was −10.96 percentage points in down regimes. The corresponding real-asset gap was +0.04 points. EWT and GLD respectively contributed the most to filtered cumulative returns. Prior inspection, surviving funds and different compositions limit inference.

## Reproduce

Use the private P36 library in a clean checkout. Set P36 to the generalization result digest and PLAN and RESULT to successive output digests.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore overlays freeze --general-sha256 "$P36"
uv run --offline --locked python -IB -m quantlab explore overlays run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore overlays replay --sha256 "$RESULT"
```

Local replay matched the result and dashboard. Encrypted recovery and full integration passed. Follow the P32 recovery procedure with `--overlays`, P37 result and HTML digests, and a new private proof path.
