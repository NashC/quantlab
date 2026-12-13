# First portfolio study | Equity, bills and intermediate Treasuries

**Drafted and reviewed December 13, 2026. Proposed for owner registration.**

Does replacing 20 percentage points of SPY with IEF reduce the largest drawdown enough to justify the growth cost, while keeping a 20% BIL reserve at entry? Intermediate Treasuries may offset some equity losses. Stocks and bonds can also decline together. The primary comparator is the passive 80/20 mix. SPY shows the trade-off against full equity exposure.

## Fixed comparison

| Portfolio | SPY | IEF | BIL | Rebalancing |
|---|---:|---:|---:|---|
| Diversified candidate | 60% | 20% | 20% | Buy and hold |
| Passive 80/20 | 80% | 0% | 20% | Buy and hold |
| Defensive 60/40 | 60% | 0% | 40% | Buy and hold |
| SPY | 100% | 0% | 0% | Buy and hold |

The candidate and passive baseline start with the same BIL allocation. The defensive comparison holds the starting equity weight fixed at 60% and replaces IEF with bills. It shows how much the choice between intermediate Treasuries and bills contributed. Report closing weights so the reader can see how exposures drifted.

- Enter all four portfolios at the **May 30, 2007** regular XNYS close. Mark at each session close through **December 11, 2026**, inclusive. Use the exact XNYS calendar and keep both endpoints fixed.
- Start each portfolio with $10,000. Use fractional positions and adjusted close ratios to mark holdings, with raw closing prices as execution proxies. Leave the final holdings invested. Evaluate in USD before personal taxes. Use the embedded fund expenses and distributions from the validated price basis.
- Charge **5 bp** per dollar purchased at entry in the primary comparison. Replay the same portfolios at **15 bp** as a cost sensitivity. All four portfolios trade only at entry. With a common proportional entry fee the sensitivity chiefly changes the starting invested balance. It supplies no evidence about the costs of a strategy that trades again.
- Bind the exact approved dataset release and qualification report to the study. Require an approved paired Marilux release containing SPY, IEF and BIL for these exact dates. A broader approved symbol set is eligible. Load only these three funds. Preserve missing or discrepant observations as blockers.

## Decision

Report ending wealth, annualized compound growth, maximum drawdown magnitude, peak, trough, recovery, turnover, fees, and closing weights for each portfolio. Calculate CAGR from $10,000 in starting cash using elapsed calendar days divided by 365.25, as in the [portfolio accounting](PORTFOLIO.md#accounting-and-audit).

For drawdown, include starting cash before the entry trade as the first peak. Choose the earliest close that reaches the maximum loss, and the latest equal high preceding that trough. If the relevant peak is starting cash, label it as pre-entry cash. The recovery is the first later close whose net wealth reaches that peak value. Report an unrecovered drawdown as open at the cutoff. For a zero drawdown, report that no loss interval occurred.

For the common stress comparison, use SPY’s selected peak and trough for all four portfolios and calculate each portfolio’s net wealth change as a percentage of its own wealth at the SPY peak. Use starting cash for all four if the SPY peak was pre-entry. Also report common close-to-close changes from October 9, 2007 to March 9, 2009, February 19 to March 23, 2020 and December 31, 2021 to December 30, 2022. Compare rolling returns over 252 complete close-to-close intervals. These windows are descriptive.

- **Worth prospective observation.** At 5 bp, passive 80/20 drawdown minus candidate drawdown is at least **0.05** and passive 80/20 CAGR minus candidate CAGR is at most **0.01**. These are 5 and 1 percentage points, respectively. Apply both inclusive thresholds to full-precision fractions. A candidate that grows faster has a negative growth cost.
- **Keep the passive mix as the working baseline.** A valid comparison misses either threshold. Preserve the result and the original rules.
- **Study blocked.** Approval, data, accounting, or replay checks fail. Record the blocker and leave the comparison unscored.

SPY, the defensive 60/40 mix and the 15 bp run provide context. The primary decision uses the one registered candidate and the passive 80/20 comparator. Report the complete historical comparison even if it favors the passive mix. A favorable result can support a separate decision to observe the allocation prospectively.

## Owner registration and replay

The dates overlap earlier QuantLab SPY and BIL work and use ETFs selected today. The study is a retrospective historical comparison with no protected holdout. Record who has seen which outcomes, including earlier SPY/BIL research and any IEF performance already seen. The proposed weights and thresholds are drafting choices for owner review.

Use the [private study commands](MARKET_STUDY.md) to register the exact protocol hash, approved release ID, dated rationale and prior exposure, private data-use basis, and which research decision the comparison could change. Preserve the runner revision and environment lock, input hashes, mandate and costs, per-portfolio ledgers and both decision inputs. Require an exact replay before interpreting the results. Keep this study separate from the archived trend-v1 experiment and its protected records.

[Portfolio accounting](PORTFOLIO.md) · [Historical qualification](HISTORY_QUALIFICATION.md) · [Roadmap](ROADMAP.md)
