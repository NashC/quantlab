# Screening incoming EODHD histories

Each local `quantlab.world_database` refresh screens the market and code of every new history response. A later directory can reveal a reused code, so a new active or delisted directory also triggers another check of existing histories for that market. The screen reads saved data. It makes no provider requests, changes no quotes and grants no research approval.

Open the resulting DuckDB file read-only. Use `coverage` to count **addresses with at least one saved history**. An untouched address has no coverage row. Use the [acquisition forecast](HISTORIAN_FORECAST.md) for pending directories and the full known queue.

## Batch quality report

Run from the QuantLab checkout. The report reads a committed DuckDB checkpoint and the SQLite directory receipts. It checks the projection tables and uses the matching recent maintenance verification. Use `--verify` to replay the source independently when the maintenance proof is unavailable or stale.

```sh
umask 077
report_dir="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-quality.XXXXXXXX")"
uv run --offline --locked python -B -m quantlab.world_quality 2026-12-13 \
  --snapshot "$report_dir/snapshot.json.gz" > "$report_dir/report.json"
uv run --offline --locked python -B -m quantlab.world_quality \
  --read-snapshot "$report_dir/snapshot.json.gz" --format markdown
```

The JSON includes the complete directory reconciliation, pending and empty endpoints, rejected rows, warning counts by market and listing status, evidence examples and a reproducible 12-history audit sample when all four strata have at least three candidates. The Markdown view summarizes the counts. A saved snapshot includes private address-level fingerprints for comparison. Pass `--previous PATH` when producing a later snapshot of the same vintage and report version. The earlier snapshot must match the current projection's receipt history through its original checkpoint. Look at `changes` for newly started histories and changes to endpoints, screen status or warnings on existing histories. An address can appear under several change types. Version 1 snapshots remain readable in both formats. Start a fresh comparison series for version 2.

The calendar check uses the regular US session schedule for ETF and common-stock records with one supported directory listing. It requires two observed regular-session bars before counting a history as tested for gaps. The report lists reasons for unknown coverage and counts off-calendar bars separately. The directory supplies a venue label without dated listing or venue history. Gaps indicate candidate omissions or trading interruptions.

The action-date coverage table accounts for every normalized action. It distinguishes a matching price date, an unmatched date within the price span, an event outside the span, a pending price response and a response without normalized prices. For in-span misses, the diagnostics distinguish regular sessions, off-calendar dates and unknown calendars. The report preserves event dates and duplicates. Rejected event rows appear in the endpoint counts.

Exit 0 identifies a verified projection caught up to the source at inspection. Exit 2 returns a partial or unverified report with its reason. Exit 1 indicates a failed run, including a database lock conflict. Try again after the maintenance writer releases the database. Keep the JSON and snapshots outside Git.

### All-zero bars in the cleaned price view

The batch report counts bars whose open, high, low, close, adjusted close, and volume are all exactly zero. It reports affected addresses, receipt and ordinal examples, dates left without a price, and any dividends or splits on those dates. With `--previous`, it also counts exclusions on the new receipts. A valid bar on the same date still supplies a price for that date.

Query `world_clean_prices` in new projections for normalized prices with the all-zero bars excluded. To add the view to an existing version 2 projection, run `quantlab.world_database` with `--out PATH --install-clean-view` on an independent working copy. The cleaned dataset can also read existing version 2 files directly. The raw receipt and `world_prices` retain the source row. The cleaned dataset records each exclusion with its original receipt, ordinal, row digest and provider payload digest. It leaves affected sessions missing and retains corporate actions. A positive price with zero volume remains available. Other raw screening blocks continue to require review.

### New venue coverage

Compare two quality snapshots of the same vintage with a projection matching the later checkpoint. The check includes non-US addresses touched by new history receipts after the baseline. It includes each selected address's loaded history so its action dates can be compared with its price coverage.

```sh
uv run --offline --locked python -B -m quantlab.world_venue_coverage \
  --previous "$BASELINE_QUALITY" --current "$CURRENT_QUALITY"
```

