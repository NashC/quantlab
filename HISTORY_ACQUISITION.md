# Prepare historical price downloads

Use EODHD for routine collection and historical coverage. Use Marilux only to investigate a specific discrepancy or evidence gap. The offline assistant never requests a vendor export, spends quota, fills prices or authorizes research. The [Treasury study](PORTFOLIO_STUDY.md) still requires a separate approved Marilux release.

## Check the shared inventory

Use the same private archive across sessions and Git worktrees. Run this before opening an export page.

```sh
export QL_HOME="$HOME/.quantlab"
uv run --locked --offline python -m quantlab history-acquire inventory \
  --start 2003-09-10 --through 2026-12-11
```

The read-only report covers the ten core ETFs by default. Use `--symbols` for a subset. It replays staged deliveries and relevant snapshots, checks original hashes and counts paired XNYS dates inside each delivery. Repeated CSVs remain identifiable across ZIP names and groups. Schema 2 separates three questions.

- **What is already on disk?** Each fund's `unarchived` ranges show which raw and adjusted sessions appear in no archived Marilux delivery. A flagged row still counts as present. Inspect the original before considering any new export.
- **Which files can be reviewed together?** `comparison_ids` lists complete Marilux pairs for one ETF. `common_comparison_ids` lists single records covering every requested ETF. Staged ZIPs must agree on tickers, ranges and sessions. An inconsistent adjustment or missing terminal anchor prevents a reuse recommendation. See `sources` for individual flags.
- **Can the study run?** This inventory confers no approval. `eodhd_complete` describes session coverage only. A complete pair can still have unresolved cash, split, price or provenance issues.

| Marilux result | Next step |
|---|---|
| `REUSE_FOR_REVIEW` | Reuse one existing delivery for diagnostics. Check settings, provenance and adjustment quality separately. |
| `REVIEW_OVERLAP` | Inspect existing partial coverage. Narrow the comparison to uncovered dates or tickers. Keep separate deliveries separate. |
| `ALREADY_REQUESTED` | Coordinate with the existing request. The inventory lists its ID. |
| `NO_COMPARISON` | Use EODHD by default. Reserve a comparison only if the research question requires it. |

Files left solely in Downloads are invisible to this inventory. Check for unstaged originals before spending quota. The command coordinates clients using this checkout's workflow and the same `QL_HOME`. It cannot prevent manual website downloads or requests from older software.

