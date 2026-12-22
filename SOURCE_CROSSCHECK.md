# Separate ETF source checks

Run on the Mac that holds the frozen archive and the pinned local evidence.
Use the research environment and a new private destination.

```sh
umask 077
set -C
PYTHONPATH=src python -B -m quantlab.source_crosscheck > "$PRIVATE/source-check.json"
```

Check exit status before consuming the file. The embedded report SHA-256 covers
canonical JSON with the report_sha256 field removed. Do not commit observations.

The audit uses the archive's verified DuckDB snapshot for EODHD US records from
2011 through 2025. It replays two hash-addressed Marilux inventories, validates
issuer records against original documents, and checks a pinned sponsor workbook
for GLD. Identical IEF raw bars across deliveries count once. Different readings
for the same fund across those deliveries stop the run. Input paths and identities
are pinned in source_crosscheck.py. Retrieval is offline and read-only.

- Price checks use raw USD closes with positive volume on XNYS sessions. Invalid
  reference bars are excluded. The report separates exact matches from agreement
  to within half a cent. A missing archive or reference observation blocks
  completeness. No NAV, forward fill or adjusted price substitutes for a close.
- Dividend checks compare USD original cash per share on ex-date. Split checks
  compare new shares per old share. Both use exact decimals. Counts represent the
  union of event dates within issuer coverage, not the number of eligible sessions.
  Missing issuer periods and provisional attestations remain open. A one-day
  split notice cannot establish split absence on the rest of the calendar.
- Field completeness describes that comparison alone. It cannot authorize a
  backtest or prove historical identity, auction definitions, fully independent
  upstream sources, OHLCV accuracy, or absence of events in uncovered periods.
  Unlisted funds have no coverage. All prices and actions stay unchanged.
