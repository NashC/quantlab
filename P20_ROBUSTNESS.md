# P20 · Strategy robustness

How much of the difference from passive investing is explained by the amount of stock exposure? How sensitive are the results to the signal window, trading schedule and execution assumptions?

Use the original [P19 momentum](P19_STRATEGIES.md) result digest. The study replays the historical P18 packet, reproduces that exact momentum receipt and evaluates a separately frozen volatility-targeting rule. Both use SPY and BIL over the same 2,262 closing sessions, 3 January 2017 through 31 December 2025. The warm-up begins on 31 December 2015. These are previously seen returns on a fixed set of surviving funds. The chronological checks test the mechanics of decision-making and cannot establish performance on unseen data.

## Read the dashboard

Select a rule, a scenario, a comparison portfolio and a metric. Each difference subtracts the selected control. A positive drawdown gap means a smaller loss. The same scale applies within each table. Use the annual and stress rows to check whether a broad result depends on a single episode. No scenario is selected automatically for its performance.

| Control | What it measures |
|---|---|
| Buy and hold | The original 80% SPY, 20% BIL portfolio, with weights allowed to drift |
| Monthly 80/20 | Effect of resetting the starting allocation every month |
| Matched exposure | Retrospective comparison at the original rule's average SPY exposure. Fit a single monthly reset weight by bisection, accounting for drift. Require agreement within 0.000000001 in fractional weight. The target uses the entire period and could not be known in advance. |
| Prior-year exposure | A monthly reset to the previous calendar year's average exposure of the original rule. Start 2017 at 80% SPY. |

To measure a change in execution or signal settings directly, choose **Original rule** under Control. For example, pair Higher costs with Original rule and select Ending wealth. This shows the final dollar impact including compounding. Trading costs shows the difference in cumulative dollars paid. Both comparisons reuse the original ledgers.

The two exposure controls stay fixed across variants of each rule. They match or follow the original rule only. Start with the original rule versus matched exposure to investigate timing. Similar average stock weights can still imply very different risks.

## Fixed comparisons

Every scenario starts with $10,000 at the same first close. Charge 5 bp per dollar bought and sold, including entry, and omit a terminal sale. Distributions reinvest on the ex-date. Fractional holdings drift between trades. Each rule has seven scenarios and four control rows. The passive and monthly 80/20 controls repeat across rules and must match exactly.

* **Momentum** targets 80% SPY when the trailing 252-session economic return is positive, otherwise zero. Also show 126 and 189 sessions. The available warm-up cannot support a longer lookback at the same entry.
* **Volatility targeting** uses a 10% annualized target divided by sample SPY volatility from 63 daily returns, capped at 80% SPY. Also show 42 and 126 sessions. BIL holds the remainder. This calculation sizes only the SPY sleeve.
* **Quarterly** uses the original lookback and trades after each quarter ends. The ordinary monthly and quarterly fills use the close immediately following a decision.
* **Delay** shifts every post-entry fill one more session, retaining the original signal. **Higher costs** adds 10 bp slippage to each traded dollar including entry. **Combined** applies both changes. Controls retain ordinary execution. Compare scenario rows to the original rule to isolate the incremental effect.

Calendar-year returns carry prior holdings and include the first session's trading cost. Stress periods run from the anchor close on 19 February 2020 to 23 March 2020 and from 31 December 2021 to 30 December 2022. Only subsequent intervals count. These retrospective episodes overlap annual results. Ending wealth in a subperiod is the account's actual balance at that date. Use return for a comparison independent of starting wealth.

## Run locally

Use a clean checkout and the same private library throughout. Set `MOMENTUM` to the independently retained P19 **result** SHA-256. For a custom library add `--out PATH` to each command.

```sh
umask 077
robustness() { uv run --locked --offline python -IB -m quantlab explore robustness "$@"; }
robustness freeze --momentum-sha256 "$MOMENTUM"
# Set PLAN to the frozen comparison ID
robustness run --sha256 "$PLAN"
# Set RESULT to the P20 result ID
robustness replay --sha256 "$RESULT"
```

Freeze stores the volatility plan and comparison settings before scoring. Run records the original volatility trial under `strategies` and the comparison packet under `robustness`. Open the printed HTML locally. To inspect the daily volatility ledger in the P19 dashboard, use `quantlab explore strategy replay --sha256 "$VOLATILITY"` with the returned volatility result digest.

Every replay checks source identity, the original trials, signal dates and weights reconstructed from raw closing prices and actions, two-leg costs, year boundaries, compounded returns, full ledger digests and stress statistics. Preserve the original P18 and P19 files, both plans and both results. Local replay does not establish encrypted recovery of the new files. No command contacts a provider or releases a formal evaluation.

## Verify encrypted recovery

Keep the [P18 recovery package](P18_PORTFOLIOS.md#verify-encrypted-recovery) and all three plan and result pairs in the default private library. Once a verified Mac research backup contains them together, use the original P20 **result** digest and a fresh private output path outside Git and the library.

```sh
uv run --offline --locked python -IB collector/backup/audit_strategy.py \
  --robustness --sha256 "$RESULT" --out "$WORK/robustness-restore.json"
```

The verifier reads a single encrypted research snapshot on the Pi. It authenticates the comparison and its plan, follows the links to both strategy receipts and plans, then restores the protected P18 inputs. It replays the studies, strategies and all 22 comparisons in temporary storage without consulting live results. A missing file, a changed snapshot or a mismatch prevents a proof.

The proof records the inventory, result, trial and ledger digests and hashes of both regenerated dashboards. Compare HTML hashes using the same verifier revision, since presentation changes can alter them. The historical result digests must remain identical. Recovery demonstrates reproducibility only. These trials remain exploratory.
