# Corporate actions in retrospective research

The dataset builder calls [research_actions.reconstruct](src/quantlab/research_actions.py) once per fund and window. It uses the raw Marilux close, independently reviewed cash per new share and new shares per old share. The builder verifies source files, acquisition times and adjustment anchors, pins the evidence and checks open corrections. Reported EODHD amounts only enter the comparison. Each received action endpoint has its own coverage window. Positive issuer events missing inside a covered reference window trigger a discrepancy. Outside that window there is no evidence of absence. If explicitly selected, a complete eligible EODHD split ledger can supply share ratios for the Marilux prices. Check the source's independence before approval.

## Reading the rows

The opening close sets the total return index to one. An opening buyer receives no earlier or opening ex-date distributions. Starting with the next session, one old share becomes `split` shares and earns `cash` USD on each new share. The model immediately reinvests that cash in fractional shares at the ex-date close.

```text
growth = split × (close + cash) / previous_close
total_return = growth − 1
total_index = previous_total_index × growth
```

This convention models a total-return series. It assumes no delay, tax or reinvestment cost and cannot establish when a broker credited the cash. Each growth factor and index is an exact fraction until export as a decimal string with up to 50 significant digits. A second calculation tracks reinvested shares and reconciles the interval count and reported cumulative return. Vendor adjusted closes are comparison inputs only.

A zero cash amount or unit split requires independent coverage. An unsupported or provisional term stays null. Missing sessions interrupt both adjacent returns. Subsequent valid daily returns remain diagnostic, while the index stays null after the first missing interval. A missing adjusted close leaves the economic calculation visible but blocks qualification.

## Interpreting a fund's action diagnostics

- `independent_events` retains the underlying evidence checks and dated flags. Examine `missing_intervals`, `first_missing` and uncovered ledger spans before interpreting payouts. Known split conflicts, suspicious gaps, missing payments, invalid factors and large moves block use.
- `events` shows conditional assumptions, competing adjustment formulas and cash sensitivity. Conditional calculations never enter the compounded rows. A primary adjusted-return difference above 1 basis point on any day or relative divergence above 1 basis point at any intermediate close blocks use, even if the final values converge. A failed backward-discount comparison on a cash day with matching economic returns remains a warning.
- The research policy treats a cash difference as a rounding warning only if both sources report positive cash on the same ex-date, the difference fits half a unit of the coarser printed precision, is at most $0.000005 per new share and changes the day's return by at most 0.01 basis points. Either tie direction is possible. A warning establishes compatibility only. The issuer amount remains in the row. A sum of absolute daily effects over 1 basis point blocks use even when signs offset. See `rounding_abs_sum_bp`.
- An action check alone cannot authorize research. The separate price sensitivity policy, dataset approval and study registration still apply. The [existing reconstruction audit](RETURN_RECONSTRUCTION.md) and [historical release rules](HISTORY_QUALIFICATION.md) retain their own criteria.
