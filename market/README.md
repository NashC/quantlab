# Private market data and dashboard

The Pi collects the secondary feed. The [Mac backup](../collector/backup/README.md)
restores and verifies its encrypted archive. This separate Mac job reads the verified
collector checkpoint, follows the original SPY/BIL discrepancies, and creates a
versioned local Parquet store and offline health page. It makes no market requests.
Only completed batches enter the tables. Failed, missed and interrupted attempts
remain visible in backup status and alerts.

## Open the pages

```sh
base="$HOME/Library/Application Support/QuantLab"
open "$base/Market/health.html"
# After selecting a development run
open "$base/Market/dashboard.html"
```

**Data health** expands on Overview. The time shown is the generation time in New
York. Check the timestamps and reload the file to see a later refresh. The two
archive checks, daily status, weekly comparison, alert monitor and Parquet snapshot
are distinct. A verified backup can contain a failed collection. Waiting means no
daily session was due at the last check. A fresh alert monitor can coexist with a
review that was already reported.

**Reference data** appears when the [Mac reference checks](../REFERENCE.md#scheduled-checks-and-encrypted-recovery) are enabled and a research backup has completed. It shows the evidence from the verified research restore. Only the Treasury series renew automatically. Other rows describe the latest manual imports. Use the full receipt in the private backup status for offline replay. These data remain separate from the EODHD Parquet store.

**Daily ETF coverage** shows the session due at export, the latest verified daily
receipt, its local capture time and the backup check time. The table uses one
complete daily receipt. It never fills gaps from weekly data. Scroll across on
narrow screens for endpoints and review flags. SPY and BIL include dividend and
split requests. The other eight symbols have bars only.

- **Current** requires a matching warehouse snapshot and a verified export
  covering the session due when the page was generated. At 18:35 New York time
  on a trading day, an earlier export without today's receipt becomes **Stale**.
  The page keeps the previous bars visible. Only a later export can establish
  a missed session. A known failure remains visible after the deadline, and
  the coverage notes preserve past gaps after collection recovers.
- **Conflicting flags** means the latest receipt and the backup monitor disagree
  on which endpoints need review. The affected row becomes unavailable. Check
  the daily receipt and the matching backup before relying on that symbol.
- **Baseline** means the first receipt. Changed fields count differences across
  the full shared request window with the preceding completed daily receipt,
  including dates before the local Parquet cutoff. Removing a payment can change
  several fields. A split, an empty dividend response or limited overlap can
  trigger review even when zero changes were measured.
- **Unavailable** means the required evidence is missing. Older daily manifests
  lack per-ETF summaries. The next successful refresh with updated tools rebuilds
  them from the verified backup and preserves prior versions.

The investigation uses the latest complete capture across both cadences against
the **initial** pinned 2026 comparison, even as the regular weekly monitor moves
on to newer paper references. Inspect the overlap and capture dates. An event
leaving the rolling window is marked outside coverage. The last comparable amounts
remain visible. Revisions count changes in EODHD observations across comparable
captures, including an absent cash payment during a covered period. A split
suspends the share-volume comparison. No overlap cannot establish agreement.

- The volume difference is EODHD divided by Marilux minus one. Strictly above
  1% in absolute value triggers review. Differences over 100 shares are also
  tracked to follow smaller corrections. Neither screen establishes which source
  is correct.
- The cash difference is EODHD unadjusted USD per share less the reference.
  The review tolerance stays at $0.000001. The five-decimal test rounds the
  reference half up and compares against the full EODHD amount. This can explain
  a magnitude without proving a provider policy. The basis-point calculation
  divides the cash difference by the prior common raw close and multiplies by 10,000.
- The signal and liquidity checks reuse the weekly comparison code. Only SPY
  has a signal. A dash means the comparison did not run. Results cannot authorize
  feed substitution, change the historical protocol or alter a paper decision.

## Reproduce a discrepancy review

Run the [offline investigation](discrepancies.py) from the repository root. It reads the original comparison pin and the earliest and latest complete receipts in one verified warehouse manifest. Save the printed JSON privately with the manifest digest. No request or refresh is made.

```sh
base="$HOME/Library/Application Support/QuantLab"
version="$(cat "$base/Market/CURRENT")"
"$base/MarketTools/venv/bin/python" -B market/discrepancies.py --version "$version"
```

- `checks` contains one entry if the earliest and latest captures coincide. Check the session range and observation counts before interpreting any empty list. The `history` section preserves the warehouse's intermediate revisions and out-of-coverage statuses, including smaller volume gaps tracked for follow-up.
- `followup` is null until a second capture exists. It then compares every originally flagged observation to its latest value. A null `changed_since_baseline` indicates a date outside coverage or an incomparable split. A false value means equal endpoints, even if intermediate revisions occurred. An extra payment later removed on a still-covered date is marked withdrawn and counts as a revision. The original `history` remains specific to the warehouse build that wrote it.
- The report checks the entire requested session span after the warehouse cutoff, including both edges and matching action coverage. Cash uses paired ex-dates only for precision tests. Compare `nearest_5dp` (half up) and `truncated_5dp` with `paired`. Unmatched payments remain flags. The absolute gap in basis points is omitted without a comparable prior close. A precision match cannot establish provider policy.
- Each affected window substitutes **only** volumes flagged above 1% into the primary series, holding closes and other volumes fixed. The percent difference divides the substituted 20-session median dollar volume by the primary median and subtracts one, times 100. `changed_screens` compares both feeds in full. A split suppresses the volume experiment. Days beyond the fixed reference remain untested.
- Use the baseline receipt and the first later capture to check whether either discrepancy changes. Preserve original tolerances, source hashes and open issues until independent evidence explains them.

## Install or refresh on this Mac

From the checkout root, after at least one successful weekly backup and a pinned
comparison, run the installer. It uses Homebrew Python 3.13 and uv. The initial
installation can download the locked wheels. No changes to the research environment
or the Pi are needed.

```sh
sh market/install-mac.sh
base="$HOME/Library/Application Support/QuantLab"
launchctl print "gui/$(id -u)/local.quantlab.market"
"$base/MarketTools/venv/bin/python" -I -B "$base/MarketTools/market/refresh.py"
```

The installer copies trusted scripts into MarketTools and registers a separate
user LaunchAgent at login and minute 45 of each hour, after the scheduled backup
at minute 35. It needs the logged-in Mac, access to its collector Restic password
in Keychain for new restores and enough disk space. It uses the last verified local
snapshot and never initiates a Pi export. A concurrent or failed backup can defer
the refresh until the next hour. Check the last exit code and the page timestamp.
A failed warehouse refresh leaves CURRENT intact and attempts to publish an
unavailable status. The Mac alert job checks the refresh agent and the timestamps of health.html and,
when selected, dashboard.html. It warns after 100 minutes without fresh output.
To pause, boot out the agent and move its plist out of LaunchAgents.

```sh
launchctl bootout "gui/$(id -u)/local.quantlab.market"
mv "$HOME/Library/LaunchAgents/local.quantlab.market.plist" "$base/MarketTools/"
```

### Include the research dashboard

From the repository root, use the synced research environment and set
`DEVELOPMENT_ID` to an existing completed development UUID from the private archive. The renderer verifies
archived artifacts. The adapter pins its rendered HTML by digest. The scheduled
job only inserts updated health information into a copy of that page. Repeat after
choosing a different run or changing the research UI.

```sh
uv run --locked --offline python -B market/health.py --run "$DEVELOPMENT_ID"
```

For a presentation-only upgrade, save the current digest and require the same
embedded research payload. Use the same completed development ID.

```sh
base="$HOME/Library/Application Support/QuantLab"
prior="$(cat "$base/Market/DEVELOPMENT")"
uv run --locked --offline python -B market/health.py --run "$DEVELOPMENT_ID" --expect-pin "$prior"
```

A changed pin, changed payload or unavailable warehouse prevents the switch.
The scheduled writer and manual upgrade share a file lock. The upgrade stages
the combined page first and restores the old pointer if its final rename fails.
A deliberate change of run or payload schema needs the original unguarded
selection command after reviewing the differences. Retain the previous digest
and installed tools until the next scheduled refresh verifies both pages.

The script uses the local ~/.quantlab archive. The combined page contains private
derived results. Keep Market and MarketTools on a protected local disk outside
Dropbox. The derived cache and HTML are plaintext, owner-only, and reproducible.
They are outside both encrypted backup sets. Preserve the original vault and
comparison evidence. Rerun the installer after changing the collector verifier.

## Verify delivery from the Pi

The [first two scheduled sessions](../P11_OPERATIONS.md) remain visible under `launch_sessions`. The verifier also reconstructs the full SPY/BIL discrepancy history from the original comparison pin and restored observations.

Run this from the repository root after the scheduled backup and page refresh. The installed market environment supplies DuckDB. The Mac needs access to the existing collector Keychain item.

```sh
umask 077
base="$HOME/Library/Application Support/QuantLab"
work=$(mktemp -d "$HOME/.quantlab/history/delivery-XXXXXXXX") || exit 1
"$base/MarketTools/venv/bin/python" -B market/verify_delivery.py --compare-pi > "$work/report.json"
```

To verify continuity across scheduled checks, add `--previous-live "$earlier/report.json"` alongside `--compare-pi` and write to a fresh destination. Use an untouched earlier live JSON report from the same activation and comparison reference. The current encrypted restore must reproduce all earlier weekly, daily and supplemental receipts in order, including counts and revision results. The verifier also rebuilds the earlier launch and commissioning summaries, reconciles supplements with daily quota totals and rejects newly appearing receipts completed by the time of the earlier check. Investigate clock differences or backfills before continuing the chain. Same-day quota totals may increase as requests arrive. A changed or missing receipt, a decreasing charge count, or a local-only comparison stops verification. The output records the previous file’s SHA-256, observation time and retained counts. Preserve that file independently. This comparison does not authenticate the earlier file or prove a timer ran.

The optional `--compare-pi` requests a fresh, bounded export over SSH and matches its digest to the checkpoint. Omitting it leaves `pi_export_matched` null. Neither mode starts a collector, changes the warehouse or contacts EODHD. The verifier restores the exact encrypted snapshot to a temporary directory and replays receipts, indexes, reservations and revisions. It checks every row returned by all three warehouse queries one microsecond before each completion, at completion and at the audit time. It compares the daily coverage block on both pages and reads the alert monitor.

The check also compares each individual Parquet partition with the restored rows, including rows invisible to cutoff queries. Both pages must contain a single daily coverage panel and the expected collector snapshot prefix. Once a daily receipt exists, the alert check must have run since the collector backup check. Allow the monitor and pages to refresh before interpreting a mismatch.

Exit 2 means more observations are needed. Expect `WAITING` before the first session. A later successful capture cannot replace a missed first session. After the first capture check ten symbols, 14 sources, attempts, retries and the UTC budget. Require 14 compared endpoints in every subsequent capture and inspect changed fields even if the count is zero. Exit 0 means the delivery and revision checks passed. Review flags still require investigation. Exit 1 indicates an error or operational issue such as a missing session or a stale page. A newer Pi export can simply be ahead of the Mac. Check the service timestamps and allow the scheduled backup and refresh to catch up. Follow [O1–O3](../ROADMAP.md#live-collection-checks) for the separate timer and service checks.

For deployments with the [action supplement](../collector/README.md#rotating-action-supplement), inspect `status.actions` separately. Check the completed date-to-symbol mapping, next symbol, review flags, failed and missed attempts. These receipts are verified on restore. They are separate from the 14 daily sources and the daily and weekly Parquet tables. A primary delivery pass can coexist with a supplemental gap.

The commissioning report lists incomplete comparisons under `revision_gap_dates` and `action_revision_gap_dates`. The first daily receipt and the first supplement for each ETF establish baselines. Later receipts require 14 primary comparisons or two action comparisons respectively. Insufficient overlap on a completed pair causes `ATTENTION`, even after a later successful pair. A missed first delivery also needs investigation. Allow the monitor and both pages to catch up with a new backup before repeating the check.

The P9 verifier adds a `commissioning` section and individual page checks. Its scope is `live` only with a matching fresh Pi export. A local restore alone has scope `local_restore`. An empty stream may indicate a busy collector lock. Check the service and retry after the active job. A different digest requires checking the backup checkpoint. Preserve both sources.

A primary receipt can arrive before the supplemental deadline. During that interval a pending action date yields `WAITING` and exit 2. A failed or overdue supplement yields `ATTENTION` and exit 1. The `primary_review_dates` and `action_review_dates` lists remain available even after operational checks pass. Inspect the corresponding flags and changes. Successful commissioning does not qualify the prices.

## Query one version

```sh
base="$HOME/Library/Application Support/QuantLab"
cd "$base/MarketTools/market"
../venv/bin/python -B - <<'PY'
import warehouse
version = (warehouse.ROOT / "CURRENT").read_text().strip()
print(version)
with warehouse.connect(version=version) as db:
    print(db.sql("""
        SELECT symbol, min(session), max(session), count(*)
        FROM bars_at('weekly', current_timestamp) GROUP BY symbol ORDER BY symbol
    """))
    print(db.sql("""
        SELECT vintage, symbol, kind, included_rows, flagged
        FROM sources_at('daily', TIMESTAMPTZ '2026-12-14 23:45:00+00')
        ORDER BY symbol, kind
    """))
PY
```

Save the full manifest ID and an explicit UTC cutoff with any analysis.
The *_at functions select the latest **entire** completed receipt of the specified
cadence at or before the cutoff. Before the first capture the result is empty.
A missing distribution stays missing after a correction. Historical session dates
do not imply availability before collection. A comparison run today uses the pinned
reference retrospectively and is unsuitable as an as-of signal.

| All vintages | As of cutoff | Contents |
|---|---|---|
| bars | bars_at | Decimal prices, integer share volume and adjusted close |
| actions | actions_at | USD distributions with optional schedule dates, original split terms |
| sources | sources_at | Every endpoint including empty ones, original and included counts, flags and hashes |

Use receipt and symbol for within-batch joins, plus session for events. The
weekly and daily streams overlap. Summing rows across vintages double counts
sessions. SPY and BIL have action endpoints. The other eight ETFs only have bars.
The 2026 boundary applies to bars and events. Source metadata records the original
request bounds. Dates before 2026 remain in the original collector backup.

An in-memory DuckDB connection opens only the partitions named by a verified
manifest. Each manifest binds the collector snapshot, receipt hashes, calendar,
comparison pin, build fingerprint and partition hashes. New batches reuse existing
partitions when the builder is unchanged. A bidirectional row comparison checks
each Parquet write before publication. Changed inputs, bad hashes or a failed
restore stop publication. Investigate any damage before rebuilding in a separate
empty private folder. No automatic deletion or compaction runs.

## Offline tests

From the checkout root, use a separate environment. The tests use a synthetic Pi
archive and an in-memory substitute for Restic. No credentials are needed.

```sh
cd market
export UV_PROJECT_ENVIRONMENT="$(mktemp -d)/venv"
uv sync --locked --no-build
"$UV_PROJECT_ENVIRONMENT/bin/python" -B -m unittest -v
```

The delivery verifier lists successful rotating receipts under `supplements`. It counts only the two action requests and their retries as new calls. `primary_and_supplement_attempts` includes the matched primary batch once. `other_utc_day_charges` covers the remaining ledger charges, which may include independent requests. Compare these values with the daily charged total and local limit. The monitor must recognize the activated supplement. A missing or failed supplemental day now causes exit 1 while the report preserves the primary result.
