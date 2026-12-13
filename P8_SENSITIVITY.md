# P8.2 · How much could a price discrepancy change?

The [three-fund pilot](HISTORICAL_PILOT.md) includes these bounds automatically. Run the same calculation separately on any two distinct imported snapshots for an explicit set of ETFs and XNYS dates.

```sh
umask 077
uv run --locked --offline python -m quantlab.price_sensitivity \
  --candidate "$EODHD_SHA256" --reference "$MARILUX_SHA256" \
  --symbols SPY IEF BIL --start 2007-05-30 --through 2026-12-11 > "$PRIVATE_DIR/sensitivity.json"
```

This offline check replays the [snapshot comparison](HISTORY.md#compare-two-price-snapshots). The output records its digest, input IDs, flags and possible reimports. Exit 2 means the underlying comparison needs attention, including when volume units differ. Review the source issues even with identical returns. A missing or unexpected session suppresses that fund's bounds and the joint bounds. Other complete funds remain visible. No gaps are filled. No portfolio is scored and no data is approved.

## Reading the bounds

The comparison holds starting capital and long-only opening weights fixed, allows the weights to drift and assumes buy and hold. Normalize each ETF's adjusted closes to its first adjusted close separately for each source. A constant change of price anchor cancels. The results isolate differences embedded in adjusted prices. They exclude separate trading, income and tax adjustments.

- **Terminal** gives the largest absolute difference in ending wealth as basis points of starting capital. At $10,000, one basis point equals $1. The signed example is candidate minus reference for the ETF determining the bound. Any mix's difference is a weighted average of these ETF differences.
- **Worst close** takes the largest absolute difference at any close. A feed can agree at both endpoints and disagree in between.
- **Drawdown bound** limits the absolute difference in maximum drawdown, in basis points of drawdown. This can be conservative. For example, a bound of 10 bp permits a difference up to 0.10 percentage points. It says nothing about the location of a peak, trough or recovery.

For each ETF and date, divide normalized candidate wealth by normalized reference wealth. A portfolio's ratio is a weighted average of these ratios using the reference holdings at that close. Let L and H be the smallest and largest ratios across all ETFs and closes. For any two ordered dates, the candidate's growth multiple is at least L/H times the reference's, and vice versa. Taking minima over all pairs including equal dates preserves both inequalities. Each minimum is at most one and equals one minus maximum drawdown magnitude. The two drawdowns therefore differ by at most 1 − L/H, even with different peak and trough dates.

Bounds round **up** to a millionth of a basis point. Exact rational comparisons determine the one-basis-point flags. A small bound cannot resolve a missing action, identify the correct source or establish provider independence.
