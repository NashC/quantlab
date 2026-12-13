# Historical ETF snapshots

[Coverage targets](HISTORY_COVERAGE.md) · [Source selection and rights](HISTORICAL_PROVIDERS.md) · [Roadmap](ROADMAP.md)

Use this offline path to inspect a private download before considering a market study. It makes no API requests. The [portfolio comparison](PORTFOLIO.md) still requires synthetic inputs. The importer has no path to the experiment journal, evaluator, market warehouse or dashboard pins.

## Incomplete deliveries

Keep a single retrieval in its own private directory. Use `stage` for original Marilux `*_day_raw_START_END.zip`, `*_day_adj_START_END.zip` and `TICKER_dividends.csv` downloads. Supply the explicit requested end date in YYYY-MM-DD format. The price ZIPs should contain one daily CSV per fund. Save a separate note with the export settings, download time, usage rights and any quota limits. Staging records the import time and hashes, and makes no assertion about the selected session or volume basis.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history stage --marilux "$DELIVERY" --through 2026-12-11
uv run --locked --offline python -m quantlab history list --staged
uv run --locked --offline python -m quantlab history verify "$INVENTORY_SHA256" --staged --events "$EVENTS_DIR"
uv run --locked --offline python -m quantlab history qualify "$SNAPSHOT_SHA256" \
  --inventory "$INVENTORY_SHA256" --events "$EVENTS_DIR"
uv run --locked --offline python -m quantlab history dashboard "$SNAPSHOT_SHA256" \
  --inventory "$INVENTORY_SHA256" --events "$EVENTS_DIR" --out "$PRIVATE_DIR/history-quality.html"
```

Use the inventory ID printed by stage. The standalone `verify --staged` command works before the first price snapshot exists. It replays the inventory, reports usable, invalid and missing regular sessions for each file in the shared window, and optionally compares cash events against independent documents. A successful replay establishes integrity alone. The output has no qualification status.

Original Marilux daily labels must agree with the ticker set, adjustment and date ranges in the ZIP. A shortened ticker list ending in `_etc` must represent additional members. A later fund start can shorten an individual CSV within the group. Flagged OHLC rows remain in the full delivery counts. The shared-window usable count excludes those invalid bars.

Keep the inventory ID with the capture notes. Each delivery has its own manifest under `history/inventories`, separate from `history/snapshots`. The review commands replay the inventory from the archived originals and check that its cutoff matches the snapshot. Staged counts describe dates present, including any listed invalid bars. Staging cannot promote a row, fill a gap, alter qualification or create an eligible return. A strict price import rejects a single invalid OHLC or volume. Preserve the failed delivery and obtain a corrected export or a new, explicitly bounded pair from the provider.

Each dividend CSV must have the original ex-date, payment date, cash amount, split-adjusted amount, adjustment factor and special flag. Only the original cash amount enters the staged comparison. Inspect exact differences over the overlap with the [independent evidence](HISTORY_EVENTS.md), after the baseline close. The compared count is the union of ex-dates from either source. It equals exact matches plus amount differences and one-sided dates. Empty overlap supplies no positive evidence. A missing row is a discrepancy between sources. Confirm share basis, precision and actual payments separately. These records cannot independently validate the same provider.

Use [qualification](HISTORY_QUALIFICATION.md) to check a specific verified snapshot and the [offline dashboard](HISTORY_DASHBOARD.md) to inspect results. Leave out `--inventory` or `--events` when unavailable. A blocked qualification prints JSON and exits 2. The dashboard can still render.

## Compare two price snapshots

After each [import](#capture-and-replay), compare the new ID with a prior delivery from the same provider to detect revisions. Repeat with a second provider to look for disagreements. Choose the ETFs and intended overlap **before** inspecting the returned rows. Both endpoints must be completed XNYS sessions within both requested cutoffs. Each capture can contain additional history.

```sh
export QL_HOME="$HOME/.quantlab"
umask 077
uv run --locked --offline python -m quantlab history list
uv run --locked --offline python -m quantlab history compare "$NEW_ID" "$REFERENCE_ID" \
  --symbols SPY BIL --start 2024-01-02 --through 2024-12-31 \
  > "$PRIVATE_DIR/comparison.json"
