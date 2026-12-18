# P23 · Did a few months decide the forecast comparison?

The [P22 comparison](P22_FORECAST.md) passed its retrospective screen. Removing calendar 2020 reduced the difference in ending wealth substantially. P23 asks how much of the observed gap comes from average SPY exposure, the timing of changes, trading costs and a few unusual months. These questions were chosen after seeing P22. They provide no new holdout data, leave the original decision unchanged and grant no prospective or trading approval.

## Reproduce the analysis

Use a clean checkout and the same private library used for P22. Set P22 to the independently retained P22 **result** SHA-256. Pass the same `--out PATH` to each command if using a custom library.

```sh
umask 077
diagnostics() { uv run --offline --locked python -IB -m quantlab explore diagnostics "$@"; }
diagnostics freeze --forecast-sha256 "$P22"
# Set PLAN to the printed plan digest
diagnostics run --sha256 "$PLAN"
# Set RESULT to the printed result digest
diagnostics replay --sha256 "$RESULT"
```

Open the printed HTML file locally. Retain the plan and result under `diagnostics` together with the full P22 chain. Local replay verifies the numerical result and regenerates the page. Encrypted recovery requires a separate restore from a verified snapshot.

## Five workstreams

| Workstream | Evidence and checks |
|---|---|
| P23.1 · Reconstruct the comparison | Freeze the P22 result and plan references, assumptions and code version. Reproduce P22, including the original 108 forecasts. Check dates, hashes and ending wealth for all six ledgers over 2017–2025. |
| P23.2 · Explain the dollar gap | Decompose recent weighting minus equal weighting into average exposure, timing and cost effects. Reconcile each trading day, calendar year and final dollar difference at 5 and 15 bp. |
| P23.3 · Measure sample sensitivity | Resample paired differences in contiguous 3, 6 and 12 month blocks. Report all three block lengths for forecast errors and for each cost assumption. |
| P23.4 · Identify concentration | Compare all 108 calendar months including entry, show the strongest and weakest, and omit the best one, best three or calendar 2020. Compare both accounts on each account’s worst drawdown dates. |
| P23.5 · Review and replay | Display an offline report at desktop and phone widths, keep the parent receipt and ledger identities, and require a byte-identical result on replay. |

## Interpretation

**Dollars.** Each day the prior SPY weight gap multiplies the SPY minus BIL total return. Exposure uses the mean gap across all closes that earn a subsequent return. Timing uses deviations from this mean, including drift. The cost component subtracts each account’s trade costs divided by its prior wealth, including entry costs against initial capital. For each component, multiply the return difference by prior recent-weight wealth and the equal-weight account’s subsequent net growth factor. These contributions telescope to the terminal dollar gap. Each year therefore includes later compounding. The split depends on the linking convention. Neither timing nor exposure measures a causal effect.

**Concentration.** Monthly log growth uses the change in the log ratio of the two closing balances, starting at equal capital. The share in the three strongest positive months uses the sum of positive log differences as denominator. Ties favor earlier months. Omission compounds all remaining monthly ratios, keeping original forecasts, trades and holdings. It cannot simulate a different market history. The drawdown table gives recovery for the account that defined the peak and low.

**Resampling.** Forecast error uses 107 complete fill-to-fill periods. Smaller mean absolute error favors recent weighting. Portfolio growth uses 108 calendar months and annualizes the relative wealth ratio by exponentiating twelve times the mean monthly log difference, then subtracting one. This differs from subtracting the two annualized returns. The last incomplete forecast horizon contributes only to portfolio results.

The circular block bootstrap draws starts uniformly with replacement, wraps at the sample boundary and truncates the last block to the original length. Each series starts with seed 2303 and advances through the three block lengths in order. Each row shows ranks 125 and 4,875 of 5,000 resamples and the share favoring recent weighting after the rounding check below. The procedure keeps some local dependence but can splice unlike regimes. It conditions on the original trades, model choice and observed history. The intervals describe sensitivity to the sample. They cannot correct for prior exploration or estimate the probability of future success.

## December 17 review

Version 1 counted differences from rounding the 50-digit ledger as wins or losses. Eighteen of the 108 months in each cost case had nonzero log differences below 10⁻⁴⁸ in absolute value. The next smallest nonzero difference exceeded 0.00002. Version 2 applies the existing strategy audit tolerance of 10⁻⁴⁰ to monthly log growth when classifying wins, ties, losses and positive months. Growth resamples use the same tolerance on their monthly mean. Forecast errors retain the original definition. All monthly ratios and portfolio balances keep their full precision.

New freezes use version 2. Older plans support replay only. The original result digest remains reproducible. A regenerated page labels legacy receipts and displays corrected counts. Keep the original HTML digest before replay if verifying an older snapshot.

The verifier also compounds the daily net returns independently of the month-end balances. It checks annual contributions against P22 folds, accumulates exposures and trading costs forward from the ledger, and verifies each drawdown against the daily loss marks. Offsetting errors can leave ending wealth unchanged, so these checks run on each replay.

## Verify encrypted recovery

Use the original P23 result digest and a new private proof path outside Git and the library. After the Mac backup has captured the result, run from a clean checkout with the locked environment. Set REPORT to the SHA-256 of the HTML file at backup time.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --diagnostics --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/diagnostic-restore.json"
```

The verifier authenticates the P23 result and plan, P22 forecast, P20 comparison, both P19 trials and the protected P18 inputs in one verified research snapshot. It replays from temporary storage and checks the input inventory and snapshot again before issuing proof. The optional `--saved-report-sha256` checks the archived HTML separately, without opening it. The proof records that digest alongside the regenerated page hash. Compare both at the same software revision. The 24 replay files exclude the optional HTML check.
