# EODHD Historian archive

The Mac keeps the data private. The Pi holds the encrypted credential. The [All World plan](https://eodhd.com/help/plans) covers daily prices, splits and dividends, including delisted symbols. The [personal storage terms](https://eodhd.com/help/storage) allow private retention. Keep data, receipts, credentials and database files outside Git.

## Start with the existing ETF warehouse

Use the installed tools from the repository root. These commands make no market data requests.

```sh
base="$HOME/Library/Application Support/QuantLab"
history="$base/HistoryTools/bin/python"
market="$base/MarketTools/venv/bin/python"
warehouse="$base/Market/Historian/etfs-20261211.duckdb"
"$market" -I -B market/verify_historian.py "$warehouse"
```

Open the DuckDB file read-only. Query `longest_capture` for coverage and `selected_prices`, `selected_distributions` and `selected_splits` for one consistent delivery per ETF. Selection prefers the latest last session, then the earliest start and the latest capture. The base tables include overlapping deliveries. Joining those by ticker alone duplicates observations.

```sql
SELECT ticker, first_session, last_session, bars, missing_sessions, excluded_quotes,
       check_status, research_authorized
FROM longest_capture WHERE ticker IN ('SPY.US','IEF.US','BIL.US');
```

The builder reconciles the [original deliveries](EODHD_HISTORY.md) with both backups. It preserves excluded zero-volume observations in the source objects and records counts in DuckDB. The verifier compares the imported fields with the source responses. Rebuild to a new filename with `"$market" -I -B market/historian.py --out "$base/Market/Historian/another.duckdb"`. The database is a rebuildable local copy outside the backed-up archive.

**Quality threshold.** Intake requires an identifiable request, a receipt, a matching digest and readable original data. Retain unusual data with review flags. For a portfolio study, also check session coverage, instrument identity, actions and reconstructed returns for its specific assets and dates. Assess material disagreements against independent evidence and [test sensitivity](RESEARCH_POLICY.md). A flag consistent with dividend discounting explains a calculation difference. It cannot establish an independent closing price. No intake result grants research approval.

## Check the worldwide archive

[Refresh the worldwide analysis database](WORLD_DATABASE.md) to normalize saved histories and [screen incoming data](WORLD_SCREEN.md). This offline process leaves the SQLite writer and quota untouched.

The vintage identifies a resumable run spanning multiple days. It does not claim that all listings existed on the starting date. Keep the vintage unchanged when continuing an acquisition. These checks do not spend quota.

```sh
"$history" -I -B -m quantlab.historian 2026-12-13
"$history" -I -B collector/backup/audit_world.py
```

The SQLite database is `~/.quantlab/providers/eodhd/world/2026-12-13.sqlite`. The `inventory` view shows receipt times, counts, digests and review flags. The `listings` table preserves every active and delisted directory entry. Use market and code together. Reused symbols can refer to different instruments. A single returned history does not resolve that ambiguity. The original `supported` flag describes the initial parser. The queue also handles percent-encoded ampersands.

The Python reader exposes a temporary view over the hash-checked compressed provider responses without making another permanent copy. An empty result can indicate a pending job. Check inventory first.

```sh
"$history" -I -B - <<'PY'
from contextlib import closing
from quantlab import historian as h
with closing(h.connection(h.ROOT / "2026-12-13.sqlite")) as db:
    print(db.execute("SELECT market,population,count(*) FROM listings GROUP BY 1,2").fetchall())
    print(db.execute("SELECT job,issues FROM inventory WHERE state='REVIEW'").fetchall())
    print(db.execute("SELECT provider_json FROM history_rows WHERE job=? ORDER BY ordinal LIMIT 1",
                     ("eod US AAA",)).fetchone())
PY
```

## One-time restart at the UTC rollover

For the December 13, 2026 archive, the Mac job starts at 7 p.m. Eastern on December 13 (December 14 at 00:00 UTC). The Pi checks its own clock before reserving a request. The two processes communicate on one SSH pipe opened while sudo was available. There is no stored sudo password, new listener, or change to sudo permissions. The session cannot reconnect after a logout, reboot or broken SSH connection. The Mac prevents idle sleep for this job. Keep it online with the lid open.

The one-time job uses a private copy in Application Support. Check it from the Mac with the following commands.

```sh
base="$HOME/Library/Application Support/QuantLab/HistorianResume"
cat "$base/2026-12-14.json"
launchctl print "gui/$(id -u)/local.quantlab.historian-2026-12-14"
tail "$base/2026-12-14/errors.log"
sqlite3 -readonly "$HOME/.quantlab/providers/eodhd/world/2026-12-13.sqlite" \
  'SELECT count(*), max(received) FROM inventory'
```

An armed job has verified the archive and exchanged readiness messages with the Pi. The initial inventory contains 54 responses. The progress file counts requested endpoints conservatively. The histories field counts saved responses across price, dividend and split endpoints. A separate one-time Codex check looks for a new response at startup. To cancel this run, unload only its job with `launchctl bootout "gui/$(id -u)/local.quantlab.historian-2026-12-14"`. A request in flight can still consume its reservation.

The worker resumes missing directories with MONEY deferred. Isolated directory HTTP 403 or 404 responses remain pending, with a stop after five refusals. It then checks three responses for the first US ETF before allowing groups of up to 90 endpoints. Empty event lists are retained. Missing or structurally invalid pilot prices, other provider errors, stale backups and insufficient space stop the run. A valid response prefix can be saved even if a later request fails. The worker stops at the earliest of the protected account budget, 9,000 requested endpoints, eligible queue exhaustion or the 10:28 p.m. Eastern request cutoff. A final verification can continue beyond that time.

No new groups begin between minute 28 and minute 42 of each hour. The writer releases its lock for the hourly backup at minute 35 and checks both backup results before resuming. The next scheduled backup after completion covers the last changes. Run the worldwide audit after it finishes.

For a fresh first-history run, install `collector/historian_session.py` and `collector/run-historian-session.sh` beside the updated Pi helper, root-owned with modes 644 and 755 respectively. The command `/bin/sh collector/arm-historian-mac.sh VINTAGE UTC_DAY` accepts two ISO dates in the 80 minutes before the UTC day begins. It requires a catalogue with a US directory and no per-symbol histories. It arms one job immediately. An existing release or started marker prevents a duplicate. This does not create a daily schedule.

## Recurring acquisition

Use the [acquisition forecast](HISTORIAN_FORECAST.md) to check the known queue, observed pace and storage budget. A completed archive still needs [study-specific checks](CLOSE_UNCERTAINTY.md). The one-time job and the recurring job have separate releases and disjoint calendars.

The first recurring window opens Monday, December 14 at 7 p.m. Eastern (December 15 UTC). Each UTC day allows requests from midnight until 20:00 UTC, excluding the hourly backup break and Saturday's weekly collection. The last eligible UTC day is January 9. The Pi enforces the earlier of the subscription policy expiry and January 10 UTC. Neither clock extends the subscription.

The Mac agent checks at minutes 00, 10, 20, 42 and 52 when logged in. During a run it inhibits idle sleep. Leave the Mac awake, online and logged in. It can pick up after a missed interval. The agent checks for the 50 GiB floor, a simultaneous restore and fresh verified backups before each group. A new UTC day starts by matching the current research manifest against the verified restore, checking the previous ledger and replaying new responses. The daily check reuses validation of earlier history rows only if all receipt fields and compressed bytes match the previously verified prefix. The [standalone audit](#check-the-worldwide-archive) always replays every response.

* One private Pi socket accepts only the local nash account over SSH. It exposes no TCP listener. Each service instance handles one framed request using the existing encrypted credential and shared quota lock. A probe checks the deployment without contacting EODHD. The Mac receives no credential.
* The ceiling is 54,000 units per UTC day, up to 300 requests per group. The Pi counts all reservations including failed attempts and whole interrupted groups. Other scheduled jobs retain protected capacity. The provider usage check ignores extra credits and leaves at least 200 included calls unused. A denied request can consume a reservation even without a receipt.
* The queue uses the original vintage, checks the first US pilot, skips existing responses and advances beyond US histories. It keeps MONEY, directory 403s and 404s visible as pending. After five new deferrals in a day, a history 403 or another provider stop, inspect the daily checkpoint before the next UTC window. A partial time or size response reduces the next group size. An interrupted write with extra receipts must reconcile with a subsequent backup before continuing. A failed pilot requires review.
* In the first recurring UTC window, the verified US pilot unlocks one early venue sample. It requests up to 27 missing price, distribution and split endpoints for nine directory-matched London, Toronto and Xetra addresses under the same daily allowance. The sample dispatches in its own bounded group before the main history queue. Saved endpoints, deferrals and resume behavior follow the ordinary collector rules. Subsequent days use the normal queue.
* The file `~/Library/Application Support/QuantLab/HistorianResume/YYYY-MM-DD.json` uses the UTC request date. Check `state`, `error`, `reason`, `current`, `in_flight`, `deferred` and the counts against the live inventory. A `daily.finished` marker suppresses further collection after all eligible work is saved. Deferred and unsupported jobs may remain. Check the final restore with the standalone audit.
* Before dispatch the Mac records the ordered jobs in `in_flight`. If the process dies after the last commit, the next wake checks the exact appended jobs and requires a matching restore before resuming. An unrelated change stops the run. If delivery is uncertain or only part of the batch reached disk before interruption, `provider_stop` prevents replay for the rest of that UTC day. The next day starts with reconciliation and only queues missing jobs. An explicit provider reply with a known cutoff follows the ordinary partial-response rules. A failed readiness probe alone can be retried.

### Diagnose lost collection time

Run `python -B -m quantlab.historian_uptime 2026-12-15` for one recurring UTC day.
It partitions time through the earlier of now or close. Saved group spans include
inter-request pacing and take precedence over the scheduled no-start intervals.
Those breaks take precedence over recorded waits. Other time stays unattributed,
including time before a first recorded wake. A missing receipt cannot prove the
Mac slept or the provider refused service. The active rate excludes unsaved attempts,
local writes after receipt and gaps between groups. Compare it with the rate over
elapsed time and the [closed-window pace](HISTORIAN_FORECAST.md#compare-closed-recurring-windows).

In v3, `stops` contains the first and latest UTC observation of each cause.
`ended` records the next change in cause or dispatch. This interval describes
the worker's wait, not continuous proof of the underlying outage. Check
`phase`, `reason_code`, `last_confirmed_job`, `saved_responses` and `next_action`.
Local requested units remain charged conservatively. The last group's
`group_reserved_units` is null when unknown, zero on explicit pre-reservation
refusal or cancellation before SSH, or the full acknowledged size. The shared Pi ledger remains authoritative.
Historical generic stops retain their original uncertainty.

The Mac stops starting groups 30 seconds before each protected break and
window close. A launch at 18:27:58 UTC on December 16 reached the Pi at
18:28:00. The Pi rejected it before reservation, producing no reply. All
56 restored slots matched 16,800 saved responses. The final 300 remained
charged locally. Check the time again after writing the dispatch checkpoint.
If the process pauses too long before SSH, keep the local charge and record
zero reserved units. Once SSH starts, an empty reply still blocks same-day
retries regardless of arrival time.

The worker saves `checking` before checking readiness and `downloading` before
sending. Rebuild an unissued queue from the archive. After dispatch, only an
explicit empty-body failure of the free usage lookup before reservation allows
a normal retry at the next scheduled wake. The lookup still counts against the
local dispatch ceiling. A paid transport error, malformed response or uncertain
dispatch blocks same-day retries. A complete recovered group needs a matching
restore. For a dispatch spanning a restart and UTC rollover, compare the ordered
receipts and full group manifest with the prior checkpoint after audit. Never
refund an interrupted group. Known HTTP deferrals and time or size cutoffs retain
their existing rules.

For an existing installation upgrade the Mac first during an idle, backed-up
interval. The v3 Mac also accepts the original Pi replies. Install the matching
`collector/historian_request.py` on the Pi only after the Mac upgrade, retaining the
previous file for rollback. The socket starts a fresh process per request. The
one-time Pi installer below is for new installations only. No changes are needed
to the paid policy, service timers or protected job capacity.

### Inspect quota without making requests

Use the read-only quota report for the current UTC day or pass a specific UTC date.

```sh
uv run --offline --locked python -B collector/backup/quota_report.py
uv run --offline --locked python -B collector/backup/quota_report.py 2026-12-14 --json
```

The report reads the verified collector backup index, acquisition checkpoint, SQLite archive and sealed maintenance status. It makes zero network requests and uses zero provider calls. Local slot counts have their own observation time. A future day without a restored observation has unknown slot availability. A slot observation older than the worker update remains visible as historical evidence. The scheduled worker's requested units come from its checkpoint. Archive-linked units cover the full UTC day, and the report also counts receipts requested after the scheduled close. The saved, replayed and restored response counts include their archive prefix counts in the JSON.

The earlier December 14 UTC preflight used 184 of 200 local slots. All 16 remaining slots were reserved for scheduled jobs. The report interprets both the legacy and v2 reservation policies recorded by the installed backup verifier, and shows the newest policy witnessed for the selected date. The worldwide archive had 8,730 saved, replayed and restored responses for that window. The configured paid allowance was 100,000 provider calls. Actual account usage was unavailable from the local ledger.

To include a dashboard reading, pass `--provider-usage PATH` with a private JSON file containing `observed_utc`, `usage_utc_day`, `included_daily_limit`, and `used_units`. Use the time you read the dashboard for `observed_utc` and its reporting date for `usage_utc_day`. The two can differ at midnight. Earlier files with no reporting date remain visible as unconfirmed observations. Keep account credentials out of this file.

To verify the report on a specific batch, add `--quality-snapshot PATH` using the private quality snapshot from that batch. It must identify the same verified checkpoint and digest as sealed maintenance. The report independently checks the archive's replayed and restored counts through that checkpoint, including when newer receipts have already arrived.

### Installation and recovery

1. From a private staging directory on the existing Pi deployment, run `sudo -n /bin/sh ./install-historian-daily-pi.sh` with the matching `historian_daily.py`, `historian_request.py`, `quantlab-historian.socket` and `quantlab-historian@.service`. Verify the socket is owned by nash with mode 600. This is a one-time installation. It keeps the previous helper and leaves the existing timers running.
2. In the Mac checkout run `/bin/sh collector/install-historian-daily-mac.sh --stage` once. After both backups finish, use `--activate` for a fresh install or `--upgrade` while the v2 job is idle. Both paths require the Pi handshake and full local audit. The upgrade checks that the schedule is identical and saves the rollback plist. Check `launchctl print "gui/$(id -u)/local.quantlab.historian-daily"`. Errors go to `~/Library/Application Support/QuantLab/HistorianResume/daily-2026-12-16-v3/errors.log`.
3. To stop future attempts, unload the Mac job with `launchctl bootout "gui/$(id -u)/local.quantlab.historian-daily"` and move its plist out of `~/Library/LaunchAgents`. Disable the Pi socket with `sudo systemctl disable --now quantlab-historian.socket`. An in-flight group can still consume its reservation. Keep receipts, daily checkpoints and quota files intact. Never run two writers. After the term the installed jobs cannot request data without a reviewed code and policy change.

## Continue manually within the paid allowance

The Pi needs an active sudo session and a current [paid policy](collector/README.md#paid-subscription). Check `"$history" -I -B -m quantlab eodhd-history budget` for the shared reservation budget. Existing daily, rotating and weekly work has priority. The [provider quota](https://eodhd.com/help/limits) resets at midnight UTC. A policy expiry is an exclusive local cutoff. It does not confirm a billing date.

The following commands **spend included requests**. First continue directory discovery. The virtual MONEY market returned HTTP 403 during discovery. Defer it explicitly and keep both directories visible as pending. The empty CM directory also needs review. Inspect subsequent refusals individually. Do not infer coverage from a missing or empty directory.

```sh
"$history" -I -B -m quantlab.historian 2026-12-13 --defer-market MONEY --max-calls 87
```

After discovery, run a small trial. Any remaining eligible directories run first. With only MONEY deferred, the first three history jobs fetch prices, dividends and splits for one US ETF. Check actual latency, provider responses, size and backup reconciliation before increasing the batch size.

```sh
"$history" -I -B -m quantlab.historian 2026-12-13 --defer-market MONEY --include-history --max-calls 3 --batch-size 3
```

- The default call limit is zero. Only `--include-history` authorizes per-symbol calls. The queue asks for full available histories without a date filter, with US ETFs first. It budgets three calls per symbol, including instruments where some endpoints may be empty or unavailable.
- Each directory uses one slot. Each history group reserves one slot containing a count and a digest of the ordered jobs. A slot is never refunded. `--max-calls` bounds individual paid requests per invocation. `--batch-size` defaults to one. Groups require explicit Pi policy support. The Pi checks the [account usage endpoint](https://eodhd.com/financial-apis/api-limits), ignores extra credits, keeps 200 included units in reserve and spaces group requests. No purchasing or account changes are implemented.
- Stop on a provider error, time or size limit, or loss of SSH. A completed prefix received by the Mac is committed one response at a time. A transport failure can consume reservations without delivering results. Inspect the failure and restart with the same vintage. A refusal remains pending. Wait for the one-time job to exit before starting a manual run.
- Each run checks available space, reserving 50 GiB, a full simultaneous research restore and a margin. Additional capacity counts each future byte twice. Compressed bytes per symbol vary widely by instrument age. The reserve is a stop condition, not a guarantee the entire world fits. Check backup destination space separately before large runs.
- Run between hourly backups. The writer lock prevents a backup of an in-progress database. After a run, let the [encrypted backup jobs](collector/backup/README.md) succeed before running the worldwide audit. It checks the full live research manifest against the restored snapshot, replays the quota digest and consumes distinct paid slots. A newer unrelated research file also requires a fresh backup. The archive database is mutable and covered by whole backup snapshots.
- The installed Pi helper and wrapper are `collector/historian_request.py` and `collector/run-historian.sh`. Install root-owned at modes 644 and 755 alongside the history helper. Keep the verifier versions synchronized before enabling batch reservations. Preserve prior versions for historical replay.

### Readiness wake for the v3 daily worker

Run the following in the checkout. The default invocation checks eligibility
without starting the downloader. Install once alongside the existing v3 job.

```sh
python="$HOME/Library/Application Support/QuantLab/HistoryTools/bin/python"
"$python" -I -S -B collector/historian_wake.py
"$python" -I -S -B collector/historian_wake.py --install
```

The companion watches backup status and checks every minute as a fallback.
It asks launchd to start the existing daily job without interrupting active work.
Only a backup wait during readiness, a transient connection failure during
the Pi probe, or an explicitly unreserved usage lookup is eligible. The latter
two require two minutes of cooldown. The helper checks for an idle job, an unchanged checkpoint and the expected
v3 configuration without taking the writer lock. The daily worker retains the lock, quota,
archive, UTC cutoff, backup gates, and all dispatch decisions. An in-flight
group or provider stop never triggers a wake. The helper cannot wake a sleeping
Mac. Disable it before replacing v3 with a different worker release.

```sh
label=local.quantlab.historian-daily-wake
launchctl bootout "gui/$(id -u)/$label"
mv "$HOME/Library/LaunchAgents/$label.plist" "$HOME/Library/Application Support/QuantLab/HistorianResume/$label.disabled"
```
