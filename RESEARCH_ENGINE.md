# Configure a historical portfolio comparison

Use this configuration inside the owner's study registration for a [qualified close panel](RESEARCH_POLICY.md). The example compares periodic rebalancing to buy and hold on the same starting allocation. It needs a `periodic` release for SPY, IEF and BIL covering the dates in the stress window. The original [Treasury study](PORTFOLIO_STUDY.md) retains its own inputs, rules and registration.

```json
{
  "schema": 1,
  "starting_cash_usd": "10000",
  "fee_bp": "3",
  "slippage_bp": "2",
  "benchmark": "hold",
  "rolling_sessions": 252,
  "stress": [
    {"name": "covid_selloff", "start": "2020-02-19", "through": "2020-03-23"}
  ],
  "portfolios": {
    "hold": {
      "weights": {"SPY": "0.6", "IEF": "0.2", "BIL": "0.2"},
      "frequency": "buy_and_hold"
    },
    "quarterly_mix": {
      "weights": {"SPY": "0.6", "IEF": "0.2", "BIL": "0.2"},
      "frequency": "quarterly"
    },
    "equity": {
      "weights": {"SPY": "1"},
      "frequency": "buy_and_hold"
    }
  }
}
```

Use every field shown. Portfolio and stress names start with a lowercase letter, followed by lowercase letters, digits, underscores or hyphens, up to 64 characters in total. Identify an included portfolio as the benchmark. Use an empty stress list when no window is intended. Each named stress window has two distinct ordered closes in the dataset. Rolling length counts close-to-close intervals and must be a positive integer.

Enter cash, fees, slippage and weights as nonnegative decimal strings. Starting cash must be positive. Weights must add to exactly one per portfolio. Omitted instruments have zero weight. Every released instrument must have a positive target somewhere in the comparison. For bill exposure give BIL an explicit weight. It earns its own ETF returns and incurs costs like any other holding. This model does not keep idle cash or borrow.

## Accounting

- Enter at the first close in fractional positions. Mark holdings at each XNYS close using changes in the [reinvested total return index](RESEARCH_ACTIONS.md) since the last trade. Each input row is checked against the prior close, split, cash and index. The index already includes distributions. Applying them again would double count income.
- `buy_and_hold` keeps all holdings. `monthly`, `quarterly` and `annual` restore the targets at the first close of each new period after earning the preceding interval. A scheduled reset can have zero turnover. Final positions stay invested.
- Add fee and slippage basis points per dollar bought or sold. Their sum must stay below 10,000 bp. [Portfolio accounting](PORTFOLIO.md) solves for post-cost weights, charging both legs at a rebalance. Turnover is total absolute traded dollars divided by pre-cost wealth at each close, summed including entry. Slippage is a proportional assumption. The model does not simulate spreads, capacity or historical order execution.

Before returning results, the engine checks each portfolio ledger a second way. It converts prior balances into fractional shares at the previous raw close, applies the split and cash distribution, then reconciles the new value with trades and costs. This check uses 90-digit decimal arithmetic, independently checks the rebalance dates and verifies the emitted weights, net returns, drawdown and turnover. It stops the run on disagreement beyond the rounding tolerance of 1e−42 scaled to the portfolio value.

## Reading results

`summary` and `reference` report each portfolio separately using the primary and alternate closes. `sensitivity` records how these two runs differed. Inspect any `REVIEW` before interpreting the outcome. Verify the archived result and the per-portfolio ledger hashes by replay. Ledger rows show trade amounts, holdings, costs and wealth. Negative trades are sales. Monetary values are USD, returns and weights are fractions, and drawdowns are positive loss magnitudes.

Total return and CAGR start from cash before entry. CAGR uses elapsed calendar days divided by 365.25. The full drawdown includes the pre-entry cash peak, selects the first worst trough and latest preceding equal peak, and follows recovery through the final close. A null recovery means the portfolio remained underwater at cutoff. A null drawdown detail means no loss.

Volatility and tracking error use the sample standard deviation of daily net returns and daily return differences respectively, annualized by the square root of 252. Both exclude the entry transaction and require two intervals. Excess return is the difference between full-period cumulative returns. Rolling comparisons use all overlapping close-to-close windows and report null for insufficient history. Stress returns and drawdown start at the named opening close with the existing holdings and end at the named final close. They exclude costs already paid by the opening mark and include subsequent rebalancing costs.

These are retrospective comparisons. The arithmetic function has no authority to release data, register a study or attest that a price was knowable at the time.