**December 14 reuse review.** Run inventory for each study’s actual fund list. The December 13 SPY/IEF/BIL delivery repeated five CSVs already on disk. The four SPY and BIL price CSVs match the earlier two-fund pair byte for byte, and IEF’s raw CSV matches the earlier staged raw file. The adjusted IEF CSV was the only new price content. The prior SPY/BIL pair covers Q2’s window and both of its completion times are unknown. Its ZIP packaging differs from the later pair. Keep both sets of originals and use the [shared inventory](#check-the-shared-inventory) before any export.

## Recover transfer evidence

Audit one Marilux pair for the intended study dates. Use the original snapshot ID. The command replays the shared archive offline and leaves the snapshot and reservations unchanged.

```sh
umask 077
WORK="$(mktemp -d "$HOME/quantlab-receipts.XXXXXXXX")"
uv run --locked --offline python -m quantlab history-acquire provenance "$SNAPSHOT" \
  --symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11 > "$WORK/provenance.json"
```

The report separates the study window from the capture cutoff. It identifies matching staged inventories by both original ZIP names, SHA-256 digests and cutoff. Identical CSVs inside differently packaged deliveries cannot establish a transfer. The report lists each file’s actual completion time or `null`. Keep the report private.

| Receipt status | What to do |
|---|---|
| `RECEIPTED` | Reuse the reviewed receipt. Inspect any reported coverage failures and run the separate study checks. |
| `RECOVERABLE` | Original Chrome records match the archived pair. Review the settings, rights and transfer records, then use the ordinary scan and prepare workflow. Keep the diagnostic snapshot unchanged. |
| `BLOCKED` | Check the listed alternatives and contemporaneous records. File dates, import time, request starts and quarantine events cannot establish completion. |

Exit 2 returns a complete report with blockers, including a missing reviewed receipt even when the times are recoverable. Exit 1 indicates an error. Never act on an empty or failed report. To check local transfer records explicitly, repeat the audit with both `--downloads "$DOWNLOADS"` and `--chrome-history "$HISTORY_FILE"` and save a separate report. This uses the [same origin and transfer checks](#confirm-the-receipt) as preparation. Both originals must match the archive and finish on one New York day. Each proposed completion must be no later than the first archived observation of that exact ZIP filename and hash. The check includes other verified snapshots and partial staged deliveries. Each observation bounds only the ZIP it matches. The same group membership and per-fund coverage checks used by the research builder apply to archived receipts, including older unplanned captures. Browser URLs and profile paths stay out of the report.

For the [December 13 three-fund snapshot](P14_OPERATIONS.md), the archive audit matched one staged pair to the exact ZIPs. Both completion fields are unset. The original acquisition notes record macOS events.

On December 14, Chrome’s original Default profile still showed both exact filenames as completed. The original browser observations place the completed raw ZIP at or before 19:00:33.482 Eastern and the adjusted ZIP at or before 19:01:11.712 Eastern on December 13. Those observations bound the transfers. Chrome’s Downloads page shows the day and macOS denied access to the History database that could supply the exact `downloads.end_time` values. Leave both completion fields unset until the exact records can be checked.

## Plan a single pair

By default, with `QL_HOME` set, `plan` returns the inventory and exits 2 if a verification reason is absent, any fund already has overlapping Marilux prices or another session reserved an overlapping request. A successful plan reserves up to five funds under the archive writer lock. The request ID goes to standard error. Use this example only for a deliberate investigation.

```sh
umask 077
PLAN_DIR="$(mktemp -d "$HOME/quantlab-plan.XXXXXXXX")"
CUTOFF=2007-09-04
uv run --locked --offline python -m quantlab history-acquire plan \
  --symbols TLT --start 2007-08-31 --through "$CUTOFF" \
  --verification-reason "Check September 4 TLT cash against the issuer workbook" > "$PLAN_DIR/plan.json"
```

Before using the reservation, set `REQUEST_ID` to the ID printed by the planner. Check the saved plan again in case another session has since staged either file.

```sh
uv run --locked --offline python -m quantlab history-acquire check-request \
  "$REQUEST_ID" --plan "$PLAN_DIR/plan.json"
```

`OPEN` means no unreviewed overlap was found at check time. `BLOCKED` exits 2 and lists the affected tickers. An altered plan or closed request exits 1. After staging the files or abandoning a request, run `uv run --locked --offline python -m quantlab history-acquire close-request "$REQUEST_ID"`. This records the closure and keeps previous records. A reservation grants no permission to download or pay.

Without `QL_HOME`, a calendar preview remains available for testing. It cannot serve as a saved plan. A historical cutoff can support a diagnostic but cannot satisfy a fresh transfer window retroactively. For a qualifying capture verify both completion times on the same New York date, session definition, terms and volume basis.

For this single group, include `--plan "$PLAN_DIR/plan.json"` on **both** scan and prepare. This rejects an otherwise complete pair with a different requested start, ticker grouping, calendar or cutoff. A mismatch exits 1. If scan finds price issues it returns the diagnostic draft and exits 2 before checking the plan. Keep the original plan beside the receipt. When scan succeeds with a plan, the draft carries the SHA-256 of its canonical JSON. Preparing that draft requires the matching plan. Adding a plan at preparation also binds a previously unplanned draft. Import and replay rebuild coverage from the ZIP bytes and recompute the plan identity using the calendar. Older unplanned receipts remain replayable. For disjoint groups use the ordinary scan without a plan.

### Replace an unreceipted pair

Use this exception only after exhausting original transfer evidence, checking other delivery options and deciding a fresh **free** capture can help the study. Record those findings in the verification reason. A true `replacement.eligible` describes archive conditions only. Stop if the new pair would leave unresolved blockers that make the download unnecessary.

**December 14 decision.** Reuse the existing Marilux files for both studies. The three-fund pair has no alternative covering Q1. The older two-fund pair is a separate Q2 candidate with identical price CSVs and unknown completion times. No active reservation was found. Reopen a replacement request only when the selected study has a path through the independent split checks and still needs a receipted pair. For Q1, first seek confirmation that a new adjusted export would include IEF’s September 4, 2007 payment. The Marilux cash history checked on December 14 still skipped that date. [Marilux IEF cash history](https://marilux.dev/en/data/IEF/dividends)

```sh
# CUTOFF is the latest completed XNYS session. Keep the original study end for qualification.
uv run --locked --offline python -m quantlab history-acquire plan \
  --replace-unreceipted "$WORK/provenance.json" --verification-reason "$REASON" \
  --symbols SPY IEF BIL --start 2007-05-30 --through "$CUTOFF" > "$WORK/plan.json"
# Set REQUEST_ID to the new reservation ID printed to standard error.
uv run --locked --offline python -m quantlab history-acquire check-request \
  "$REQUEST_ID" --plan "$WORK/plan.json"
```

Use the full original group and the same start as the saved audit. The requested cutoff must be at least the old capture cutoff. Reservation and recheck must occur between the selected close and next open. Both rebuild the report under the writer lock, verify its digest and compare all overlapping Marilux IDs through the new cutoff. A reviewed receipt, an alternative complete delivery, a competing request, new overlapping files or an expired window stops the exception. The reservation retains the old snapshot ID, audit digest and allowed overlaps. Keep the original report, review reason and new plan together. Close the request after use or abandonment. Always prepare both replacement files as a fresh pair with their own verified times. Preserve the original deliveries.

## Scan one retrieval

Use the **requested** completed XNYS session as the cutoff. Download all groups on one New York day, after that close and before the next open. For a fresh capture, use the latest completed session and keep the study window fixed separately. Record the actual UTC completion of every download. Choose a new private working directory outside Git, synced folders and the archive.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
WORK="$(mktemp -d "$HOME/quantlab-acquisition.XXXXXXXX")"
DOWNLOADS="$HOME/Downloads"
CUTOFF=2026-12-11
uv run --locked --offline python -m quantlab history-acquire scan \
  --downloads "$DOWNLOADS" --symbols SPY IEF BIL --through "$CUTOFF" > "$WORK/review.json"
```

The scan checks top-level names matching `*_day_raw_START_END.zip` and `*_day_adj_START_END.zip` with the requested cutoff and a requested ticker in the label. Include every ticker in each group, even for truncated `_etc` labels. ZIP membership, dates and adjustment labels are checked against the embedded CSVs. Each group needs matching symbols, requested ranges and session keys. If multiple deliveries overlap, isolate a single retrieval with original filenames. The scanner rejects duplicate suffixes and never picks a winner by file time.

Exit 2 means the report has outstanding issues such as a missing pair, invalid bars or a terminal anchor mismatch. A malformed or ambiguous input exits 1. Exit 0 means a draft exists for review. The scan checks the first XNYS session on or after the later of each ZIP's requested start and the fund's targeted start. Even when both sides omit the same opening session or internal dates, preparation stops. Identical raw or adjusted closing histories across two funds on the same dates also stop preparation. Missing counts still cover each fund's full target history. Check the requested range against the intended study dates separately. Use [staging](HISTORY.md#incomplete-deliveries) to quarantine defective deliveries.

When the latest completed close advances beyond the prior snapshot, keep the new cutoff for both ZIPs. Run `history verify --staged "$INVENTORY" --events "$ISSUER_DIR"` on the new delivery. Use [return reconstruction](RETURN_RECONSTRUCTION.md) with the original study end date. The older snapshot cannot serve as a same-cutoff reconciliation baseline. Extend split checks to the actual capture date before assessing volume.

## Confirm the receipt

- Enter the actual `retrieved_at_utc` for every file in ISO 8601 UTC format with a Z suffix. Leave an unknown time unset and retain the delivery in staging. Import time, file dates and the last price date cannot establish retrieval.
- Optionally pass `--chrome-history "$HISTORY_FILE"` to **both** commands with the local Chrome History database for the downloading profile. This explicitly requests a read-only query by exact original target path. It requires a single completed record whose transfer started at or after the cutoff close and finished before the next open, matching byte counts, an HTTPS Marilux origin throughout the URL chain and a matching hash when supplied. No browsing records, URLs or profile paths go into the receipt. A missing or ambiguous record stops this route. [Chromium’s download database](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/components/history/core/browser/download_database.cc) stores completion times. [Chrome can omit hashes](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/chrome/browser/download/download_history.cc), so confirm each file is the unchanged original. Use manual timestamps from contemporaneous records when needed.
- Enter the actual [terms](https://marilux.dev/en/terms) review date in `terms_reviewed_on` as YYYY-MM-DD. Verify personal usage rights, the download source and every proposed setting against the exports. Confirm daily regular-session US Eastern, USD, as-traded raw volume, unadjusted prices and standard split-and-dividend prices anchored to the latest close. The ZIP labels alone cannot establish session semantics or volume basis. Leave unconfirmed settings blocked.
- Set `confirmed_originals_times_and_settings` to true only after those checks. Keep all other fields intact. The assistant rescans and compares the exact hashes, groups, settings and any Chrome times before writing.

## Prepare and verify

```sh
uv run --locked --offline python -m quantlab history-acquire prepare \
  --downloads "$DOWNLOADS" --receipt "$WORK/review.json" --out "$WORK/prepared"
uv run --locked --offline python -m quantlab history stage \
  --marilux "$WORK/prepared/delivery" --through "$CUTOFF"
# For one combined SPY, IEF and BIL group
uv run --locked --offline python -m quantlab history import \
  --marilux "$WORK/prepared/BIL_IEF_SPY" --through "$CUTOFF"
```

Use the printed bundle names. For disjoint groups, repeat `--marilux` once per bundle in one import. Each TOML retains both completion times and the digest of the canonical reviewed receipt. The later time bounds receipt of that pair. All times remain owner-confirmed. Keep `acquisition.json` in the parent of the prepared bundle directories. Import checks the original ZIP hashes, capture cutoff and generated settings against that receipt and archives its bytes for replay. Previously archived snapshots without this record retain their original format. Verify the separate inventory and snapshot IDs. An interrupted preparation without that final receipt is incomplete. Choose a fresh output directory for a retry.
