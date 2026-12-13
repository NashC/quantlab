# P8.1 · Compare the three-fund historical pilot

Use this offline check after [verifying and importing one EODHD pilot](EODHD_HISTORY.md#verify-offline-and-import). Keep both snapshot IDs, the original named batch with its checkpoints and delivery, and a separate [issuer evidence directory](HISTORY_EVENTS.md). The paired Marilux snapshot remains the primary price record. Both snapshot IDs can also be used for price sensitivity checks.

```sh
umask 077
uv run --locked --offline python -m quantlab.historical_pilot \
  --batch "$BATCH" --eodhd-snapshot "$EODHD_SHA256" \
  --marilux-snapshot "$MARILUX_SHA256" --issuer "$ISSUERS" \
  --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/pilot.json"
```

The command only reads local files. It uses `QL_HOME` or `~/.quantlab` by default. Keep the output private. The EODHD request must cover exactly BIL, IEF and SPY over the requested dates. A broader Marilux snapshot is allowed. Split evidence for its volume checks must cover the later capture cutoff.

1. **Verify identity.** The downloader replays its checkpoint chain and compares every published byte. The imported EODHD snapshot must match the same receipt and normalized panel. A second retrieval with identical prices has a different receipt. An unfinished batch, mismatched scope or changed evidence stops the check.
2. **Read `overlap`.** Expect 4,917 paired closes and 4,916 adjacent returns per fund for the example window. Missing series stay missing. Check raw closing price differences, daily adjusted return flags and cumulative drift flags separately. The [P7 incident report](P7_QUALIFICATION.md) and its tasks appear under `marilux_review`.
3. **Check both directions.** The issuer record must independently support the entire Marilux window. The same issuer record is also checked against EODHD in `eodhd_qualification.independent_events`. The secondary feed cannot validate itself. An empty provider split response alone cannot satisfy the issuer check.
4. **Distinguish agreement from eligibility.** Exit 2 and `BLOCKED` mean the comparison has unresolved issues. Read `blockers`, delivery warnings, retrieval dates and both nested reports. Exit 0 and `CHECKED` apply only to this comparison. EODHD itself stays blocked as a study price source while its post-split volume lacks [independent reconciliation](HISTORY_QUALIFICATION.md). A comparison cannot establish vendor independence, authorize research or release a dataset.

5. **Assess the possible impact.** [Price sensitivity](P8_SENSITIVITY.md) is included under `price_sensitivity`, with EODHD as candidate and Marilux as reference. The full price check also flags disagreements in open, high or low even when the adjusted closes agree. Volume on a different share basis can leave the nested comparison `UNVERIFIED`. Inspect any other qualification blockers separately.

The command never fills a Marilux gap from EODHD, approves a release, calls the Pi or scores a strategy. Follow the existing [owner review and registration](MARKET_STUDY.md) process separately.
