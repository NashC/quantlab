# P10.3 · Price discrepancy impact

Measure how the two sources in a [P9 audit](P9_AUDIT.md) change the same fund's return, maximum drawdown and annualized volatility. The command runs offline and never selects a source or scores a portfolio.

```sh
umask 077
uv run --locked --offline python -m quantlab.price_impact \
  --audit "$PRIVATE_DIR/audit.json" --gld-workbook "$GLD_WORKBOOK" \
  > "$PRIVATE_DIR/impact.json"
```

Include the workbook when P9 used the GLD sponsor. Use fresh private output paths. Each replay verifies the capture and receipt identities, reproduces each fund's diagnostic digest and its price, reversal, action and return counts and records the SHA-256 of the exact audit bytes. A mismatch stops the command. Exit 0 means the diagnostics ran successfully. The study still requires separate qualification and approval.

## Reading a fund

All gaps are **EODHD minus the reference** in basis points, with 100 bp per percentage point. Compare the two paths independently over the entire common calendar.

- `price` uses raw closes and the same reported EODHD split ratios on both paths, applied from the effective close. No distributions are reinvested. The result depends on compatible share units and the reported split history.
- `adjusted` uses the vendors' own adjusted close ratios. Only a paired Marilux snapshot supplies this comparison. Differences can reflect adjustment conventions as well as raw prices. Unpaired inventory remains diagnostic only.
- `return_gap_bp` compares full-window cumulative returns. A zero can coexist with large interior daily errors. `worst_daily_gap_bp` retains the sign of the largest absolute one-session difference, choosing the first tie. A zero worst gap has no date.
- `drawdown_gap_bp` compares maximum loss magnitudes. A positive value means a deeper EODHD drawdown. Each path selects its own earliest worst trough and latest preceding equal high. Flat or rising paths have no loss dates.
- `volatility_gap_bp` compares sample standard deviations of daily simple returns, each scaled by the square root of 252. Fewer than two returns leave volatility unavailable.

Null metrics mean insufficient evidence. Missing, unusable or unexpected sessions withhold the full comparison. Counts of daily differences strictly above one basis point use exact ratios before rounding. Treat disputes, including those with small endpoint effects, as unresolved until independent evidence supports a decision.
