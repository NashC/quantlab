# Check action evidence before acquiring prices

Run a private, read-only comparison of [reviewed issuer records or completed EODHD receipts](HISTORY_EVENTS.md). One folder is enough to find unsupported sessions. Repeat `--events` to check where accounts disagree. The command makes no network requests and needs no price snapshot.

For EODHD action evidence the receipt must contain exactly one valid price bar per requested XNYS session for that fund. Both action windows must fall within the observed price sessions. A Saturday endpoint is acceptable when Friday was the final session. A missing, repeated or inconsistent bar invalidates the evidence check. This guards against treating an empty action response as proof of history beyond a short entitlement. Confirm the actual entitlement separately.

```sh
umask 077
uv run --locked --offline python -m quantlab action-evidence \
  --events "$ISSUER_DIR" --events "$SECONDARY_DIR" \
  --start 2007-05-30 --through 2026-12-11 \
  > "$PRIVATE_DIR/action-coverage.json"
```

The defaults assume SPY, IEF and BIL, with Marilux as the intended price provider. Use `--symbols` for another group. Set `--provider EODHD` to prevent the use of its receipts as independent evidence for its prices. The opening close supplies the starting balance. Check later XNYS sessions through the final close. For a later price capture, add `--split-through YYYY-MM-DD` to check the extra split history needed to reconcile shares. Cash coverage ends on the study date.

- **INCOMPLETE** (exit 2) indicates that no single record covers the requested panel. Each fund has separate dividend and split reports. Inspect `uncovered` for ranges missing from all supplied reports. The separate `unverified` list also includes disputed sessions and sessions supported only by records with warnings. Even if their union has no holes, separate submissions cannot qualify as a single record.
- **REVIEW** (exit 2) takes precedence over incomplete coverage. Check source warnings, known split terms and exact decimal disagreements. A null amount or ratio in a conflict means a source covered the date and reported no event. Sources silent outside their declared span make no assertion. `complete_records` describes coverage only. Resolve conflicts before using any file.
- **COVERED** (exit 0) means a single record spans the whole panel with no warnings or conflicts detected. `complete_records` excludes records involved in a disagreement. `corroborated_events` counts positive event dates matching between issuer and EODHD records. Multiple reports from one publisher count as one source. The result cannot establish publisher independence upstream, authenticate a manual transcription or prove an event was absent.
- Invalid evidence stops the comparison with an error. Keep the original records. Never combine the output or its hashes into a replacement dataset. Run [qualification](HISTORY_QUALIFICATION.md) with the chosen evidence folder and actual snapshot to check provider-file reuse, share units, returns and price coverage. Qualification and study registration remain separate.

## Build a reviewed ledger from consecutive documents

Use the existing schema 1 issuer folder. Replace a single ledger with an object containing `"periods"`, an ordered array of 1–40 ordinary ledger objects, each with its own original file, SHA-256, source URL, UTC receipt, dates, basis and rows. Dates are inclusive. Each new document must start on the calendar day after the previous document ends, including weekends. Preserve unknown intervals as gaps in separate folders. Never extend a notice to bridge a gap.

**Splits across all ten ETFs.** Use `"splits": {"periods": [...]}`. Each interval requires explicit split coverage. An empty rows array needs an original source confirming no splits over that interval. For example, the [State Street BIL Form 8937](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) supports November 30, 2017 alone, with 0.5 new shares per old share. To cover a longer interval using this notice, obtain separate evidence through November 29 and from December 1. Retain the actual scope of each source. A price ratio or silence in a distribution workbook cannot establish the absence of splits.

**SPY, IEF and BIL cash.** Use `"dividends": {"periods": [...]}`. Each period needs positive cash, except BIL periods verified against zero-dollar State Street workbook observations. Preserve the [original workbook formats](HISTORY_EVENTS.md#source-workbook-checks). The iShares reader restores historical per-share amounts using subsequent split terms through the New York receipt date of each workbook. Review publication vintage and share basis separately, especially when an older file was obtained after a split. Only submit workbooks consistent with their recorded basis. QQQ and VNQ retain their existing schedule checks.

Each period undergoes provenance checks. A known BIL split notice or cash-only workbook retains its limited role across submitted folders, even under another filename. The composite hash binds the ordered periods, including transcriptions. The report lists every original hash. Preserve all documents for replay, including periods outside the selected study dates.
