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

## First batch report

The [report command](WORLD_SCREEN.md#batch-quality-report) reproduces these counts from a read-only projection. It reports candidate session gaps and classifies unmatched action dates. The maintenance worker can publish a private snapshot after a verified refresh. Adjustment and large-move priorities use the existing screen findings.

The [first audit](WORLD_BATCH_AUDIT.md) reviewed all 12 sampled histories and excluded 520 bars across four ETFs from a derived export. After the [Global X group review](WORLD_BATCH_AUDIT.md#global-x-group-review), the first checkpoint has 1,296 proposed exclusions across 17 ETFs using documented trading dates. It ranks 412 histories with unresolved zero-volume boundary rows. Review unmatched action dates separately, starting with EFAS and CGCV.

The [maintenance reports](WORLD_MAINTENANCE.md#inspect-the-last-run) now publish daily receipt and recovery counts, a cleaning preview diff after a verified projection change, and quality coverage for non-US histories from a pinned baseline. The first recurring window includes a bounded sample from London, Toronto and Xetra before the main history queue. Use the venue report to assess calendar coverage.

**Baseline from the December 14 morning archive.** Use vintage `2026-12-13`, screen v2, 8,784 receipts, source SHA-256 prefix `b9eda460490b`. Filter [`quality_queue`](WORLD_SCREEN.md) to both `screen_status='REVIEW'` and `severity='REVIEW'`. Count distinct market and code pairs per group. Keep all reasons for diagnosis. The third column counts each address only at its first matching group in this order.

| Check in order | Matching addresses | Newly covered | First diagnostic |
|---|---:|---:|---|
| Sessions and event dates · `calendar_gap`, `missing_event_bar` | 430 | 430 | Compare observed sessions with the verified venue calendar and listing interval. Separate closures, uncertain trading status, price gaps and event dates without a bar. |
| Adjustments · `action_adjustment_gap`, `unexplained_adjustment` | 278 | 200 | Check currency, split units, missing actions and both [return conventions](DATA.md#what-a-price-or-return-represents). Report the residual in basis points. |
| Large moves · `large_adjusted_move` | 369 | 214 | Compare raw and adjusted returns, nearby actions, trading gaps and independent quotes. Preserve genuine extremes. [NIST outlier guidance](https://itl.nist.gov/div898/handbook/eda/section3/eda35h.htm) |
| All other review reasons | 104 | 62 | Retain individual reasons and examples. Escalate recurring patterns or material study risks. |

These are **warnings to investigate**, with no estimate of how many can be fixed. For example, 264 grouped `missing_event_bar` findings across all statuses represent 256 distinct addresses, of which 248 are in review. Among those 248, only 13 of 2,435 unmatched events fall on weekends. Check listing dates and session conventions before attributing a missing bar to a calendar issue.

<details>
<summary>Reproduce the four counts in DuckDB</summary>

Use a [read-only connection](WORLD_DATABASE.md#query-the-private-database) and check the vintage, receipt count and digest in `checkpoint` first. A later checkpoint describes a different batch. The query returns the four groups in table order.

```sql
WITH matches AS (
  SELECT DISTINCT market, code,
    CASE
      WHEN reason IN ('calendar_gap', 'missing_event_bar') THEN 1
      WHEN reason IN ('action_adjustment_gap', 'unexplained_adjustment') THEN 2
      WHEN reason = 'large_adjusted_move' THEN 3
      ELSE 4
    END AS priority
  FROM quality_queue
  WHERE screen_status = 'REVIEW' AND severity = 'REVIEW'
), ranked AS (
  SELECT *, min(priority) OVER (PARTITION BY market, code) AS first_match
  FROM matches
)
SELECT priority, count(*) AS matching,
       count(*) FILTER (WHERE priority = first_match) AS newly_covered
FROM ranked GROUP BY priority ORDER BY priority;
```

</details>

### Acceptance checks

1. **Account for the whole directory.** Collapse addressable listings to distinct addresses before joining `coverage`. Retain unsupported entries, identity collisions and pending directories separately. Reconcile untouched, partial and complete addresses. Distinguish pending endpoints, saved empty lists and rejected rows. An empty action list cannot establish that no action occurred.
2. **Show what each test covered.** Report eligible, tested, failed and unknown counts by market, instrument type, active or delisted status and reason. Separate distinct addresses from event occurrences. Include representative dates and receipt references. The current gap rule checks intervals over 14 calendar days. Check for single missing sessions on known schedules using [exchange_calendars](https://github.com/gerrymanoim/exchange_calendars). Leave uncertain venue, listing period or trading conventions unknown. Never assign all US instruments the same schedule by default.
3. **Verify the report itself.** Pin the full checkpoint digest, schema, screen, calendar and report versions. A rerun must reproduce counts, examples and sample selection. Compare new results with the preceding report, separating new arrivals from changed findings on existing addresses. Recheck histories affected by a later directory. Confirm an incremental result matches a full rebuild on a fixed batch.

### Sample before cleaning

All 38 blocks and 510 of 906 reviews came from the 1,005 delisted ETF addresses. The other 396 reviews came from 1,876 active addresses. Keep both groups visible to avoid quietly removing failed funds from later research.

To reproduce the [12-history audit](WORLD_BATCH_AUDIT.md), use this sampling design. Randomly draw three active and three delisted addresses from each of `SCREENED` and `REVIEW`. Save the seed, population sizes and selected IDs. Check a specific event or expected session in each, including potential misses in screened histories. Record confirmed error, explained difference or unresolved, with the source and field checked. Cap the initial manual pass at one hour. This is a diagnostic sample. Estimating error rates would require a larger [stratified audit](https://online.stat.psu.edu/stat506/Lesson06) with appropriate weights and uncertainty. Keep known trouble cases separate as regression tests.

**Choose one rule** by distinct histories helped, likely economic impact and verification effort. Start with a documented unit conversion or proven duplicate if supported. Validate the rule on separate examples from the affected group before applying it broadly. If evidence is insufficient, improve the diagnostic and leave values unchanged. Never interpolate trades, silently move dates, delete outliers or merge distributions merely because dates match.

**Require a preview and replay.** Record rule ID and version, scope, original receipt and ordinal, expected prior value, proposed value, reason and evidence hash. Reject stale or conflicting changes. Count changed, unchanged and quarantined rows. Compare expected and actual rows in both directions with [`EXCEPT ALL`](https://duckdb.org/docs/current/sql/query_syntax/setops) to preserve duplicates. Test BIL’s reverse split, IEF’s omitted payment, a genuine jump and two valid same-day payments. Reapplying a rule must never double a conversion. Removing it must reproduce the original projection.

### Group the findings and replay a cleaned dataset

Run the review queue and export against the same replay-verified quality snapshot. This example scans repeated price blocks for 2015–2026 and tests BNE's reviewed trading dates. Save the results in a private directory.

```sh
maintenance="$HOME/Library/Application Support/QuantLab/Market/Historian/maintenance"
private="$(mktemp -d)"
install -m 600 "$maintenance/batch-quality.json.gz" "$private/quality.json.gz"

uv run --offline --locked python -B -m quantlab.world_review_queue 2015 2026 \
  --quality-snapshot "$private/quality.json.gz" \
  --baseline "$maintenance/venue-coverage-baseline.json.gz" \
  --out "$private/review-queue.json"

uv run --offline --locked python -B -m quantlab.world_clean_dataset \
  --quality-snapshot "$private/quality.json.gz" --address US:BNE --out "$private/cleaned.json"
uv run --offline --locked python -B -m quantlab.world_clean_dataset \
  --quality-snapshot "$private/quality.json.gz" --replay "$private/cleaned.json"
```

The queue groups exact reviewed exclusions, unresolved trading bounds, missing sessions, action mismatches and repeated price blocks. Each group includes evidence examples and a suggested check. Count histories with new receipts separately from warnings on the new receipts themselves. The repeated-block scan counts matching blocks and groups exact sets of histories across quarters so one investigation can cover the same recurring pattern. These counts can overlap other findings. Prioritize a cause affecting several histories, then verify it on a small sample.

The export records its checked archive prefix, exact listing identity, rule version, retained bars, and the original value and evidence for each exclusion. It preserves dividends, splits, rejected rows and the original screen findings. Adjusted closes retain the source calculation. Replay rebuilds the artifact and verifies the checksum. A separate build with `--without-exclusions` reproduces the complete normalized price input. Use the current database only while it matches the pinned quality snapshot. After it advances, rebuild a separate private projection [through the artifact's receipt count](WORLD_DATABASE.md) from the archive, verify that prefix, and pass it with `--database`. Keep the quality snapshot with the derived artifact. See the [dataset handoff](ROADMAP.md#dataset-handoff) for additional exploratory backtest requirements.

For the first 2026 non-US sample, a complete, unambiguous, readable price and action trio can join the export with another `--address`. Its rows pass through until a reviewed trading-date rule is available. The sample's independent session-date screen requires an exact venue, listing identifier and quote unit match. It checks only the observed overlap with the pilot audit year. The file records observed dates separately from documented trading dates. Research qualification remains a separate step.

### Run the batch review automatically

After both manual checks pass on a new verified checkpoint, the [Mac installer](collector/install-world-batch-review-mac.sh) checks the accepted batch directory and can activate the published release. Run `sh collector/install-world-batch-review-mac.sh --check "$accepted_batch"` to validate the private seed and `--activate "$accepted_batch"` after the reviewed commit is on `origin/main`.

The separate `local.quantlab.world-batch-review` job checks at minute 5 each hour. It uses the same verified projection and quality report for the queue and cleaned dataset replay. Each successful checkpoint writes one private, checksummed bundle under `Market/Historian/batch-review` in the QuantLab app folder. The bundle retains its quality snapshot, comparison baseline, queue, cleaned dataset and replay summary. Subsequent batches compare against the previous successful checkpoint. The automated dataset scope starts with BNE's reviewed trading dates. A busy or changing projection defers publication until another check. Errors are recorded in the installed `WorldBatchReview` release log.

The bundle records the restore coverage available when it ran. Use the latest [maintenance status](WORLD_MAINTENANCE.md#inspect-the-last-run) to track recovery as backups catch up. The downloader and backup schedules continue independently.

## Pin and recover an exploratory handoff

Use the locked environment and an exact private SQLite restore from the research vault. Keep the verified snapshot ID and receipt fingerprint from the restore audit. Confirm the vintage, count and source hash against the audit before sharing. A newer snapshot with additional receipts is a different input.

```sh
# DATABASE is the separate private projection at that count. BUNDLE must be a fresh path.
python -m quantlab.world_handoff --source "$RESTORED_SQLITE" --database "$DATABASE" \
  --bundle "$BUNDLE" --address US:QQQ --address US:BIL
# Record the printed manifest digest independently in the research run.
python -m quantlab.world_handoff --source "$RESTORED_SQLITE" --bundle "$BUNDLE" \
  --rebuild "$MANIFEST_SHA256"
```

Pinning replays the projection against the source, regenerates a full quality snapshot with no earlier comparison window, then exports and replays the scoped v2 dataset. Only a complete directory with a matching `manifest.json` is consumable. Research reads `cleaned-dataset.json` with `batch-quality.json.gz` and retains the exact manifest digest. The export contains all available dates. Research owns study date selection, action assumptions and eligibility. Exploratory files retain `research_authorized=false`.

Rebuild creates a new temporary projection alongside the private restored SQLite file, then compares both file hashes and the manifest against the independent pin. This verifies reproducibility. A local copy alone provides no evidence of encrypted recovery. For a durable delivery, publish the completed directory under a new private `~/.quantlab/recovery/` name. After the next successful research backup, compare all three file digests with the matching snapshot's `authority` in `Backup/research.json` and check the snapshot ID and restore status in `Backup/status.json`. Keep the original archive snapshot available for future recovery. Test the restored bundle against the independently recorded manifest digest.

For a bundle with the private `source-restore.json` audit receipt, run
`python -B collector/backup/handoff_coverage.py "$BUNDLE" "$MANIFEST_SHA256"`.
The check matches the restored source fingerprint to the manifest, checks the
independent pin and compares all four files with the verified research inventory.
Exit 0 means covered, 2 means coverage is pending and 1 indicates a failed check.

For a quick read-only check before a study, use
`python -B -m quantlab.world_handoff --bundle "$BUNDLE" --verify "$MANIFEST_SHA256"`.
This binds both files to the same scope, verified checkpoint and rule metadata.
The digest must come from the original pin. This check alone cannot establish
backup coverage. The recurring review validator also compares the stored
baseline, quality report, queue, maintenance evidence and replay to reject
individually intact files from different batches.
