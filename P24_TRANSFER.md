# P24 · Does the faster forecast work across ETFs?

The [P23 review](P23_DIAGNOSTICS.md) found that a few months accounted for much of the SPY wealth gap. P24 tests the unchanged [P22 weighting rule](P22_FORECAST.md) on the three other exposures from the original [P18 comparisons](P18_PORTFOLIOS.md). It includes every comparison, including failures. The dates were previously seen and the sample includes surviving ETFs. This is exploratory research.

## Five workstreams

| Workstream | Required evidence |
|---|---|
| P24.1 · Fixed scope | Bind the P22 result and its P18 source, three bundle hashes, quality and checkpoint, four instruments, full calendar, costs and screen. Require identical shared SPY and BIL histories. |
| P24.2 · Forecasts | Generate equal and recent weights for each ETF using only the last 63 daily returns at each signal date. Check volatility independently from raw closes, splits and distributions. |
| P24.3 · Trading | Execute at the next close with the original target and cap. Preserve actual symbols in all 24 ledgers. Reproduce SPY predictions, accuracy, review and six P22 ledger hashes before accepting any transfer. |
| P24.4 · Evidence | Compare net results with the equal-weight forecast and passive portfolio. Apply the original screen separately to QQQ, GLD and EFA. Check concentration, matched losses and paired resampling with the corrected P23 tie treatment. |
| P24.5 · Report and replay | Display the full comparison and underlying hashes in one offline page. Recompute the result using its frozen receipts and verify its digest. |

## Protocol

Use QQQ, GLD and EFA individually with BIL as the reserve. SPY is a replication control and never contributes to the count of transfers that pass. The checked archive covers 2,515 sessions from December 31, 2015 through December 31, 2025, including warm-up. The evaluated portfolios run from January 3, 2017 through December 31, 2025. No optimization, data calls or calendar changes occur.

At each month end the recent estimate applies weights proportional to 0.94 raised to each return’s age, with the latest return at age zero. Both estimates annualize by 252. Each strategy targets 10% volatility in the ETF sleeve, capped at an 80% weight, and allocates the remainder to BIL. The passive comparison buys 80% ETF and 20% BIL once. Each account begins at $10,000 and pays 5 or 15 basis points per dollar traded including entry. No terminal sale is assumed.

**Passing the screen** requires lower mean absolute forecast error across 107 completed holding windows and lower error after separately omitting each of the nine entry years. Ending wealth must be at least as high and maximum drawdown no deeper than the equal-weight forecast at both costs. Passive is a separate reference. The last forecast has an incomplete window and contributes only to portfolio results.

**Sensitivity checks** retain the original holdings when omitting calendar months or 2020. Report 3, 6 and 12 month circular block resampling with 5,000 replicates, seed 2303. Use the [reviewed P23 definitions](P23_DIAGNOSTICS.md#december-17-review) for rounding ties. Results share calendar years and an underlying market environment. The screen is descriptive, with no assumption of independent trials or approval to start observation or trading.

## Run locally

Start from a clean checkout, locked environment and the private library containing the original P22 receipt and its inputs. Set P22 to that comparison’s result SHA-256. Supply the same `--out PATH` on all three commands if using a custom library.

```sh
umask 077
transfer() { uv run --offline --locked python -IB -m quantlab explore transfer "$@"; }
transfer freeze --forecast-sha256 "$P22"
# Set PLAN to the printed plan digest
transfer run --sha256 "$PLAN"
# Set RESULT to the printed result digest
transfer replay --sha256 "$RESULT"
```

Open the printed HTML path locally. Preserve both new JSON files under `transfers` alongside the original P22 chain. P23 informed the choice of checks. Its results are not inputs to this calculation. Verify encrypted recovery separately as described below.

## Independent review

A second calculation carries the ETF and BIL balances forward from raw closing prices, splits and distributions. Each leg earns the close-to-close return before any trade. On the first purchase, divide starting cash by one plus the cost rate. On subsequent fills solve for net wealth so that the sum of the two absolute trade amounts times the rate equals the deduction from gross wealth. Check the resulting balances and trading date against every ledger row, including the 80/20 passive control.

The audit also recalculates mean weights, costs, turnover, wealth and drawdowns, checks forecast window boundaries, and repeats the screen using the individual forecast errors and independently reconstructed accounts. SPY must reproduce the P22 portfolio summaries as well as the forecast and ledger hashes.

The dashboard separates two questions. The original screen compares recent and equal weighting. The passive table shows the opportunity cost and drawdown difference versus buying 80% of the same ETF and 20% BIL once. Uncertainty counts describe how often the middle 95% of the block resamples include zero. The block lengths and cost levels overlap and the counts do not represent independent tests.

## Verify encrypted recovery

Use a clean checkout with the locked research environment. Wait for the normal research backup to cover the P24 result and the protected P18 data. Set RESULT to the original P24 result SHA-256, REPORT to the saved dashboard digest for that backup, and WORK to a private directory outside the library and Git.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --transfer --sha256 "$RESULT" --saved-report-sha256 "$REPORT" \
  --out "$WORK/transfer-restore.json"
```

The verifier follows five plan and result pairs from one encrypted Pi snapshot. P24 depends on P22, its P20 comparison and the two P19 trials. The protected P18 package supplies the original market data. Recovery uses 24 study files in temporary storage. It never substitutes the live library for missing inputs. A changed checkpoint, different receipt or incomplete comparison prevents proof.

The private proof records a digest for each ETF result, all 24 ledger hashes, the three bundle identities and the hash of the regenerated dashboard. The optional `--saved-report-sha256` checks the archived HTML bytes separately without executing them. Compare the original and generated HTML at the same dashboard revision. Presentation updates can change HTML while the frozen numerical receipt remains identical.
