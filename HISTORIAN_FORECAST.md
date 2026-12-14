# How fast is the EODHD archive growing?

Run this from the repository root on the Mac. The report reads local receipts and free space. It never contacts the Pi or provider, requests data, changes the schedule or authorizes research.

```sh
history="$HOME/Library/Application Support/QuantLab/HistoryTools/bin/python"
"$history" -I -B -m quantlab.historian_forecast 2026-12-13 --etf-reference
```

Use the same archive vintage on later days. Drop `--etf-reference` to skip recompressing the earlier ETF deliveries. SQLite opens read-only. The report bounds its read transaction to about two seconds to allow the writer to proceed. If the archive is busy, try between groups or during a backup break. For integrity, quota and backup reconciliation use the [archive verification commands](HISTORIAN.md#check-the-worldwide-archive) after the writer stops and the next backup succeeds.

After directory discovery, save a reading in a private directory outside the archive. On later readings, supply the first file with `--baseline "$PRIVATE_DIR/history-baseline.json"`. The `sqlite_growth` field reports database page growth including indexes and the time between observations, including pauses. A projection needs at least 90 new responses, no partial trios at either reading, positive growth and the same catalogue counts. New baselines also pin the content hashes of the saved directories. Older baselines report `catalogue_hash_compared=false`. Compare over many groups and use a new baseline after catalogue changes.

## Interpret the result

- **Coverage** counts one address per exchange and code, including encoded ampersands. A complete trio has saved price, dividend and split responses. Empty or questionable responses count as saved. A reused ticker can represent different instruments. Keep unsupported rows, empty directories, pending markets and ambiguities visible. The exchange list itself counts as one directory response.
- **Intake** summarizes histories among the latest 3,000 receipts in `recent_intake`. The standalone archive audit includes the full `intake` summary. Both separate empty prices, unflagged prices, zero-volume-only flags and other price issues. Each price response counts once. Individual issue counts can overlap. Empty dividend and split lists are counted separately. Examples are limited to ten per category. Structural checks alone never authorize a series for research.
- **Pace** counts successful receipts from the first reservation to the last reply on the most recent observed UTC day for each category. History timing uses up to the latest 3,000 inventory entries. The wall rate includes gaps between replies. The active rate removes only the portion of a gap spanning a scheduled restart that falls within a planned break. It preserves work inside the break and delays after the restart. A stopped worker can still show a historical rate. Consult the timestamps and the [worker state](HISTORIAN.md#one-time-restart-at-the-utc-rollover).
- **Known workload** counts every missing history endpoint once, including deferred jobs. Pending directories may add more addresses. Neither future retries nor directory requests are included. The forecast cannot establish when a refused endpoint will become available.
- **Time** starts at the next full recurring UTC day, no earlier than December 15. Tonight's one-time session earns credit only as receipts arrive. `at_cap` assumes the smaller of the daily limit and 182 slots times the group size. `at_observed_pace` appears after at least 90 history responses over 60 active seconds on the same UTC day. It applies the active rate to 46 minutes per hour and includes the Saturday 13:52–15:00 UTC pause, counting overlapping breaks once. The default 20-hour window has 15 hours 20 minutes available on ordinary days and 14 hours 26 minutes on Saturdays. Audit time, service outages, partial groups and quota competition may reduce throughput. No finish date is given beyond the exclusive local cutoff, which is independent of billing.
- **Storage** reserves the same 50 GiB floor, simultaneous restore and margin as the downloader. The budget per unfinished address includes everything the archive will add. Compare it to the mean compressed payload of recent complete trios. Partially acquired addresses are charged a full trio in the estimate. The optional ETF scenario checks file hashes against local receipts and recompresses each fund’s longest delivery with its matching actions. Both scenarios omit SQLite overhead, future directory growth, other applications and backup destination capacity. A positive balance cannot guarantee the remaining archive will fit.

To model fewer usable slots or smaller groups, change only the report arguments. For example, this stress case assumes 150 slots, 90 requests per group and a 12-hour window.

```sh
"$history" -I -B -m quantlab.historian_forecast 2026-12-13 --slots 150 --batch 90 --hours 12
```

## December 13 baseline before the one-time run

54 directory responses identified 243,237 addresses, with 89 directories pending including the two deferred MONEY lists. At least 729,711 history responses were outstanding. The known queue would require 28,066 receipts per day across 26 full UTC days before January 10. At 54,000 per day the earliest modeled last day was December 28 UTC. No history rate had been measured in this archive.

The 38 prior US ETF deliveries averaged 131,073 compressed bytes per trio. At that mix, the known queue would use 29.69 GiB of payload against 36.07 GiB of additional archive capacity. The first US ETFs and older ETF captures may differ substantially from worldwide instruments. Recalculate after directory discovery and again after a broader sample.

## Daily window report

Use the UTC request date. The first recurring window is December 15 UTC, which starts on December 14 at 7 p.m. Eastern. The [maintenance worker](WORLD_MAINTENANCE.md#inspect-the-last-run) publishes a private report for the current day.

```sh
uv run --offline --locked python -B -m quantlab.historian_window 2026-12-15
```

For a storage delta, pass `--baseline PATH` for an earlier window report of the same vintage. Use `--out PATH` to save a private copy to a new filename. Local requested units can include an unserved attempt. Archived group sizes and the last verified restore establish a lower bound on reservations. Saved endpoints, newly complete histories, pending import and pending restore each have their own count. On the first recurring day, `venue_sample` lists which planned endpoints are still missing and how many are covered by the replay and restore. Compare actual saved history endpoints with the daily target, then use recovery and disk deltas to see where the pipeline is falling behind.
