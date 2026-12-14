# P14 · Research operations

**December 13, 2026 · Study blocked.** The SPY, IEF and BIL pair now has a diagnostic snapshot. Its [scoped qualification](HISTORY_QUALIFICATION.md) covers all 4,917 expected closes and 4,916 adjacent price intervals per fund. The three-fund panel passed its calendar check. All three funds failed qualification. There is no approval, registration or historical decision for this snapshot.

## P14.1 · What was imported

- Checked the original plan, capture notes and both ZIPs against their private checksums. Repeating the acquisition scan with that plan produced the same draft. The archived price inventory supplies both ZIPs from a single group.
- The notes record a review of settings, original source, terms and raw share counts. The recorded macOS quarantine events cannot establish the precise completion of the browser transfers. The two transfer times in the receipt remain unset.
- Used the [diagnostic bundle format](HISTORY.md#input-contracts) for one private import, preserving both original ZIPs. The bundle omits retrieval times. Its source uses the import time as an upper bound. The archive retains the previous snapshots. Keep the acquisition draft unconfirmed and the dividend CSVs in their separate inventory.
- Replayed the snapshot, checked the issuer evidence, pinned the warehouse references and reran the Treasury preflight. The freshness and split checks still block the study. The warehouse check also retains the flagged SPY reference and raw price differences above policy for SPY and IEF.

The full-capture assessment includes ten funds and a longer history. Its common coverage can be zero. Read the requested scope under `panel` in the qualification report to check the three-fund study.

Use the private **new snapshot ID** for the following commands. Keep earlier P11 and P13 IDs for historical replay only. Use a new directory outside Git and the archive. Do not repeat the import.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
base="$HOME/Library/Application Support/QuantLab"
out="$(mktemp -d "$base/P14.XXXXXXXX")"
market="$base/MarketTools/venv/bin/python"
warehouse="$base/Market/Historian/etfs-20261211.duckdb"
uv run --locked --offline python -B -m quantlab history verify "$SNAPSHOT" --current > "$out/verify.json"
uv run --locked --offline python -B -m quantlab history qualify "$SNAPSHOT" \
  --symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11 \
  --events "$ISSUERS" > "$out/qualification.json"
uv run --locked --offline python -B -m quantlab.treasury_readiness \
  --snapshot "$SNAPSHOT" --events "$ISSUERS" > "$out/readiness.json"
```

Both qualification and readiness should return exit 2 with a complete blocked report for these inputs. An error or empty report is a failed check. The [reference pin workflow](P13_WAREHOUSE.md#pin-a-fixed-window) produces a separate retrospective review. A reference cannot fill missing primary data.

## P14.5 · Build the private dashboard

Use a dated, complete JSON report from [delivery verification](market/README.md#verify-delivery-from-the-pi) for `DELIVERY`. The dashboard validates its internal consistency and displays the observation time and scope. It does not contact the Pi, refresh the backup or authenticate the supplied report. On December 13 at 20:36 Eastern the live Pi export matched the encrypted restore after the hourly checkpoint and an early refresh of the installed market pages during the historian break. The monitor and both pages passed. One earlier weekly receipt was retained unchanged. The report correctly showed `WAITING`. A successful live recovery is only an observation at that time. The first scheduled daily delivery and revision comparison remain pending.

```sh
uv run --locked --offline python -B -m quantlab.dashboard.operations \
  --warehouse "$warehouse" --market-python "$market" --snapshot "$SNAPSHOT" \
  --events "$ISSUERS" --operations "$DELIVERY" --capture-notes "$CAPTURE_NOTES" \
  --paired-inventory "$NEW_PRICE_INVENTORY" --dividend-inventory "$MARILUX_INVENTORY_SHA256" \
  --out "$out/QuantLab-P14.html"
```

The [page generator](src/quantlab/dashboard/operations.py) rechecks the warehouse and derives the three reference IDs from the same read. It repeats qualification and compares the issuer digest across the study, retrospective check and optional staged adjustment review. Both staged ZIP filenames and hashes must match the imported snapshot. The optional `--capture-notes` input is the original private acquisition note. The check compares its inventory ID, source page, dated terms reference, settings, origin checks, byte counts and both digests to archived objects. It supplies no completion timestamps. Omit that option and both inventories to withhold the adjustment review. A delivery report must include valid snapshot, manifest, comparison and export fingerprints and the launch evidence. When a prior live check is supplied, retained receipt counts must match completion times. A changed reference, issuer mismatch, incompatible capture or inconsistent delivery report stops publication. The page is a private, read-only HTML file with no remote assets. Successful page generation does not authorize research.

### Reading a delivery report

The operations dashboard, [command center](P10_COMMAND_CENTER.md) and [study brief](P11_EVIDENCE.md) use the same [delivery checks](src/quantlab/delivery.py). Supply a complete report from the current verifier. Older summaries missing launch sessions, fingerprints or request accounting cannot establish a successful delivery. Where the report is optional, omit it if unavailable. Preserve older reports and use the original code revision for historical replay.

The reader checks weekly collection windows, the primary and rotating ETF receipts, retries and shared UTC charges. It checks the first two scheduled sessions and the 18:35 and 18:50 Eastern deadlines at the recorded observation time. A failed or missed supplement leaves the rotation on the same ETF. The [offline compatibility test](tests/test_delivery_contract.py) exercises both deadlines in winter and summer, including an exchange holiday.

**Verified** describes delivery. A review can still be open. Look for the date and filename of each flagged price, dividend or split response. A price copied into the rotating receipt appears once. Reconcile those files before relying on their contents.

## What to resolve first

1. Seek authenticated listing-market and consolidated prices for the [two IEF dates](P14_PRICES.md). Their role in both dividend reinvestment and monthly resets dominates the [monthly uncertainty bound](P14_UNCERTAINTY.md).
2. Retain the [September adjustment finding](P14_ACTIONS.md) separately. Obtain independent split coverage and both original BIL payment notices. The issuer-only dashboard and the broader multi-source review use different split evidence.
3. Locate original completion receipts if available. Check the shared archive before considering any new acquisition. Requalify the same study window before owner review.
