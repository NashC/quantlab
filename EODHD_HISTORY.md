# Historical EODHD downloader

Use this for a bounded ETF backfill. The Mac owns the private batch. The Pi uses its existing encrypted EODHD credential and [shared quota ledger](collector/README.md#shared-eodhd-quota). Only `probe`, `download` and `queue --max-calls` can spend provider calls. No new timer runs.

## Sector and industry queue

Run from this checkout on the Mac with the installed HistoryTools environment. The default queue covers [11 sectors and 17 industries](HISTORY_COVERAGE.md#sector-and-industry-archive) from each first targeted trade through the chosen close. The example expects 68,268 sector prices and 80,844 industry prices. Each ETF has a separate capture with prices, dividends and splits. The research and daily collection panels stay at ten funds.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
python="$HOME/Library/Application Support/QuantLab/HistoryTools/bin/python"
"$python" -I -B -m quantlab eodhd-history queue --through 2026-12-11
"$python" -I -B -m quantlab eodhd-history budget
"$python" -I -B -m quantlab eodhd-history queue --through 2026-12-11 --max-calls 84
```

The first command inspects local plans and replays existing checkpoints offline. The second checks the Pi without provider traffic. Confirm the active `subscription`, its exclusive UTC expiry, and the available slots. The third processes up to 84 endpoints, sectors first. Use `--group sectors`, `--group industries` or `--symbols XLRE XLC` to narrow either queue command. An invocation processes its bounded scope once. To resume after a pause or power loss, repeat with the same cutoff and a new maximum. Recovered responses count against the invocation cap. The Pi charges only new attempts and rechecks capacity under lock.

Before spending, the queue checks both backup inventories, reconstructs the Pi quota checkpoint in numeric slot order and verifies every pinned plan, response, snapshot and history object. Pending additions can still be resumed. Run `"$python" -I -B collector/backup/audit_history.py --preflight` to repeat just this check offline. A full audit also matches individual requests and requires all batches to be complete.

The queue finds matching single-fund plans even under manual batch names. It stops on ambiguous matches, damaged data, truncated windows, transport errors and provider rejections. Inspect the retained checkpoint before resuming a rejected job. Other ETFs can be selected separately. A different cutoff requests a new vintage. The queue imports verified deliveries once by receipt digest, including after a crash between publication and import. Warnings and exact discrepancy dates stay visible even when every requested response is present.

New archive-only plans use schema 3. Cumulative factor checks restart after every gap or action. Older schema 2 plans still replay byte for byte. Where screening differs, `receipt_warnings` preserves the original assessment and `warnings` gives the current one. On flagged cash-only dates, `factor_comparisons` reports the absolute residual in basis points using the prior close and the ex-date close as alternative dividend discount bases. Only consecutive XNYS sessions with both prices qualify. A close fit does not verify the cash amount or remove the original flag.

The ten study ETFs still require every price session. In the sector and industry archive, a response covering both bounds with interior gaps can be preserved for **REVIEW**. Prices must be valid XNYS bars with at least one adjacent return. Archive-only actions on missing or excluded XNYS dates within the window are retained and flagged as unverifiable. Non-session actions are rejected. Flat zero-volume quotes remain in the original response. The normalized series excludes them and the report lists their dates under `excluded_zero_volume`. The verifier flags missing dates and excludes returns across gaps. Never fill missing prices or assume an absent action means zero cash. A provider split factor can also represent a special distribution. In particular, [XLF distributed XLRE shares in September 2016](https://www.sec.gov/Archives/edgar/data/886982/000114036119000834/form424b2.htm). Do not increase XLF share quantities using the vendor adjustment.

Live runs require the standard private archive, active Historian access for new requests and a working encrypted backup installation. They save content-addressed JSON summaries in `~/.quantlab/history/queue-reports`, run both verified backups even on an ordinary interruption, then reconcile completed queues with the ledger and snapshots. A global audit fails if any historical batch is unfinished. The command output includes backup IDs and, on completion, audit results. A stored summary alone cannot establish that the subsequent backup succeeded. Exit 2 indicates incomplete work or review. Exit 1 indicates a failed run or audit. No result grants research approval.

## Purchase decision

For a one-month personal trial, select **Historian · EOD Historical All-World · Monthly** on the [existing account](https://eodhd.com/pricing). The US price displayed on December 13, 2026 was $19.99. Confirm the billing interval, currency and total at checkout. The [plan](https://eodhd.com/help/plans) includes ETF daily prices, dividends and splits. Options require a separate subscription. The extra intraday tier adds nothing needed for this pilot.

Under EODHD's [storage and cancellation policy](https://eodhd.com/help/storage), qualifying non-professional users can retain downloaded data and encrypted backups for private, non-commercial use after cancellation. Do not redistribute them. For a single month, cancel renewal after confirming activation and keep the paid-through date. Save the plan, terms and date privately without payment details or credentials.

The purchase buys a coverage test. Neither the published history depth nor a successful price response establishes continuous corporate-action coverage or independence from Marilux. If that assurance is essential before payment, ask support the [specific coverage questions](PROVIDER_OPTIONS.md#conditions-for-a-useful-historical-capture) first.

## Plan offline

From the QuantLab checkout on the Mac, set the exact window before collecting. The example fixes May 30, 2007 through December 11, 2026, both completed XNYS sessions. A later trade date is a separate capture.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
export UV_PROJECT_ENVIRONMENT="$HOME/Library/Application Support/QuantLab/HistoryTools"
CUTOFF=2026-12-11
BATCH=pilot-20261211
uv run --locked --offline python -m quantlab eodhd-history plan --through "$CUTOFF"
```

| Scope | Price rows expected | Requests before failures |
| --- | ---: | ---: |
| BIL, IEF and SPY | 14,751 | 9 |
| Seven additional ETFs | 34,419 | 21 |
| All ten in a new batch | 49,170 | 30 |

Each symbol gets a [daily price](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) response followed by [dividends and splits](https://eodhd.com/financial-apis/api-splits-dividends). Each request uses the whole date range. Add `--start YYYY-MM-DD` to change the first close and `--symbols SPY IEF BIL` to select ETFs. The default start is the common ten-fund start. Check the actual [entitlement and controls](PROVIDER_OPTIONS.md#acceptance-checks-for-another-provider) and [storage terms](https://eodhd.com/help/storage) before spending. An empty action array alone cannot confirm coverage.

## Prepare the Pi once

Use a collector and schema 2 helper that understand both [dated Historian allowances](collector/README.md#shared-eodhd-quota) when replaying the December 13 ledger. Keep the Mac backup and market verifiers in sync. Older versions reject the extra reservations even after the allowance expires. Skip installation on an already verified Pi. The downloader records the cutoff close in UTC and stores the plan and a random `capture_id` in `plan.json`. It cannot resume draft schema 1 batches. Preserve any such batch with its original code and use a fresh name for a new capture.

For a paid quota, first [upgrade the shared verifier and configure the term](collector/README.md#paid-subscription). From a trusted copy of the same revision on the Pi, install the helper and wrapper below. The helper depends on the installed `collect.py`, `daily.py` and their siblings. No changes to the weekly, daily, action or backup services are required.

```sh
sudo install -o root -g root -m 644 collector/history_request.py /opt/quantlab-collector/history_request.py
sudo install -o root -g root -m 755 collector/run-history-request.sh /opt/quantlab-collector/run-history-request.sh
```

## Before paying

On the Mac, check the intended archive, backup status and Pi budget. This creates no batch and makes no provider requests.

```sh
uv run --locked --offline python -m quantlab eodhd-history preflight "$BATCH" --through "$CUTOFF"
```

Look for `READY_FOR_PROBE`, `first_file` equal to `BIL-eod.json` and ideally `enough_slots_for_plan` true. The preflight checks an unused name in the private Mac archive and both backup checkpoints. It allows three hours for the hourly status and eight days for the weekly full read and restore. It cannot guarantee future capacity or paid access. On `WAIT`, check cooldown, protected slots and UTC rollover. Use `eodhd-history budget` for an existing batch.

SSH must reach `nash@pi5.local` and run the fixed wrapper with `sudo -n`. If authentication has expired, run `ssh -t nash@pi5.local 'sudo -v'` in Terminal, enter the Pi password there and retry. The wrapper starts a transient [systemd service](https://man7.org/linux/man-pages/man1/systemd-run.1.html) as the collector user. The key stays on the Pi. Do not supply an API key on the command line or use a second local ledger.

The [provider limits](https://eodhd.com/help/limits) and local cap are separate. Without an active local subscription the regular cap is 18 attempts per UTC day. Pacing stays fixed across plans. The helper reserves capacity for 14 daily and two rotating requests on weekdays until their receipts exist, or six weekend requests until the weekly receipt exists. This conservatively includes weekday holidays. Allow for retries by scheduling after normal collection, ideally after the Saturday receipt. `available` is a count at the time of inspection. The ledger rechecks each attempt under lock. A cooldown or proximity to midnight UTC can still block sending.

## After activation

Once historical access is active and the first request is approved, test only the first price endpoint. Keep the full pilot scope so the saved prices count toward the final delivery.

For the standard Mac archive, both `probe` and `download` recheck the backup status before the first remote request of each invocation, including a resume. Both checkpoint IDs must appear in the verified inventories and agree with the status file. If a backup is pending or stale, local checkpoint replay still works. Keep the archive and its batch directories private to the owner.

```sh
uv run --locked --offline python -m quantlab eodhd-history probe "$BATCH" --through "$CUTOFF"
```

Expect `PRICE_VERIFIED` and 4,917 BIL prices from May 30, 2007 through December 11, 2026 in `verified_prices`. This validates every requested session. A repeat probe reuses the checkpoint and never advances to dividends. A failed attempt before the Pi saved its response can still cost another call. Stop on rejection or short history. Retain the original and investigate the entitlement before starting another batch.

After checking the price result and approving the remaining eight requests, continue the same batch.

```sh
uv run --locked --offline python -m quantlab eodhd-history download "$BATCH" \
  --through "$CUTOFF" --max-calls 8
```

The cap limits how many endpoints can advance per invocation, including recovered responses. The report separates new successful responses (`calls_this_run`) from replays (`recovered_responses`). Use `remaining_endpoints` and `next_file` to see where a paused batch will resume. The Pi ledger records every outbound attempt in advance, including attempts that fail. Weekday jobs release protected capacity only when their receipts match reservations in that ledger.

### Recover an interrupted transfer

A timeout, HTTP error or disconnected session stops the invocation without automatic retries. Check the Pi budget and run `verify` offline to inspect the saved checkpoints. Rerun `download` with the same batch, dates and symbols. Use `--max-calls 1` to limit recovery to the next missing endpoint. A changed plan or an intentional new retrieval requires a fresh batch name.

The Pi keeps one private response per capture under `/var/lib/quantlab-eodhd/history-cache/<capture_id>`. If SSH drops after the Pi saves the response, the same request returns the original bytes and timestamps without another reservation, even with zero available calls. The Mac acknowledges its saved header and response bytes by sending their SHA-256 digest with the next request. Only then can a new successful response replace the cached one. The last response remains on the Pi.

If the Pi fails **before saving the response**, the attempt still counts and resuming can spend another call. A damaged cache, missing cache during continuation or mismatched checkpoint chain stops collection. Keep the originals and investigate before starting another batch. The Pi backup export excludes this cache. Preserve the entire Mac batch in the encrypted research backup.

- **INCOMPLETE**, exit 2, means some requests or final publication are pending. Rerun the same download command when more budget is available.
- **REVIEW**, exit 2, means a complete delivery spans multiple New York retrieval dates or has warnings. Check the report and receipt for unusual distribution gaps, missing known actions, large moves, return disagreements and cumulative adjustment-factor drift. Session flags include the reason and first affected date. The downloader leaves the provider's observations unchanged.
- **COLLECTED**, exit 0, means the delivery passed acquisition checks. Dataset qualification remains separate.
- **Error**, exit 1, stops on a bad request, ledger or transport failure, corrupted file, missing price coverage or invalid response. The first invalid payload with a valid transport hash remains in a private checkpoint. Investigate the rejected batch before starting a corrected one. No final receipt is published for a rejected batch.

## Verify offline and import

```sh
uv run --locked --offline python -m quantlab eodhd-history verify "$BATCH"
RECEIPT_DIR="$QL_HOME/providers/eodhd/historical/$BATCH/delivery"
uv run --locked --offline python -m quantlab history import --eodhd "$RECEIPT_DIR" --through "$CUTOFF"
```

`verify` replays saved checkpoints without contacting the Pi and compares the finished delivery byte for byte. Import once after reviewing the report. Retain its snapshot ID. The batch contains the fixed plan, checkpoints, exact response arrays and receipt with original UTC times, hashes and request bounds. The default `~/.quantlab` location is in the [Mac research backup](collector/backup/README.md). Confirm a successful restore before relying on that copy.

[Compare the snapshot](HISTORY.md#compare-two-price-snapshots) with a prior or second-provider capture over an explicit common window. Check raw closes, adjusted-return drift and volume units separately. Use [action evidence](EVIDENCE.md) with issuer records. Preserve all warnings and the original Marilux study inputs. No download, verification or import authorizes a study.

After reviewing the pilot, plan the other seven without paying for the same three again.

```sh
uv run --locked --offline python -m quantlab eodhd-history plan --through "$CUTOFF" \
  --symbols QQQ IWM EFA EEM TLT GLD VNQ
```

For separate dated receipts, collect smaller groups using unique batch names. A single ten-fund batch necessarily spans several UTC budgets under this ledger. Keep distinct receipts separate.

## Reconcile completed batches with the backups

After importing the snapshots and completing a [verified backup](collector/backup/README.md#operation), run the offline audit from the checkout on the Mac.

```sh
"$HOME/Library/Application Support/QuantLab/HistoryTools/bin/python" -I -B collector/backup/audit_history.py
```

The audit reads the latest local verification checkpoints and the standard private archive. It checks protected file hashes, replays each batch and its imported snapshots, and matches every response to a distinct Pi reservation by UTC time and applicable purpose. It makes no SSH or provider calls. Incomplete batches, missing imports, changed files and unmatched responses stop the audit. Other jobs and failed attempts can leave extra reservations. A backup integrity pass preserves the separate data-quality warnings and grants no research approval.
