# Historical EODHD downloader

Use this for a bounded, manual ETF backfill. The Mac owns the private batch. The Pi uses its existing encrypted EODHD credential and [shared quota ledger](collector/README.md#shared-eodhd-quota). There is no new timer. Only `download` can spend provider calls.

## Plan offline

From the QuantLab checkout on the Mac, set the exact window before collecting. The example fixes May 30, 2007 through December 11, 2026, both completed XNYS sessions. A later trade date is a separate capture.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
CUTOFF=2026-12-11
uv run --locked --offline python -m quantlab eodhd-history plan --through "$CUTOFF"
```

| Scope | Price rows expected | Requests before failures |
| --- | ---: | ---: |
| BIL, IEF and SPY | 14,751 | 9 |
| Seven additional ETFs | 34,419 | 21 |
| All ten in a new batch | 49,170 | 30 |

Each symbol gets a [daily price](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) response followed by [dividends and splits](https://eodhd.com/financial-apis/api-splits-dividends). Each request uses the whole date range. Add `--start YYYY-MM-DD` to change the first close and `--symbols SPY IEF BIL` to select ETFs. The default start is the common ten-fund start. Check the actual [entitlement and controls](PROVIDER_OPTIONS.md#acceptance-checks-for-another-provider) and [storage terms](https://eodhd.com/help/storage) before spending. An empty action array alone cannot confirm coverage.

## Prepare the Pi once

Use the same revision on the Mac and Pi. The schema 2 downloader records the cutoff close in UTC and stores the plan and a random `capture_id` in `plan.json`. It cannot resume draft schema 1 batches. Preserve any such batch with its original code and use a fresh name for a new capture.

From a trusted copy of this revision on the Pi, install only the two files below. The helper depends on the installed `collect.py`, `daily.py` and their siblings. No changes to the weekly, daily, action or backup services are required.

```sh
sudo install -o root -g root -m 644 collector/history_request.py /opt/quantlab-collector/history_request.py
sudo install -o root -g root -m 755 collector/run-history-request.sh /opt/quantlab-collector/run-history-request.sh
```

On the Mac, verify the connection before subscribing or collecting.

```sh
uv run --locked --offline python -m quantlab eodhd-history budget
```

This needs existing trusted, noninteractive SSH access to `nash@pi5.local` and permission to run the fixed wrapper there with `sudo -n`. The wrapper starts a transient [systemd service](https://man7.org/linux/man-pages/man1/systemd-run.1.html) as the collector user. Budget checks use the ledger without reading the API token or calling EODHD. The key stays on the Pi. A failed check stops the workflow. Do not supply an API key on the command line or use a second local ledger.

The [provider limits](https://eodhd.com/help/limits) and local cap are separate. The Pi keeps its 18-attempt UTC budget and existing pacing even after an upgrade. The helper reserves capacity for 14 daily and two rotating requests on weekdays until their receipts exist, or six weekend requests until the weekly receipt exists. This conservatively includes weekday holidays. Allow for retries by scheduling after normal collection, ideally after the Saturday receipt. `available` is a count at the time of inspection. The ledger rechecks each attempt under lock. A cooldown or proximity to midnight UTC can still block sending.

## Download and resume

Only run this section once historical access is active and the requests are approved. For a one-request entitlement check, replace 9 with 1. This starts with BIL prices. Resume using the same batch name and dates with the remaining call allowance.

```sh
BATCH=pilot-20261211
uv run --locked --offline python -m quantlab eodhd-history download "$BATCH" \
  --through "$CUTOFF" --max-calls 9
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