The [maintenance worker](WORLD_MAINTENANCE.md#inspect-the-last-run) maintains the baseline and latest assessment automatically. Group the results by market, directory venue and asset class. For a venue without a supported calendar, action-date coverage is still useful and the calendar counts stay unknown. Use the observed mix to choose a venue calendar to validate.

## Manual queries

```sql
SELECT market, screen_status, count(*) AS addresses
FROM coverage
GROUP BY 1, 2 ORDER BY 1, 2;

SELECT severity, kind, reason, count(*) AS addresses, sum(occurrences) AS occurrences
FROM quality_queue
GROUP BY 1, 2, 3
ORDER BY 1, 4 DESC, 2, 3;

SELECT market, code, kind, reason, occurrences, detail
FROM quality_queue
WHERE severity IN ('BLOCK', 'REVIEW')
ORDER BY CASE severity WHEN 'BLOCK' THEN 0 ELSE 1 END, occurrences DESC, market, code
LIMIT 30;
```

## Reading the queue

| Status | Meaning | What to do |
| --- | --- | --- |
| PARTIAL | At least one endpoint is pending. Other problems can already be present. | Check the missing endpoint and other findings. Recheck after intake. |
| BLOCK | A complete trio has an identity, structural or normalization failure. | Inspect the original receipt and offending rows before using the series. |
| REVIEW | No block, but one or more conditions need interpretation. | Inspect dates, market conventions and independent evidence relevant to the proposed use. |
| SCREENED | Complete trio with no block or review. Informational flags may remain. | Apply calendar, identity, action, provenance and sensitivity checks for the intended study. |

`quality_queue` records one row per address, severity, endpoint and reason. Counts overlap. Detail gives a first example or a short description. An ordinal starts at zero in the original response. A date identifies a provider label. For example, a repeated price date can refer to multiple rows. To trace the source, query the `receipts` job and SHA-256 digest and inspect the [archive reader](HISTORIAN.md#check-the-worldwide-archive). Rows the database cannot represent appear in `rejects` with their receipt ID and ordinal, and cause a `rejected_rows` block. Missing directory coverage adds a `directory_pending` review.

## Version 2 rules

* **Identity and completeness.** Match the exact market and code, including supported ampersands. Block missing, mismatched, unsupported or multiple directory matches. A missing history endpoint is pending. A saved empty price response blocks use. An empty dividend or split list is valid intake and cannot prove absence of events.
* **Structure.** Require canonical ISO dates, ordered rows, finite numeric fields, positive raw and adjusted closes, nonnegative volume, positive unadjusted distributions with a three-letter currency and positive non-unit split ratios. Numeric strings must use ASCII decimal notation with an optional exponent. Invalid rows and duplicate price dates block use. Multiple events on one date prompt review. The screen never merges them. Review inconsistent open, high, low and close ranges. The original rows are preserved.
* **Liquidity and gaps.** Report zero-volume observations as information. Review a history with only zero volume or a single valid price. A single price establishes no return interval. Some instruments have no meaningful trade volume. Review gaps over 14 calendar days and absolute adjusted moves of at least 30% between adjacent valid prices no more than 14 days apart. These thresholds are broad triage choices. They cannot establish a missing trading session or a bad quote.
* **Actions.** Review unknown listing currency, case-sensitive cash currency differences, simultaneous cash and splits on a comparable price pair, and in-span events lacking an exact price date. Events outside price coverage and events on the first bar are informational. A future distribution can already be announced. Check supplied declaration, record and payment dates for valid ISO formatting. Flag a payment before its ex-date for review, allowing for special distributions. A nonpositive or invalid adjusted amount is also flagged. The adjustment check uses the original per-share amount. There is no currency conversion or automatic date shift.
* **Adjustment consistency.** Compare adjusted growth to raw growth on dates without actions. On an action date, divide the prior raw close by the new-to-old share ratio to get the prior per-share basis. Check both `close / (basis - cash)` and `(close + cash) / basis`. Review a relative discrepancy greater than 10 basis points under both conventions, or a nonpositive basis after cash. Comparisons skip absent event endpoints, unusable events, intervening events without a bar, gaps over 14 days and ambiguous simultaneous actions. A large adjusted move can still be flagged independently.

The 10 bp threshold is a screening heuristic for a heterogeneous archive. Small errors can pass, genuine jumps and rounding can trigger review, and matching one provider's adjustment is internal consistency evidence only. Use [study-specific acceptance](STUDY_ACCEPTANCE.md) before drawing research conclusions. The same 4,914 source responses used for the first [version 1 sample](WORLD_DATABASE.md#original-version-1-sample) moved 20 previously screened histories to review. All 22 prior blocks and 453 prior reviews remained in place. A rule change needs a new `SCREEN_VERSION` and a separate rebuild so the queue uses one version throughout.
