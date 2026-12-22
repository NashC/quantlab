# Archive return sensitivity

Use this offline audit for a saved fixed-universe monthly or quarterly momentum receipt with the original six settings. The report is retrospective. It does not approve a release, modify a scan or change eligibility.

From an activated research environment on a Mac with APFS, use a private output directory and a new filename. The receipt is the result ID from Archive backtests. The program uses the default studio root, database and quality report unless you pass `--root`, `--database` and `--quality`.

```sh
(umask 077
 set -C
 PYTHONPATH=src python -B -m quantlab.archive_sensitivity "$RECEIPT" > "$PRIVATE/sensitivity-$RECEIPT.json")
```

Check the exit status before using the report. Redirection may leave an empty file on failure. Keep the report private. For a later replay retain the original receipt, matrix files, matching database, quality snapshot and code revision. A newer checkpoint cannot substitute for the original. The reader briefly opens the source read-only to make a temporary APFS clone. It checks projection tables, receipt lineage, exact sessions and economic returns against the replayed matrix. No large-copy fallback runs if cloning fails.

## Interpretation

- **Primary** replays the original receipt exactly. Economic growth equals (close + cash) / split-adjusted prior close. Dates through the prior close inform the ranking. Entry is at the fill close.
- **Backward** changes only cash dates to close / (split-adjusted prior close − cash). **Vendor** uses consecutive adjusted closes with no extra cash. Both are diagnostics. All three rely on the same provider.
- **Ranking** counts changes in rank positions separately from changes in selected tickers. A replacement counts once. The denominator for selected slots is fills × top N. Fund gaps compare cumulative returns from the entry close through the end. Action counts and largest single-event differences include warm-up.
- **Attribution** first keeps the original target lists while repricing holdings and recomputing fees, then allows reselection. These two dollar effects sum to the change in ending wealth. The split depends on that order.
- **Exclusions** rerun both strategy and controls on each reduced universe. Each scenario starts from the original. One-at-a-time removals of selected names with empty dividend responses include the effect of replacement holdings and cannot be added together. Empty responses can be legitimate. A name containing ETN or exchange-traded note prompts review. Name matching cannot certify legal structure or identify every leveraged product.
- Account returns and drawdowns are fractions. Drawdowns are positive loss magnitudes. Turnover is cumulative across both legs. Fees and ending wealth are dollars on $10,000. All results condition on surviving the full qualification window.

## December 22 verification

The 2021–2025 monthly top-20 comparison on the 304,038-response checkpoint used 252 prior returns and 5 bp on each trade leg. Both alternative conventions replaced two of 1,200 selections. Universe exclusions had a larger effect than return conventions. Before interpreting this as an ETF-only result, review instrument type, leverage and inverse exposure using dated evidence. Keep the original cohort available for comparison. No warning was waived.