```

Use two distinct full snapshot IDs and a fresh private output path. The command replays both captures from their original files, writes JSON to standard output and leaves the archive untouched. Keep the report private because it contains example observations. A failure to replay or an invalid request exits 1. Inspect the JSON even on exit 2.

Schema 2 reports show up to five examples in each list by default. Add `--all-differences` for every level mismatch, daily return breach, drift breach, missing date and unexpected date. The expanded report can be large. This changes `example_limit` from 5 to null and leaves counts, statuses and input hashes unchanged.

| Overall result in priority order | Exit | Interpretation |
| --- | --- | --- |
| REVIEW | 2 | Unexpected date, disagreement in comparable fields or excessive adjusted-return drift. |
| INCOMPLETE | 2 | Missing data on either side, including identical gaps or an entirely absent symbol. |
| UNVERIFIED | 2 | A field has uncertain units or the price files may be a reimport. |
| AGREE | 0 | The requested observations agree under the stated rules. |

Read `funds.SPY.fields.close` and `funds.SPY.fields.volume` separately. Each field reports expected, compared and difference counts. Check coverage on both sides even when a disagreement takes priority over a gap. The fingerprints bind the selected sessions and normalized inputs. The two snapshot IDs identify the full originals.

- Raw OHLC must match exactly as numbers. For adjusted closes, `differences` counts consecutive daily returns that differ by more than one basis point. `max_abs_daily_gap_bp` includes differences within tolerance.
- Check `drift_count` even if all daily returns pass. At each paired close, divide candidate growth since the start of the uninterrupted run by reference growth over that same period. Subtract one and multiply by 10,000. A magnitude above one basis point triggers review even if the series later converge. `peak_relative_gap` gives the largest absolute divergence with its sign, start and date. A gap resets the starting close and leaves `end_relative_gap_bp` null for the full window. Constant rebasing cancels. For example, a move from 100 to 100.008 to 100.016 against a flat reference breaches the drift limit at 1.6 bp with both daily gaps below 1 bp.
- As-traded share counts are compared exactly. EODHD volumes use a post-split basis that can change across captures. Whenever either side uses that basis, volume stays diagnostic even if the numbers match. Verify split history through retrieval before interpreting a difference.
- For levels, `differences_over_one_percent` counts absolute discrepancies exceeding 1% of the absolute reference value. `over_one_percent_examples` locates those dates. `largest_difference` and `largest_percent_difference` can fall on different dates. A zero reference has no percentage, so mismatches there count under `differences_from_zero`. Even a small difference in an exact field still triggers review.
- For level mismatches, `adjacent_reference.next` counts how often the candidate value equals the following reference session, among mismatches with that neighbor available. The previous session is checked separately. Repeated values can match by chance. Investigate session labels, reporting cutoffs and units before drawing conclusions. No rows are shifted or replaced.

Check `possible_reimport` before counting a second observation. Identical source price files without two distinct recorded retrieval times prevent an overall AGREE. For EODHD the timestamp comes from that symbol's price response. For Marilux the test uses the owner-reported bundle time and the hashes of the group's original CSVs, even inside repacked ZIPs. Import times do not establish retrieval. Reformatting or regrouping files can change their hashes, so a clear flag cannot prove independent sourcing.

Agreement measures the specified price window only. A capture can still have `capture_status=REVIEW`. Two vendors can share upstream data and repeated deliveries can contain the same error. Resolve conflicts against primary records, check [corporate actions](EVIDENCE.md) and run [qualification](HISTORY_QUALIFICATION.md) separately. No comparison approves research.

### Diagnose ETF discrepancies

Use `history diagnose` to investigate a single capture or explain raw price conflicts. It replays the snapshot and any reference snapshot or inventory. Choose one reference per report. With no reference it still checks the candidate's bars and reported actions.

```sh
export QL_HOME="$HOME/.quantlab"
umask 077
uv run --locked --offline python -m quantlab history diagnose "$NEW_ID" \
  --symbols EEM EFA --start 2007-05-30 --through 2026-12-11 \
  --inventory "$STAGED_ID" --all-differences > "$PRIVATE_DIR/diagnostics.json"
