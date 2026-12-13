# Portfolio performance attribution

The [attribution module](src/quantlab/attribution.py) explains changes in wealth on [synthetic execution paths](STRESS.md). For each ETF, the position held after the previous close earns the current return. Rebalancing transfers dollars between holdings. The transfer itself produces no gain or loss.

- **Gross P&L** sums changes in each holding's dollar value before trades. Prior charges already reduce invested balances. To estimate the full compounded cost effect, replay the same targets with zero charges.
- **Fees** sum commissions, half spreads and slippage on absolute purchases and sales, including entry. Positive fees reduce net P&L.
- **Net P&L** equals gross P&L less fees. Across ETFs it equals ending wealth less starting cash.
- **Contribution** divides each ETF's net P&L by starting cash. Contributions sum to the portfolio's net return. A value of 0.012 contributes 1.2 percentage points.
- **Period contribution** (`period_contribution`) divides each ETF’s net gain by its portfolio’s balance just before the opening trade. These add across ETFs to the period return. Subtracting benchmark from candidate gives the period return gap. They do not add across periods.
- **Active** means candidate minus benchmark. An extra $5 of fees reduces the active net gain by $5. Active contributions include the effects of earlier gains, losses and charges on later holdings. They describe the dollar difference between paths and cannot establish why a manager made a decision.

For example, a $200 balance earning 6% gains $12. A $100 benchmark earning 10% gains $10. The candidate gains $2 more while trailing by 4 percentage points for that period.

For a $100 starting portfolio split evenly between A and B, suppose A doubles twice and B stays flat. Buy and hold gains $150 from A. Restoring equal weights after the first doubling transfers $25 from A to B. The second doubling now adds $75, for a total gain of $125. The active contribution from A is −25 percentage points before costs.

`contributions(returns, result, periods=True)` reports one portfolio. `attribution(returns, candidate, benchmark, periods=True)` adds matched active comparisons. Both use Decimal accounting before exporting finite JSON numbers. Pass the same simple returns used in execution. Align dates upstream because the ledger carries close indices only. Hold cost and delay assumptions fixed to isolate changes in allocation.

Each optional period begins just before a candidate fill and ends just before the next one. The last period includes the final close. The previous mix earns the fill day's return. The incoming mix pays all charges at that fill, including the cost of selling outgoing holdings. A final-close trade can have costs and no subsequent return. Unfilled orders have no direct effect. Both paths use the candidate's boundaries, even if the benchmark trades between them. The denominator stays fixed at original starting cash so contributions add across periods. Use [holding periods](src/quantlab/execution.py) for returns relative to each period's own opening wealth.
