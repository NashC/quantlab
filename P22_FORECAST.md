# P22 · Does a faster volatility forecast improve the portfolio?

Should the lab spend more time on a recency-weighted SPY volatility estimate? Compare one fixed alternative with the [P20 volatility trial](P20_ROBUSTNESS.md) and its passive benchmark. Treat the result as retrospective. The 2017–2025 history, both surviving ETFs and the earlier results have already been seen. No live signal, formal release or trading authorization follows.

## Protocol

| Workstream | Fixed comparison |
|---|---|
| P22.1 · Source and decision | Freeze the P20 result digest, original volatility receipt, P18 source, schedule, assumptions and code revision before scoring. Reproduce the complete P20 comparison first. |
| P22.2 · Forecasts | At each month end, compare equal weights with exponential weights proportional to 0.94 raised to the age of each return. Use the same 63 SPY daily simple total returns for both methods. Age zero is the newest return. |
| P22.3 · Chronological accuracy | Evaluate the volatility realized after each fill through the next fill close. Give every complete window equal weight. Use mean absolute error (MAE) as the primary measure. Also show root mean squared error, paired wins, yearly results and the change after removing each fill year. |
| P22.4 · Portfolio results | At the next XNYS close, size SPY to a 10% annual volatility target, capped at 80%. BIL receives the rest. Compare both rules and a buy-and-hold 80/20 account at 5 bp and at 15 bp per traded dollar. |
| P22.5 · Review and replay | Save the forecasts, hold-period outcomes, portfolio summaries and ledger digests. Rebuild the report from the original inputs and verify the complete result hash. |

### Decision rule

Require a lower overall MAE and a lower MAE after omitting each individual fill year. Also require at least as much ending wealth and no deeper maximum drawdown than the equal-weight forecast at **both** cost levels. Otherwise retain the simpler forecast for subsequent research. This conservative screen determines whether further investigation is worthwhile. It is a research choice, with no claim of statistical significance. No decay parameter search, variant ranking or automatic deployment is performed.

### Timing and interpretation

The forecast uses the weighted mean of returns and a weighted variance divided by one minus the sum of squared normalized weights. Both estimates annualize variance by 252 before taking a square root. Zero estimated volatility gives an 80% allocation. Independent calculations use exact ratios of raw prices, splits and ex-date cash. The comparison measures weighting over the same fixed window. It does not assume a recursive estimate with an infinite history.

A decision made at the end of December 2016 first fills on January 3, 2017. The return ending at a fill belongs to the preceding position. Realized volatility is the annualized sample standard deviation of daily SPY returns after entry through the next rebalance close inclusive. Of 108 monthly forecasts, 107 have complete subsequent holding periods. The December 2025 position contributes to portfolio results through December 31. Its incomplete horizon stays out of forecast accuracy. Fill years group complete windows by entry date, even when a window ends in January. Omitting a year leaves the forecasts for the other years unchanged.

Each account starts at $10,000. Positions drift between fills. Trading costs apply to purchases and sales, including entry. The stress case adds 10 bp of slippage. There is no terminal liquidation. The passive account buys 80% SPY and 20% BIL once. The SPY risk column measures annualized dispersion of daily SPY contributions using prior-close weights. Total account risk also depends on BIL, trading costs and covariance. Yearly portfolio drawdowns reset their peak at the preceding closing wealth.

## Run locally

Use a clean checkout with locked dependencies and an existing private P20 library. Set `P20` to the independently retained **comparison result** SHA-256. For a custom library, add the same `--out PATH` to every command.

```sh
umask 077
forecast() { uv run --offline --locked python -IB -m quantlab explore forecast "$@"; }
forecast freeze --robustness-sha256 "$P20"
# Set PLAN to the printed plan SHA-256
forecast run --sha256 "$PLAN"
# Set RESULT to the printed result SHA-256
forecast replay --sha256 "$RESULT"
```

Open the printed HTML file locally. Keep the original plan and result under `forecasts` together with the P20 plans and results, the original strategy receipts and the P18 inputs. An exact local replay is separate from encrypted recovery. The study uses the archived data already held privately. It makes no provider calls, requires no new subscription and adds no recurring collection.

## Review the sensitivity to a single year

The frozen screen omits each **fill year** when comparing forecast errors. A separate diagnostic added after the original result omits each **calendar year** of portfolio returns and compounds the remaining eight years from $10,000. It displays the difference in ending wealth between recent weighting and equal weighting at each trading cost. It retains the original signals, trades and positions, including any effects of the omitted year on later decisions. It cannot estimate the path a strategy would have followed had that year never occurred. The screen and stored result remain unchanged.

The replay independently checks the realized risk of each completed window from raw ex-date terms and reconciles the paired error totals, wins, ties, yearly scores and omissions. It also checks the reported SPY contribution to risk using the change in marked dollars before trading divided by prior account value. The final forecast remains excluded from the error calculations.

## Verify encrypted recovery

After the standard Mac research backup includes the default library and [protected P18 package](P18_PORTFOLIOS.md#verify-encrypted-recovery), use the original P22 **result** digest and a new private proof path outside Git and the library.

```sh
umask 077
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --forecast --sha256 "$RESULT" --out "$WORK/forecast-restore.json"
```

The verifier follows the result to its plan, P20 comparison, both strategy receipts and plans, and the protected P18 sources. All must be present in one verified encrypted snapshot. The replay works in temporary storage, using only the restored data. Missing files, changed links, mismatched calculations or a checkpoint change prevent a proof. The proof records hashes for the forecasts, accuracy calculations, six ledgers and the regenerated dashboard. Compare HTML hashes at the same verifier revision because presentation changes can alter the page. The frozen result must match byte for byte.
