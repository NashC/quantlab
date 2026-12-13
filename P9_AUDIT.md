# P9 · Historical audit

Compare the three-fund study evidence with all ten ETFs in one offline replay. Keep identifiers, source documents and reports outside Git. This command does not contact the Pi or a provider.

## Reproduce the review

Choose [EODHD batches and their imported snapshots](EODHD_HISTORY.md) covering identical start and end sessions. The pilot contains BIL, IEF and SPY. Supply the other seven ETFs as one or more disjoint `--extra` pairs. Use a new private directory.

```sh
umask 077
uv run --locked --offline python -m quantlab.historical_audit \
  --pilot "$PILOT_BATCH" "$PILOT_SHA256" \
  --extra "$SECOND_BATCH" "$SECOND_SHA256" \
  --extra "$THIRD_BATCH" "$THIRD_SHA256" \
  --marilux-snapshot "$MARILUX_SHA256" --issuer "$ISSUERS" \
  --inventory "$MARILUX_INVENTORY_SHA256" \
  --gld-workbook "$GLD_WORKBOOK" --gld-sha256 "$GLD_SHA256" \
  --quotes "$PRESS_CSV" --additional "$CONTEXT_CSV" \
  --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/audit.json"
```

Exit 2 means the replay succeeded with unresolved blockers. Exit 0 still requires human review. A processing error stops the command. Render only a successfully produced summary in the [offline dashboard](P9_DASHBOARD.md). The inventory, GLD workbook and its digest, and two quote tables are optional. Omitted comparisons stay unavailable. Do not splice in separate inception histories.

## What to inspect

1. **Provenance.** Each receipt chain is replayed against its normalized snapshot and the common XNYS calendar. The audit checks for repeated raw closes, adjusted closes or entire price and volume series across deliveries as well as within each capture. Check the capture blockers and retrieval dates.
2. **Pilot.** Reproduce the [full pilot report](HISTORICAL_PILOT.md) with the same issuer directory and snapshot IDs. Its SHA-256 must match `pilot_sha256`. The raw comparison uses the paired Marilux snapshot where present, then the pinned GLD sponsor workbook for GLD, then the raw Marilux inventory. Only the paired snapshot can supply the pilot's adjusted-return comparison.
3. **Opposite moves.** [Price evidence](P9_PRICE_EVIDENCE.md) checks both endpoints. Each symbol has a single comparison basis. The audit records the diagnostic hashes and the digest of the complete price report. Evidence tiers tell you what was transcribed. They cannot establish an official close.
4. **Cash and shares.** [Action accounting](P9_ACCOUNTING.md) replays each pilot fund with issuer cash records and complete prices. Use `--symbols` with the funds carrying `action_basis` to reproduce a partial accounting digest. If none qualify for replay, `accounting_sha256` is null. Missing evidence remains a blocker. Daily discrepancies and cumulative drift over 1 bp are flagged separately. Payment timing can be withheld while ex-date calculations remain conditional.
5. **Decision.** Preserve every unresolved discrepancy. No report approves a release, fills a gap, registers a strategy or runs a portfolio. Follow [the study protocol](MARKET_STUDY.md) only after source qualification and owner review.

Use the [delivery verifier](market/README.md#verify-delivery-from-the-pi) separately. A historical backfill cannot demonstrate a scheduled daily capture or a revision comparison.
