# Reconcile a price snapshot against several action records

Use one verified snapshot, the original issuer folder and any independently collected EODHD folders. The partial records stay separate. The opening date is a baseline close. Split support must extend to the snapshot cutoff even if that comes after the last study close.

```sh
umask 077
uv run --locked --offline python -m quantlab.evidence_batch \
  --snapshot "$SNAPSHOT_SHA256" --events "$ISSUERS" --events "$WEEK" --events "$IEF" \
  --start 2007-05-30 --through 2026-12-11 --symbols SPY IEF BIL \
  > "$PRIVATE_DIR/evidence-batch.json"
```

The report identifies missing paired prices, unknown retrieval times, conflicting events, unsupported XNYS ranges, raw close differences and adjustment drift. Follow each task to the fund, date or record hash. A conflict can also create an unverified interval. Task counts are not counts of unique data errors. Check the underlying amounts and units even if rounding seems likely.

The report reruns [coverage](EVIDENCE.md), [qualification](HISTORY_QUALIFICATION.md) and [economic reconstruction](RETURN_RECONSTRUCTION.md) against the pinned originals. Compare the raw close counts to the expected count. Zero overlaps convey no agreement. A partial receipt may corroborate an overlap without covering the whole study. Two receipts from one provider still represent one provider. Do not supply EODHD actions as independent validation for EODHD prices.

Exit 2 means unresolved tasks. A normal exit requires one complete clean record passing all three screens and no open tasks. A malformed file or changed hash stops the program. Even a clean result requires separate owner review and registration. No report changes prices, combines vintages or scores a portfolio.