```

Use a fresh private output path. Replace `--inventory` with `--reference "$REFERENCE_ID"` for a second snapshot. For GLD alone, use `--gld-workbook "$FILE" --gld-sha256 "$EXPECTED_SHA256"` with the sponsor's US GLD Historical Archive XLSX. The optional digest from your receipt is checked before parsing. Without it the report records the file hash for future replay. A hash alone cannot establish authenticity. The reader preserves literal Closing Price and Daily Share Volume cells, rejects ambiguous rows and skips holidays.

Schema 2 is the default. Add `--schema 1` to the original commands when replaying earlier reports. The command exits 0 when the diagnostic completes, even with findings. Invalid inputs and replay failures exit 1. Check each fund's `limitations` first. It highlights absent references, unavailable ledgers, incomplete coverage, unexpected dates and gaps that leave no intervals to check. Two snapshots with identical price files and no distinct recorded retrieval times get a possible reimport warning. This check does not establish independence and does not apply to staged files or workbooks. Use `history compare` separately for the exact comparison status and adjusted-return drift.

Each fund reports coverage, input hashes, and findings grouped by reason. Check `usable_sessions` against `expected_sessions` first. Missing or invalid bars interrupt comparisons. Duplicate dates are rejected. Each group includes severity, resolution, count, up to five examples and a largest example where applicable. Add `--all-differences` for all examples. Groups can overlap. Use the counts in `closes` and `closes.price_returns` for distinct sessions and intervals.

- **Adjustments.** For prior close per new share P, current close C and cash per new share D, compare adjusted growth with (C + D) / P and C / (P − D). A cash-date economic gap over 1 bp is consistent with backward adjustment only when both the backward return gap and relative factor error are within 1 bp. A convention explains arithmetic only. `checked` counts economic returns. `backward_checked` excludes nonpositive denominators. Each test reports its own count above 1 bp. Unexplained discrepancies and economic moves of at least 30% stay visible. Missing action coverage disables this check. A first-session action lacks a prior in-window price.
- **Close differences.** Signed gap in basis points equals 10,000 × (candidate / reference − 1). Levels above 1 bp and above 10 bp have distinct groups. Every unequal close retains its precision label, including gaps within half a cent. A cent tail requires both values within $0.00000000000003 of the same cent. The range check applies this test separately to the violated high or low. The original values remain unchanged.
- **Return impact.** Each feed uses its own consecutive raw closes, excluding cash, with the candidate's reported split ratio applied to both. Without ledgers these returns are explicitly unadjusted. `into` and `out` show the adjacent intervals. A missing interval is null. A sign flip requires strictly opposite signs. Schema 2 reports reversals that disappear when cent tails are removed separately under `precision_sensitive_direction_flip`. The original values still determine the return gap. An interval can reflect two disputed endpoints, so these gaps cannot establish which observation is wrong.
- **Volume.** Compare candidate to reference by split period. When one feed uses post-split volume and the other as-traded shares, the hypothesis uses the post-split feed's own ledger through its recorded cutoff. Later splits can affect historical volume even when the price window ends before the split. The ratio is inverted if the reference uses post-split shares. Missing coverage, non-session splits or a conflict with a known split withhold the hypothesis. The median observed ratio and parity counts remain available. No volume is rescaled. Schema 1 used only candidate splits within the price window.
- **Other warnings.** Open, high or low gaps above 10% of the candidate field, closes outside the other feed's range and repeated close/volume pairs warrant review. Identical raw bars have their own category.

The [diagnose_bars function](src/quantlab/bar_diagnostics.py) also accepts normalized fixed-point strings directly. Supply an independent ordered session list, full candidate OHLCV bars with adjusted closes, and optional raw OHLCV or close/volume reference rows. Supply both dividend and split ledgers or omit both. Empty lists mean explicitly reported zero events. For direct calls, validate the source and calendar yourself. Pass `volume_splits` for the full relevant post-split ledger from the first session through retrieval. Omitting it allows only the candidate's in-window hypothesis. Pass `None` to withhold the hypothesis. This USD ETF diagnostic has no release or approval authority. Its severity labels prioritize review and leave historical validation, qualification and immutable captures unchanged.

### Reuse the check for another daily dataset

Call [verify_series](src/quantlab/data_verification.py) once per instrument or contract from a trusted reader. This synthetic example has matching settlements and a displaced volume.

```python
from quantlab.data_verification import verify_series

