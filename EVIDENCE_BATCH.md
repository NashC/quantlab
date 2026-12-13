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

## Reading the schema 2 report

A `verify_interval` task indicates no supplied record covers that interval. A `resolve_conflict` task identifies conflicting values or a payment reported by only one source within shared coverage. A `review_record` task identifies a warning on the underlying record. The coverage section still counts disputed sessions as unverified. The same dispute no longer creates an additional missing-history task. A complete but disputed ledger needs review before it can pass.

Cash conflicts report the exact USD spread per share. The five-decimal diagnostic checks half-even and half-up rounding only when the issuer and EODHD each have one distinct amount. It never adjusts a payment or clears a conflict. Share ratios have no cash-rounding exception.

EODHD overlaps also use the [series comparison](HISTORY.md#compare-two-price-snapshots) to check adjusted growth independently of raw close equality. Check daily errors and cumulative drift above one basis point. Each new uninterrupted run has its own anchor. A partial overlap cannot validate the rest of the history. The independent cash reconstruction uses a separate calculation and can flag different dates.
