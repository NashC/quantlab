# P36 · Does momentum transfer across markets?

We selected three groups for long historical coverage before comparing returns. The baskets contain surviving US-listed funds and use previously examined dates. This exploratory comparison cannot establish prospective performance.

| Workstream | Method |
|---|---|
| P36.1 | Freeze three independent bundles from one local checkpoint. Require the full signal and scoring calendars. Retain failed groups without dropping instruments. |
| P36.2 | Rank nine funds at 105, 126 and 147 sessions through the preceding close. Each signal holds four at 20% each plus 20% BIL. Average targets for the blend. |
| P36.3 | Trade monthly at 5 bp per traded dollar. Use the P35 annual selection rule from 2011 after three years in the blend. The control spreads 80% across all nine plus 20% BIL. |
| P36.4 | Compare annualized growth and maximum loss with each group’s own control for 2011–2025. Count strict improvements in five nonoverlapping three-year windows. |
| P36.5 | Show statuses, warnings, results and linked windows offline. Preserve both the plan and result with all three bundles. |

## Annualized growth / maximum loss

| Group | Annual switch | Fixed blend | Diversified |
|---|---:|---:|---:|
| Countries | 3.35% / 40.53% | 3.52% / 38.51% | 5.04% / 34.27% |
| Real assets | 4.16% / 41.45% | 4.67% / 41.31% | 3.48% / 40.73% |

Country funds were EWA, EWC, EWG, EWJ, EWW, EWZ, EWT, EWY and EZA. Real assets included GLD, SLV, DBC, DBA, DBB, DBO, GDX, VNQ and TIP. Some exposures overlap. Annual switching beat control growth in two country windows and three real-asset windows. Neither group showed a full-period drawdown improvement for switching.

The US sector basket remains blocked. On June 21, 2022 no single adjustment convention met both daily and cumulative limits for XLB, XLI, XLK, XLP, XLU, XLV and XLY. Keep XLE and XLF in the same group. There was no split that session. On all seven flagged funds, cash implied by backward adjustment was lower than recorded cash. Six crossed the cumulative threshold first and XLP crossed the daily threshold. XLE and XLF passed. Check issuer cash records and the provider’s June 17 to June 21 price and adjustment basis before reconsidering the basket. The discrepancy alone does not identify which input is wrong.

## Reproduce

Use a clean checkout and the private library. Freeze without flags to create new bundles from the current archive. For a historical freeze supply the three original bundle digests in sector, country and real-asset order. Run requires the original clean freeze revision. Replay uses the original result digest.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore general freeze --pins "$SECTORS" "$COUNTRIES" "$REAL"
uv run --offline --locked python -IB -m quantlab explore general run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore general replay --sha256 "$RESULT"
```

Local replay reproduced results and HTML. Full verification and encrypted recovery passed. Use the P32 recovery procedure with `--general`, the original P36 result and dashboard digests and a new private proof path.