sessions = ["2024-01-12", "2024-01-16"]
reference = [
    {"date": sessions[0], "settlement": "20", "volume": "10"},
    {"date": sessions[1], "settlement": "21", "volume": "25"},
]
candidate = [dict(reference[0], volume="25"), reference[1]]
report = verify_series(candidate, reference, sessions=sessions,
                       fields={"settlement": "exact", "volume": "exact"})
assert report["fields"]["settlement"]["status"] == "AGREE"
assert report["fields"]["volume"]["adjacent_reference"]["next"]["matches"] == 1
```

Supply unique ascending ISO dates, fixed-point strings and a rule per field (`exact`, `adjusted_return` for positive levels, or `diagnostic` for uncertain units). Use `all_differences=True` to expand the examples. Provide the full expected session list independently. The function treats all supplied observations outside it as unexpected. The reader must verify source hashes, restrict the window, validate field semantics and retain provenance. For derivatives, match contract, expiry, multiplier and trading calendar first. Include option strike, type and deliverable when applicable. The ETF command accepts existing Marilux and EODHD snapshots only.

## Review several deliveries together

Run `history reconcile` against one verified snapshot. The command accepts up to twenty deliveries in any combination of existing inventory IDs and new Marilux folders. Use one folder per original retrieval. The following example stages two folders, checks a prior inventory and prints a private JSON report. Set the cutoff to the date requested from the provider and use a snapshot with that same cutoff.

```sh
export QL_HOME="$HOME/.quantlab"
umask 077
uv run --locked --offline python -m quantlab history reconcile "$SNAPSHOT" \
  --inventory "$PRIOR_INVENTORY" --events "$EVENTS" \
  --marilux "$FIRST_DELIVERY" --marilux "$SECOND_DELIVERY" --through 2026-12-11
```

The command runs offline. It validates every folder, replays archived files and checks evidence hashes before publishing any new inventories. Publication is exclusive per inventory. After an interrupted write, check `history list --staged` before resubmitting files. Duplicate deliveries in the same command are rejected. For a read-only replay, supply all keys under `deliveries` from the JSON report. Add `--format markdown` for a human-readable report.

```sh
uv run --locked --offline python -m quantlab history reconcile "$SNAPSHOT" \
  --inventory "$PRIOR_INVENTORY" --inventory "$FIRST_ID" --inventory "$SECOND_ID" \
  --events "$EVENTS" --format markdown
