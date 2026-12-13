# Screen the ETF warehouse and pin research references

The [private historian](HISTORIAN.md) keeps every delivery. A screen evaluates the selected full history for each ticker. A pin fixes one original reference per ETF for a specific window and [research profile](RESEARCH_POLICY.md). Both operations are offline. Neither creates a release or a study.

## Screen all funds

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
base="$HOME/Library/Application Support/QuantLab"
market="$base/MarketTools/venv/bin/python"
warehouse="$base/Market/Historian/etfs-20261211.duckdb"
work="$(mktemp -d "$base/Market/Historian/review.XXXXXXXX")"
"$market" -I -B market/archive_screen.py "$warehouse" > "$work/screen.json"
```

The screen verifies original responses against every delivery, including excluded rows, receipt metadata, normalized splits and the selected views. The stored backup audit identifies the original inventory. This offline replay does not check the current backup service. Selection favors latest last close, earliest first close, latest completion, then snapshot ID. A fund always uses the prices and actions from the same capture.

Open the [offline explorer](P13_EXPLORER.md) or inspect `funds[TICKER.US]`. Each item records the original validation flags, prior-close discount diagnostics, gaps and comparisons with earlier or overlapping deliveries. Complete histories supply observed session dates inside archived gap ranges. When a range cannot be expanded exactly the screen retains the range and a warning. No prices are filled. The study check independently uses the locked XNYS calendar.

**December 11 warehouse.** All 47 captures reconciled to their original responses. The 38 selected histories have 562 missing fund sessions across 15 ETFs. Nine overlapping deliveries agreed on both closes across 44,253 shared observations, 865 dividend records and one split. This tests repeatability within EODHD. It provides no independent price confirmation.

- BIL, GLD and IEF are reference candidates. All three still require a paired primary, independent action evidence and scoped qualification.
- Seven other core funds have flagged receipts. For SPY all five return flags fit the backward discount model. This leaves the receipt review open.
- All 28 sector and industry funds remain archive-only, including XBI which passed intake checks.

## Pin a fixed window

Use the same variables as above. Select the ETFs, dates and profile before examining any portfolio outcomes.

```sh
research() { uv run --locked --offline python -B -m quantlab research "$@"; }
window=(--symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11 --profile buy_and_hold)
research pin --warehouse "$warehouse" --market-python "$market" "${window[@]}" > "$work/pin.json"
research check --warehouse-pin "$work/pin.json" --snapshot "$MARILUX_SHA256" \
  --events "$ISSUERS" "${window[@]}" > "$work/check.json"
```

A successful pin records the selection even when the reference receipt needs review. Read `pin.blockers` for receipt issues, in-window validation flags and incomplete session or action coverage. The December 11 example binds 4,917 sessions per fund and retains SPY's flagged receipt. The grouped pilot supplies BIL. Separate inception deliveries supply SPY and IEF. The extra rows in the grouped pilot never enter those funds' reference paths.

Schema 2 records the competing snapshots for each requested ETF. Regenerate earlier pins before qualification. Replay repeats the selection from this recorded inventory and checks all comparisons against original objects. Only the initial screen checks inventory completeness against the warehouse. A missing ETF, failed verification, changed raw close or revised dividend or split stops pin creation. Action comparisons use the intersection of each endpoint's request dates and include additions, omissions, amounts, currency, payment, record and declaration dates, and split ratios. Adjusted-close changes remain visible for anchor review.

Use either `--warehouse-pin` or explicit disjoint `--reference` arguments with `research check` and `research build`. The check replays source objects, recomputes the session and bar hashes and requires the exact pin, including all blockers. Exit 2 from the check indicates blocked qualification. Only a passing report can proceed to [review and publication](RESEARCH.md#publish-and-verify). Approval binds the selection via the qualification hash. Release replay uses the archived pin and original objects so later changes to DuckDB or the external pin file cannot redirect a study.

The [Treasury substitution study](P13_STUDY.md) retains its separate paired-release requirement. This workflow cannot grant eligibility to that study.
