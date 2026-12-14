# P15.5 · Backup recovery and daily delivery

**December 14, 2026 · 09:10 New York.** The version 3 Mac backup is installed and verified. Live delivery remains `WAITING`. The first scheduled primary capture and action supplement are due this evening. No general research study has been registered or run in the live archive.

## Evidence from the live system

| Check | Observation |
|---|---|
| Before the upgrade | The fresh Pi export matched the Mac restore, warehouse, monitor and both pages. The daily and action timers were active for 18:15 and 18:20. |
| Rollback rehearsal | Under the backup lock, saved and hashed the version 2 helper, both checkpoints, status and reference marker in a private folder. Replaced the staged version 3 helper with the saved version 2 copy in isolation. That copy verified the previous checkpoint checksum and protected inventory against the originals. |
| Encrypted recovery | Installed only `Backup/bin/backup.py`. Both vaults passed fresh restores and full reads by 09:06:35. The research snapshot, 47 verified IDs, 1,439 files and 898 protected hashes stayed unchanged. The restored reference audit matched nine receipts and 18 source or normalized objects. |
| Publication | At 09:08 the pages still reflected the earlier backup time. Preserved that `ATTENTION` report. Refreshed the installed market pages and checked the original report with `--previous-live`. The 09:10 export, snapshot and warehouse manifest matched the earlier ones. Both pages and the monitor passed. One weekly receipt carried forward. There were zero primary daily and zero supplemental receipts. |

The [delivery verifier](market/verify_delivery.py) now checks page problems in publication order. Saving JSON sorts the page keys alphabetically. Previously this caused an unchanged report with two page failures to fail continuity after reload. The [regression test](market/test_market.py) preserves both warnings and rejects missing, contradictory or non-Boolean page verdicts.

## Synthetic evidence and remaining checks

The [encrypted study test](tests/test_research_restore.py) builds a synthetic general release, registration and result. It uses a disposable local Restic vault, restores the exact verified snapshot and replays four primary and reference ledgers. It rejects changed original receipts or ledger objects, a mismatched restore, an unknown study and an old checkpoint. No private credentials or live study inputs enter that test.

- **December 14 and 15 at 19:55 New York.** Follow [O1–O3](ROADMAP.md#live-collection-checks) and [inspect service timestamps](P11_OPERATIONS.md#what-to-verify). Save each [live report](market/README.md#verify-delivery-from-the-pi) separately. Use Monday evening's report as the previous live check on Tuesday. A baseline alone cannot verify revisions. Preserve any misses.
- **After the first general study.** Run the [study recovery check](collector/backup/README.md#restore-and-replay-a-general-study) after the encrypted backup includes its receipt. No general study receipt existed at upgrade time. The live reference restore and synthetic study test leave this check open.

Keep reports and rollback copies outside Git. If an installation fails, preserve the latest checkpoints and vaults. Only restore the previous software under the backup lock after verifying its saved digest and checking whether newer receipts need version 3. A version 2 helper cannot protect a new general study. Never roll a live checkpoint back to hide lost history.