```

- `baseline` gives the snapshot's qualification, blockers and common-window checks. Only the original snapshot supplies those prices. A successful reconciliation command means the report was produced. Use `history qualify` for a blocking exit code.
- `deliveries` records the original file hashes, missing sessions, invalid bars, exact cash comparisons and adjacent price counts for each retrieval. The command never joins raw and adjusted prices from different deliveries. A staged timestamp records inventory creation. Keep actual retrieval times and settings separately.
- The paired checks compare adjusted OHLC proportions with the raw bar within one basis point. They cannot establish the terminal anchor or share units. When both action ledgers overlap, the report also checks reconstructed returns and backward adjustment factors. On independently documented cash dates without reliable split coverage, `conditional_cash` separately screens adjacent pairs assuming no simultaneous split. It records skipped and provisional dates and cannot verify a split or authorize a return.
- Each delivery can also be compared with the pinned snapshot on overlapping usable dates. Raw OHLC differences use exact numeric values. Adjusted returns are compared at a 1 bp threshold on adjacent sessions so different price anchors do not create a flag. Unavailable and invalid bars contribute no comparisons.
- The conditional cash screen reports the adjusted, price-only, cash-plus-close and backward-adjusted returns on flagged dates. Close pricing precision can make two conventions indistinguishable at the 1 bp threshold.
- A scheduled ex-date remains provisional even when the cash matches. With mixed annual reports, only matched dates drawn from a schedule count as provisional. A provider receipt under review makes all its matches provisional.
- `queue` indicates where to obtain a pair or inspect an existing one. Full staged coverage counts usable dates within one delivery. Review flags and provenance before strict import. No snapshot, trading input or approval is created.

## Capture and replay

Use a private `QL_HOME` outside all checkouts and synced folders. Choose the last completed XNYS session you meant to collect. A stale export should show a trailing gap. Do not move the cutoff back to hide one.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history import \
  --marilux "$EXPORT_DIR" --issuer "$ISSUER_DIR" --through 2026-12-11
uv run --locked --offline python -m quantlab history list
uv run --locked --offline python -m quantlab history verify "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab history verify "$SNAPSHOT_SHA256" --current
```

Use the full ID printed by import or list. Import and verify print a private JSON report. Success means the command completed. Check `status` before interpreting the result. List checks the manifest identity. Verify also hashes every input and normalized object, reruns parsing, session coverage and event reconciliation, and compares canonical bytes. Keep the checkout revision and locked environment available for replay. A later change to a check can require the original revision.

New captures use schema 2. For a schema 1 report, `verify --current` first checks the original manifest and panel byte for byte. It then reports a separate `current_assessment` for the same inputs, cutoff and observation time. The `verified_snapshot` ID belongs to the original. Neither command writes a replacement. If a stricter structural check now rejects an older input, use the original checkout to verify the old receipt and investigate before reuse.

Each capture has its own UTC observation time and SHA-256 manifest in `$QL_HOME/history/snapshots`. Byte-identical objects are shared under `history/objects`. The normalized hash identifies the panel independently of the observation time. A locked writer syncs the objects before publishing the manifest exclusively. An interruption can leave unused objects. Retrying never replaces a prior capture. Store the snapshot ID separately for independent verification. Local hashes alone do not authenticate a source. Keep these files private and include them in encrypted backups.

## Input contracts

**Marilux** accepts a folder with a `bundle.toml` and two named original exports. Repeat `--marilux` for disjoint groups of ETFs from the same collection. Keep different vintages separate. Use ZIPs containing one CSV per ticker or grouped CSVs with a ticker column. Use the actual download settings and dated terms reference. This example assumes you verified the raw units. If retrieval time is unknown, omit it and the import time will serve as an upper bound.

```toml
raw_file = "unadjusted.zip"
adjusted_file = "adjusted.zip"
source_url = "https://marilux.dev/en/data"
terms_reference = "https://marilux.dev/en/terms reviewed 2026-12-12"
[settings]
provider = "Marilux"
frequency = "daily"
session = "regular"
timezone = "America/New_York"
currency = "USD"
volume_basis = "as_traded_shares"
raw_adjustment = "unadjusted"
adjusted_adjustment = "splits_and_dividends"
```

Both price files need positive, consistent OHLC and volume. Explicit daily raw and adjusted filename labels must match their roles. The receipt distinguishes the import upper bound from an owner-reported retrieval time. Combining groups with different New York retrieval dates or unknown retrieval times raises a review issue. A shared day still cannot prove identical revision history.

