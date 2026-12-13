# P7.1 · Review discrepancies by date

Replay a paired Marilux snapshot and the original issuer and provider records for SPY, IEF and BIL. The command reads private files offline. Keep its report private.

```sh
umask 077
uv run --locked --offline python -m quantlab.qualification_review \
  --snapshot "$SNAPSHOT_SHA256" --events "$ISSUERS" --events "$EODHD" \
  --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/review.json"
```

1. Inspect `batch.tasks` first. The full [evidence batch](EVIDENCE_BATCH.md) and its canonical digest remain embedded. Exit 2 means blocked. Missing dates, retrieval times and incomplete ledgers can block a fund even with zero dated incidents. Invalid inputs or changed hashes stop replay.
2. Read `funds.SPY.incidents` and the corresponding IEF and BIL lists. Each date groups reported conflicts, price flags, raw close differences, adjusted daily errors, path drift and reconstruction breaches. Check record IDs against `batch.coverage.sources`. Several receipts from one source are still one source. Findings on the same day can have unrelated causes.
3. For each ledger covering **both** actions on the date, inspect `diagnosis.scenarios`. Each scenario uses the same two consecutive primary closes. The economic growth factor is new shares per old share times (close plus cash per new share), divided by the previous close. The backward adjustment instead divides split-adjusted proceeds without cash by the prior close less cash owed per old share. The report compares each convention to the observed adjusted return. A nonpositive backward denominator leaves that comparison empty.
4. Start with `range_over_one_bp_dates`. The range quantifies the effect of differing action terms on one day's economic return, holding prices fixed. Exact rational comparisons precede display rounding. Fewer than two usable records yield a null range. A missing split history, record warning or gap between closes prevents the affected calculation. The opening close is a baseline. Later split evidence can affect volume checks beyond the study window.

No tolerance, formula fit or agreement between partial ledgers clears an evidence blocker. A checked report still requires separate [dataset qualification and owner review](HISTORY_QUALIFICATION.md) and [study registration](MARKET_STUDY.md).
