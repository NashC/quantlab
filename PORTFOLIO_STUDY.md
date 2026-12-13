# First portfolio study | Equity, bills and intermediate Treasuries

**Drafted and reviewed December 13, 2026. Proposed for owner registration.**

Does replacing 20 percentage points of SPY with IEF reduce the largest drawdown enough to justify the growth cost, while keeping a 20% BIL reserve at entry? Intermediate Treasuries may offset some equity losses. Stocks and bonds can also decline together. The primary comparator is the passive 80/20 mix. SPY shows the trade-off against full equity exposure.

## Fixed comparison

| Portfolio | SPY | IEF | BIL | Rebalancing |
|---|---:|---:|---:|---|
| Diversified candidate | 60% | 20% | 20% | Buy and hold |
| Passive 80/20 | 80% | 0% | 20% | Buy and hold |
| SPY | 100% | 0% | 0% | Buy and hold |

Equal entry timing and the same BIL allocation isolate the initial 20-point substitution between the candidate and the primary comparator. Report closing weights so the reader can see how exposures drifted.

- Enter all three portfolios at the **May 30, 2007** regular XNYS close. Mark at each session close through **December 11, 2026**, inclusive. This is the existing shared history window. Use its exact calendar and keep both endpoints fixed.
- Start each portfolio with $10,000. Use fractional positions and adjusted close ratios to mark holdings, with raw closing prices as execution proxies. Leave the final holdings invested. Evaluate in USD before personal taxes. Use the embedded fund expenses and distributions from the validated price basis.
- Charge **5 bp** per dollar purchased at entry in the primary comparison. Replay the same portfolios at **15 bp** as a cost sensitivity. All three portfolios trade only at entry. With a common proportional entry fee the sensitivity chiefly changes the starting invested balance. It supplies no evidence about the costs of a strategy that trades again.
- Bind the exact approved dataset release and qualification report to the study. The current release gate applies to the common ten-ETF panel. The study uses the SPY, IEF and BIL series from that release over the fixed dates. Preserve any missing or discrepant observations as blockers. Keep the run and source evidence in the private archive.

## Decision

Report ending wealth, annualized compound growth, maximum drawdown magnitude, peak, trough, recovery, turnover, fees, and closing weights for each portfolio. Calculate CAGR from $10,000 in starting cash using elapsed calendar days divided by 365.25, as in the [portfolio accounting](PORTFOLIO.md#accounting-and-audit).

For drawdown, include starting cash before the entry trade as the first peak. Choose the earliest close that reaches the maximum loss, and the latest equal high preceding that trough. If the relevant peak is starting cash, label it as pre-entry cash. The recovery is the first later close whose net wealth reaches that peak value. Report an unrecovered drawdown as open at the cutoff. For a zero drawdown, report that no loss interval occurred.

For the common stress comparison, use SPY’s selected peak and trough for all three portfolios and calculate each portfolio’s net wealth change as a percentage of its own wealth at the SPY peak. Use starting cash for all three if the SPY peak was pre-entry. Use the verified session ledgers to produce these diagnostics.

- **Worth prospective observation.** At 5 bp, passive 80/20 drawdown minus candidate drawdown is at least **0.05** and passive 80/20 CAGR minus candidate CAGR is at most **0.01**. These are 5 and 1 percentage points, respectively. Apply both inclusive thresholds to full-precision fractions. A candidate that grows faster has a negative growth cost.
- **Keep the passive mix as the working baseline.** A valid comparison misses either threshold. Preserve the result and the original rules.
- **Study blocked.** Approval, data, accounting, or replay checks fail. Record the blocker and leave the comparison unscored.

SPY and the 15 bp run provide context. The primary decision uses the one registered candidate and the passive 80/20 comparator. Report the complete historical comparison even if it favors the passive mix. A favorable result can support a separate decision to observe the allocation prospectively.

## Owner registration and replay

The dates overlap earlier QuantLab SPY and BIL work and use ETFs selected today. The study is a retrospective historical comparison with no protected holdout. Record who has seen which outcomes, including earlier SPY/BIL research and any IEF performance already seen. The proposed weights and thresholds are drafting choices for owner review.

Before running the market comparison, the owner should record the final protocol hash, dated rationale and prior exposure, private data-use basis, and which research decision the comparison could change. The release review is a separate data decision. Preserve the runner revision and environment lock, approved release ID, input hashes, mandate and costs, per-portfolio ledger hashes, and both decision inputs. Require an exact replay before interpreting the results. Archive the exported session ledgers and the reported diagnostics to preserve the calculation behind the decision. The current runner supports an invented fixture for this workflow. Keep this study separate from the archived trend-v1 experiment and its protected records.

[Portfolio accounting](PORTFOLIO.md) · [Historical qualification](HISTORY_QUALIFICATION.md) · [Roadmap](ROADMAP.md)
