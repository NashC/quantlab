# P10.1 · Refresh the three-fund price evidence

Use a single reviewed Marilux snapshot containing paired raw and adjusted daily prices for BIL, IEF and SPY. A larger snapshot may include other funds. Keep the original EODHD pilot and its exact study window fixed. Only the Marilux capture cutoff advances.

1. Follow [the acquisition workflow](HISTORY_ACQUISITION.md) to scan, confirm, prepare and import the original ZIPs. Retain the UTC completion of **each** file. Keep incomplete downloads in staging. Verify the raw, standard adjusted and US Eastern settings before confirming the receipt.
2. Set `CUTOFF` to the requested XNYS close on both exports. Set `MARILUX_SHA256` to the new snapshot ID printed by import. Keep the [pilot batch, EODHD snapshot and issuer evidence](HISTORICAL_PILOT.md) pinned. Choose a new private destination outside Git.
3. Run the offline check. For a December 14 capture, for instance, use `CUTOFF=2026-12-14` while keeping December 11 as the final study close.

```sh
umask 077
uv run --locked --offline python -m quantlab.pilot_refresh \
  --batch "$BATCH" --eodhd-snapshot "$EODHD_SHA256" \
  --marilux-snapshot "$MARILUX_SHA256" --issuer "$ISSUERS" \
  --start 2007-05-30 --through 2026-12-11 --capture-through "$CUTOFF" \
  > "$PRIVATE_DIR/refresh.json"
```

The report replays the full pilot and saves its canonical `pilot_sha256`. Reproduce that digest using the pilot command with the same inputs and study dates. An invalid receipt, damaged snapshot, unfinished pilot or impossible study window stops processing.

- **Capture.** Check `observed_through` against `capture_through`. Each fund needs a reviewed acquisition receipt with the two export timestamps. Legacy bundles with a single timestamp stay blocked. The receipt records the declared time source. Each symbol and file must belong to just one pair. The check reconciles the requested ZIP dates with all expected sessions from the later of the label start and fund start. Owner confirmation remains necessary even with Chrome metadata.
- **Coverage.** `capture_complete` describes the exact cutoff and XNYS session coverage from entry to the requested capture date. `gaps` lists every missing range. A stale capture can still provide a study comparison. A later capture cannot silently replace an earlier requested vintage.
- **Comparison.** The study expects 4,917 closes and 4,916 adjacent returns per fund. Review raw close differences, adjusted daily flags and cumulative drift separately. No missing prices are filled. `issuer_complete` reports uncontested issuer ledger coverage for dividends through the study end and splits through the **observed** capture cutoff. It does not resolve payment timing or establish economic agreement.

Exit 2 means **BLOCKED**. Preserve all prior pilot findings even after obtaining both ZIPs. Exit 0 means **CHECKED** for this comparison only. Neither result approves data, registers a study or scores a portfolio.
