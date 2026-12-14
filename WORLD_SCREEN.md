# Screening incoming EODHD histories

Each local `quantlab.world_database` refresh screens the market and code of every new history response. A later directory can reveal a reused code, so a new active or delisted directory also triggers another check of existing histories for that market. The screen reads saved data. It makes no provider requests, changes no quotes and grants no research approval.

Open the resulting DuckDB file read-only. Use `coverage` to count **addresses with at least one saved history**. An untouched address has no coverage row. Use the [acquisition forecast](HISTORIAN_FORECAST.md) for pending directories and the full known queue.

```sql
SELECT market, screen_status, count(*) AS addresses
FROM coverage
GROUP BY 1, 2 ORDER BY 1, 2;

SELECT severity, kind, reason, count(*) AS addresses, sum(occurrences) AS occurrences
FROM quality_queue
GROUP BY 1, 2, 3
ORDER BY 1, 4 DESC, 2, 3;

SELECT market, code, kind, reason, occurrences, detail
FROM quality_queue
WHERE severity IN ('BLOCK', 'REVIEW')
ORDER BY CASE severity WHEN 'BLOCK' THEN 0 ELSE 1 END, occurrences DESC, market, code
LIMIT 30;
```

## Reading the queue

| Status | Meaning | What to do |
| --- | --- | --- |
| PARTIAL | At least one endpoint is pending. Other problems can already be present. | Check the missing endpoint and other findings. Recheck after intake. |
| BLOCK | A complete trio has an identity, structural or normalization failure. | Inspect the original receipt and offending rows before using the series. |
| REVIEW | No block, but one or more conditions need interpretation. | Inspect dates, market conventions and independent evidence relevant to the proposed use. |
| SCREENED | Complete trio with no block or review. Informational flags may remain. | Apply calendar, identity, action, provenance and sensitivity checks for the intended study. |

`quality_queue` records one row per address, severity, endpoint and reason. Counts overlap. Detail gives a first example or a short description. An ordinal starts at zero in the original response. A date identifies a provider label. For example, a repeated price date can refer to multiple rows. To trace the source, query the `receipts` job and SHA-256 digest and inspect the [archive reader](HISTORIAN.md#check-the-worldwide-archive). Rows the database cannot represent appear in `rejects` with their receipt ID and ordinal, and cause a `rejected_rows` block. Missing directory coverage adds a `directory_pending` review.

## Version 2 rules

* **Identity and completeness.** Match the exact market and code, including supported ampersands. Block missing, mismatched, unsupported or multiple directory matches. A missing history endpoint is pending. A saved empty price response blocks use. An empty dividend or split list is valid intake and cannot prove absence of events.
* **Structure.** Require canonical ISO dates, ordered rows, finite numeric fields, positive raw and adjusted closes, nonnegative volume, positive unadjusted distributions with a three-letter currency and positive non-unit split ratios. Numeric strings must use ASCII decimal notation with an optional exponent. Invalid rows and duplicate price dates block use. Multiple events on one date prompt review. The screen never merges them. Review inconsistent open, high, low and close ranges. The original rows are preserved.
* **Liquidity and gaps.** Report zero-volume observations as information. Review a history with only zero volume or a single valid price. A single price establishes no return interval. Some instruments have no meaningful trade volume. Review gaps over 14 calendar days and absolute adjusted moves of at least 30% between adjacent valid prices no more than 14 days apart. These thresholds are broad triage choices. They cannot establish a missing trading session or a bad quote.
* **Actions.** Review unknown listing currency, case-sensitive cash currency differences, simultaneous cash and splits on a comparable price pair, and in-span events lacking an exact price date. Events outside price coverage and events on the first bar are informational. A future distribution can already be announced. Check supplied declaration, record and payment dates for valid ISO formatting. Flag a payment before its ex-date for review, allowing for special distributions. A nonpositive or invalid adjusted amount is also flagged. The adjustment check uses the original per-share amount. There is no currency conversion or automatic date shift.
* **Adjustment consistency.** Compare adjusted growth to raw growth on dates without actions. On an action date, divide the prior raw close by the new-to-old share ratio to get the prior per-share basis. Check both `close / (basis - cash)` and `(close + cash) / basis`. Review a relative discrepancy greater than 10 basis points under both conventions, or a nonpositive basis after cash. Comparisons skip absent event endpoints, unusable events, intervening events without a bar, gaps over 14 days and ambiguous simultaneous actions. A large adjusted move can still be flagged independently.

The 10 bp threshold is a screening heuristic for a heterogeneous archive. Small errors can pass, genuine jumps and rounding can trigger review, and matching one provider's adjustment is internal consistency evidence only. Use [study-specific acceptance](STUDY_ACCEPTANCE.md) before drawing research conclusions. The same 4,914 source responses used for the first [version 1 sample](WORLD_DATABASE.md#original-version-1-sample) moved 20 previously screened histories to review. All 22 prior blocks and 453 prior reviews remained in place. A rule change needs a new `SCREEN_VERSION` and a separate rebuild so the queue uses one version throughout.
