# P55 · ETF coverage and panel eligibility

Use [Find funds by date coverage](P15_WORKSPACE.md#find-funds-by-date-coverage) in the studio. The screen lists potential US ETFs for the requested sessions. The panel check verifies the specific holdings and dates without running a backtest. Neither grants formal research approval.

## P55.1–2 · Compare consecutive coverage snapshots

Use two trusted private US ETF coverage files from the same series. The command verifies snapshot checksums, definitions, linkage, calendars and counts. It recomputes candidate additions, removals and changes to other existing rows.

```sh
uv run --offline --locked python -IB -m quantlab explore coverage-delta --previous "$PREVIOUS" --current "$CURRENT" --out "$DELTA"
```

The retained snapshots at 109,157 and 109,757 receipts both had 2,952 one-year, 1,365 five-year and 725 ten-year listings with screened status and complete raw price coverage through December 31, 2025. No gains, losses or revised common rows appeared. These figures describe historical snapshots. They do not count ready portfolios or establish point-in-time universe membership.

## P55.3–5 · Check one exact comparison and reproduce it

The studio filters by venue, currency, status and name or ticker. Changing the dates invalidates the screen. The exact check reviews identities, session coverage, distributions, splits and adjustment consistency. For a retained batch, use the inner P54 plan JSON containing schema, question and variants. Supply the independent manifest digest via `--handoff-sha256` for a D5 export.

```sh
uv run --offline --locked python -IB -m quantlab explore panel-check --plan "$PLAN" --bundle "$PIN" --out "$CHECK"
```

The Python helper `panel_check.verify_handoff` compares the plan, source and exact panel evidence with the completed batch. Keep the preflight separately. The [batch recovery tool](P54_BATCHES.md#verify-encrypted-recovery) restores inputs and run receipts and regenerates the report.

The separate 41,233-receipt pin for SPY, GLD and BIL passed 251, 1,256 and 2,515 common sessions over the three windows. Only the ten-year window was scored. The exploratory example starts December 31, 2015 with $10,000 at 60% SPY, 20% GLD and 20% BIL. It ends December 31, 2025 and charges 5 bp per dollar traded.

| Schedule | Annualized growth | Maximum drawdown |
|---|---:|---:|
| Buy and hold | 12.995% | 23.532% |
| Monthly | 12.521% | 21.447% |
| Quarterly | 12.591% | 21.011% |

At 9510979 both comparisons passed raw-event reconstruction, local replay and encrypted recovery with matching HTML. The trial reuses previously examined history and a single provider. It does not establish a future advantage. At `26e49cc`, full integration passed and the encrypted recovery audit reproduced the exact eligibility check, both variants and the saved report. Pass the original check digest with `--preflight-sha256` to `collector/backup/audit_batch.py` to include that check on restore.
