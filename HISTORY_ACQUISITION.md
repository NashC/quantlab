# Prepare historical price downloads

The offline assistant selects original Marilux daily raw and standard split-and-dividend ZIPs and makes private copies for [staging and import](HISTORY.md). It leaves Downloads and the research archive unchanged. It never requests an export, spends a quota, fills a gap, approves data or runs a portfolio study.

## Plan a single pair

Before requesting two free exports, preview a group of up to five funds with the locked exchange calendar. This works offline before a future cutoff. A plan cannot establish that a close has occurred, that the vendor has posted prices or that an export is free.

```sh
umask 077
PLAN_DIR="$(mktemp -d "$HOME/quantlab-plan.XXXXXXXX")"
CUTOFF=2026-12-14
uv run --locked --offline python -m quantlab history-acquire plan \
  --symbols SPY IEF BIL --start 2003-09-10 --through "$CUTOFF" > "$PLAN_DIR/plan.json"
```

For the December 14 capture, expect 5,853 sessions each for SPY and IEF and 4,918 for BIL. The transfer window starts at 21:00 UTC and ends just before 14:30 UTC on December 15. Both completions must fall on one New York date. Keep the study end on December 11. The plan’s settings are requirements to check against source evidence. [Marilux’s daily session FAQ](https://marilux.dev/en/data) describes a regular open and a print at the close including early closes. The intraday session selector has no effect on daily bars. Check volume basis separately.

For this single group, include `--plan "$PLAN_DIR/plan.json"` on **both** scan and prepare. This rejects an otherwise complete pair with a different requested start, ticker grouping, calendar or cutoff. A mismatch exits 1. If scan finds price issues it returns the diagnostic draft and exits 2 before checking the plan. Keep the original plan beside the receipt. When scan succeeds with a plan, the draft carries the SHA-256 of its canonical JSON. Preparing that draft requires the matching plan. Adding a plan at preparation also binds a previously unplanned draft. Import and replay rebuild coverage from the ZIP bytes and recompute the plan identity using the calendar. Older unplanned receipts remain replayable. For disjoint groups use the ordinary scan without a plan.

## Scan one retrieval

Use the **requested** completed XNYS session as the cutoff. Download all groups on one New York day, after that close and before the next open. For a fresh capture, use the latest completed session and keep the study window fixed separately. Record the actual UTC completion of every download. Choose a new private working directory outside Git, synced folders and the archive.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
WORK="$(mktemp -d "$HOME/quantlab-acquisition.XXXXXXXX")"
DOWNLOADS="$HOME/Downloads"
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
