# P30 · Dynamic portfolios versus fixed allocations

Did three monthly rules change growth and peak losses over 2008–2025? Compare each rule with fixed allocations, including simpler ways to hold more Treasury bills. This exploratory study uses the [P29](P29_HISTORY.md) pin and leaves the archived trend-v1 experiment closed. Known history, surviving funds, multiple comparisons and single-provider action warnings limit what it can establish.

## Settings fixed before the run

| Workstream | Primary setting | Sensitivity or check |
|---|---|---|
| P30.1 · SPY trend | Hold 80% SPY after a strictly positive 126-session total return, otherwise hold bills. | Repeat with 63 sessions. Check the signal from raw prices and distributions. |
| P30.2 · SPY volatility | Use 63 daily returns. Divide 10% by annualized sample volatility, capped at 80% SPY. At zero volatility use the cap. | Repeat with 21 returns. Independently compute the second moment from raw terms. This targets SPY risk and ignores covariance with bills. |
| P30.3 · Relative momentum | Rank the eleven non-bill funds by 126-session total return and allocate 20% each to the top four, even if all declined. | Repeat with 63 sessions. Round scores to 12 decimal places, half-even, with alphabetical ties. Check splits and reinvestment independently. |
| P30.4 · Walk forward | Recompute each signal on trailing closes through month end. Trade at the first close of the next month. | Check 216 decisions and 18 continuous annual periods. No parameter selection, refitting on the evaluation year or resets between years. |
| P30.5 · Compare | Report all settings at 5 and 15 bp per dollar traded, including entry, with no taxes or terminal sale. | Rebuild four P29 controls at each cost. Compare every control summary and daily ledger digest before publication. |

All unallocated capital goes to BIL. Start each account with $10,000 at the 2 January 2008 close. Use the 148 earlier sessions from 1 June 2007 to initialize signals. The old holdings earn price changes and ex-date distributions through the execution close. Each rule receives exactly its trailing window. An independent check locates month ends on the full calendar and rebuilds all six decisions from raw daily growth factors. All 12 funds must pass both the expanded signal screen and the original account screen. No downloads are required.

## Read the dashboard

Select a strategy, comparator and trading cost. The annual chart subtracts the comparator’s calendar-year net return from the selection’s. The adjacent table gives cumulative returns and maximum losses for each subperiod. Reset the peak at the previous close only for interval drawdowns. A loss spanning years can be larger than either year’s loss.

The five controls are monthly SPY/BIL 80/20, buy-and-hold 80/20, the P29 60% SPY allocation with six diversifiers and BIL, equal weight across the eleven non-bill assets with 20% in BIL, and monthly 60% SPY with 40% BIL. Compare relative momentum with equal weight to distinguish ranking from access to a broader universe. Compare SPY rules with both monthly SPY/BIL controls before attributing reduced losses to timing.

Exposure averages use actual prior-close holdings. Turnover is cumulative over all sessions. Capture retains the monthly 80/20 reference throughout the lower tables. Changing the chart comparator does not change signal settings. Shorter variants show sensitivity, and none is selected for future use.

## Run and verify

Use a clean checkout with the P29 result digest in `P29` and the original private library. Use the same optional `--out PATH` throughout for a custom library. Retain the printed plan and result digests and the dashboard hash.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore dynamic freeze --history-sha256 "$P29"
uv run --offline --locked python -IB -m quantlab explore dynamic run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore dynamic replay --sha256 "$RESULT"
```

After the default library is backed up, choose a new private proof file outside Git and the library.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --dynamic --sha256 "$RESULT" --saved-report-sha256 "$REPORT" --out "$WORK/dynamic-restore.json"
```

This recovery needs seven files from one encrypted checkpoint. It uses the two P29 and two P30 receipts plus the three original ETF pin files. Check all 22 ledger digests, the decisions, result, plan and saved and rebuilt report hashes. P29’s separate recovery test covers its earlier P27 and P28 ancestry.
