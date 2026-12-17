# P19 · Systematic strategy research

Can a monthly SPY momentum rule reduce losses enough to justify any growth it gives up? Evaluate this question first. Review the ending wealth, maximum drawdown, average SPY allocation, fees and year-by-year differences together. This sample has already been seen in [P18](P18_PORTFOLIOS.md). No held-out claim, formal approval, paper observation or trading authority follows from a run.

## Design

* Use the original P18 packet containing the Nasdaq comparison. Reproduce the recorded passive control and verify its saved input bundle. Select only SPY and BIL for the new trial. Block missing or ambiguous inputs. A more recent archive cannot replace a pin.
* Use 31 December 2015 through 30 December 2016 for the initial history. Both accounts enter on 3 January 2017 and finish on 31 December 2025. The comparison therefore has different start dates and balances from the full P18 report.
* On each final trading close of a month, compute the statistic using only trailing SPY total-return levels through that close. Trade at the next XNYS close, after the return earned by the previous holdings. The first signal is 30 December 2016. There is no fill beyond the final close.
* **Momentum** holds 80% SPY when the last 252-session return is positive and zero SPY otherwise. Put the remainder in BIL. Rebalance monthly even if the same target recurs.
* **Volatility targeting** is available as a separate trial. Divide 10% by the annualized sample standard deviation of the last 63 daily SPY simple returns, using 252 sessions per year. Limit SPY to 80% and use that cap for zero volatility. Round the target fraction to 12 places, half to even. This sizes the SPY sleeve and does not guarantee portfolio volatility.
* **Passive control** buys 80% SPY and 20% BIL once and allows the holdings to drift. Both accounts start with $10,000 and use fractional positions with ex-date reinvestment. Charge 5 basis points per dollar bought or sold, including entry. Omit tax, extra slippage and terminal liquidation. Check each ledger against raw closing prices, distributions and splits.
* Measure each of nine calendar years chronologically. Recompute the trailing statistic at each decision with the same parameters. There is no parameter search or fitted model. Positions carry across years. Use the prior year's closing wealth for each new year's starting capital and initial high-water mark. The full-period peak carries across years. Compound the annual returns to reconcile the full return.
* Mean SPY exposure averages post-close weights held over the intervals ending within the selected period. Turnover counts both buys and sells relative to pre-trade wealth, including entry. The rule and control differ in exposure and rebalancing. A smaller loss alone cannot establish timing skill.

## Freeze, run and reopen offline

Use a clean, locked checkout and the original library. Set `SOURCE` to the independently retained P18 packet SHA-256. Save each returned digest separately. For a different private library pass `--out PATH` to each step.

```sh
umask 077
strategy() { uv run --offline --locked python -IB -m quantlab explore strategy "$@"; }
strategy freeze --source-sha256 "$SOURCE" --rule momentum
# Use the printed plan SHA-256 as PLAN
strategy run --sha256 "$PLAN"
# Use the printed result SHA-256 as RESULT
strategy replay --sha256 "$RESULT"
```

Freeze writes the source identity, policy, timing, exact folds, costs and code environment before any simulation. Run checks that environment and records the two daily ledgers and all decisions. Replay verifies the stored plan, reproduces the source studies and recomputes the complete result before regenerating the private HTML. A different rule requires its own freeze. Record each trial in the private attempt log, including unfavorable outcomes.

Open the returned HTML locally. Select a chart measure and use the slider or fill selector to inspect a date. Use the annual comparison menu to check when an apparent benefit occurred. Select the peak, trough or recovery date in the drawdown table to see both accounts at that close. An open drawdown shows elapsed time through the final observation. The page makes no network requests.

## What replay checks

The ledger audit checks accounting against the requested weights. A separate audit locates month ends from session dates and constructs exact daily growth factors from split terms, raw prices and distributions. It checks momentum by multiplying those factors and volatility using the second moment of daily returns. It then checks the signal window, next-close order, actual exposure and each account's wealth, trading costs, turnover, drawdown and annual statistics. The same provider supplied both sets of inputs. These checks cannot establish that every event was reported.

## Verify encrypted recovery

The standard Mac research backup covers the default private library. Retain the P18 recovery package prepared with the [P18 guide](P18_PORTFOLIOS.md#verify-encrypted-recovery) alongside the original plan and result. After a verified backup includes all three, use the original result SHA-256 and a new proof path outside Git and the archive.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --sha256 "$RESULT" --out "$WORK/strategy-restore.json"
```

The verifier uses the installed Restic connection to the Pi. It checks the current research snapshot, extracts the result and follows its authenticated plan and source digests in that same snapshot. It restores the protected P18 package in a private temporary directory, checks the exact file inventory and replays both studies and strategy without the working library. The proof records the snapshot, original and verifier revisions, receipt, both ledger digests and regenerated HTML digest. The report can change with the presentation code. The result must match byte for byte. A missing file, a changed checkpoint or a failed calculation prevents a proof. Temporary files are removed on exit.

The recovery command targets the default library path only. A local replay or an export to a custom directory does not prove encrypted recovery.