The optional `--issuer` folder supports the existing State Street SPY/BIL evidence format. It contains [distributions.xlsx](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx), [split.pdf](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) and `receipts.json` with a `source_sha256` mapping from both filenames to reviewed hashes. The adapter checks those hashes, reads the first distribution sheet, sums dividends and both capital-gain columns on each ex-date, and omits zero cash. It uses the previously reviewed BIL one-for-two reverse split on 2017-11-30 and checks paired volume units. It does not extract terms from a new PDF. Reconfirm that schedule and workbook currency before extending this evidence. Other Marilux funds remain unverified for actions.

The issuer cadence check retains zero-cash rows when counting observations. A gap longer than 55 calendar days for BIL or 120 for SPY, including either edge of the price window, triggers review. These are conservative screening choices for monthly and quarterly records. They cannot prove that every distribution was supplied.

**EODHD** takes one completed local receipt folder using the [collector format](collector/README.md). Use the [historical downloader](EODHD_HISTORY.md) to plan, collect and replay a bounded ETF backfill. Keep credentials and request URLs with tokens out of all inputs.

```sh
uv run --locked --offline python -m quantlab history import \
  --eodhd "$RECEIPT_DIR" --through 2026-12-11
```

Supply `receipt.json` with `source` EODHD, `status` collected or review, `flags` and `files` keyed by response filename. Each entry needs SHA-256 in `sha256`, UTC `received`, `rows`, and ISO dates `first` and `through`. The response files are original arrays named like `SPY-eod.json`, `SPY-div.json`, `SPY-splits.json`. This adapter checks the individual receipt and retains review flags. It cannot verify the collector chain, quota journal or retrieval rights. Use the existing collector verifier for those checks.

Use raw OHLC, adjusted close, reported post-split volume, USD `unadjustedValue` at the ex-date and new/old split terms. The volume is preserved in provider units. [Conversion and independent reconciliation](DATA.md#when-to-change-feeds) are still required before liquidity analysis. Each endpoint must be received after the requested session close and no later than the receipt completion when provided. A reported symbol must match its filename. Review flags follow the affected fund even if the arithmetic matches. A review receipt without named flags affects all its funds. Both action responses must cover the bar request. Missing evidence is `UNVERIFIED`. Explicit empty arrays mean the provider reported no events in that interval.

## Reading the checks

- The `panel` section measures common date coverage independently of inception gaps. Check `common_returns`, `longest_run` and `gaps_by_symbol` before choosing dates. It excludes intervals crossing missing closes.
- Each fund has a [session audit](HISTORY_COVERAGE.md) and a separate validation result. The common count intersects observed trading dates across **all ten**. A partial collection can have useful individual histories and zero common dates. No filling, splicing, rebasing or proxy substitution occurs.
- For each adjacent regular session, let `P` be raw close, `A` adjusted close, `s` new shares per old share and `D` cash per new share. Compare `A₁/A₀` with `s × (P₁ + D) / P₀`. Flag an absolute difference above 0.0001 as `return_gap`.
- A backward adjustment can discount the previous close by cash. Compare `(A₀/P₀)/(A₁/P₁)` with `1/s − D/P₀`. Flag a relative difference above 0.0001 as `factor_gap`. A return gap alone can reflect the convention. Review both checks before attributing an error.
- `cash_diagnostics` helps triage return gaps on cash dates without a simultaneous split. A matching backward factor suggests a convention difference. When both checks fail but adjusted and price-only returns agree within 1 bp, investigate a potentially omitted distribution. Both remain flagged. Neither diagnostic changes a price or credits cash.
- Missing or unexpected sessions, actions without a usable pair, nonpositive implied factors, no adjacent returns and absolute reconstructed moves of at least 30% also need review. Structural failures such as duplicate bars, mismatched raw/adjusted dates or invalid prices abort import. No automatic repairs.
- `PASS` describes these checks only. It cannot establish that all actions were supplied, that historical values were available at the time or that a fund is ready for a new study. Confirm independent sources, unresolved discrepancies, eligibility and the research decision separately.
