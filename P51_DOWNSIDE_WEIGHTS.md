# P51 · Downside weighting

In 2011–2025, weighting funds by inverse downside deviation reduced maximum drawdowns in both baskets at every delay. Annualized growth was also lower in every case. A smaller drawdown alone cannot establish that the weighting rule improved the tradeoff. Next compare equal weights with a bill allocation chosen to match estimated risk using only past observations.

## P51.1 · What did missing a trade cost?

For each P50 revised path compare with uninterrupted threshold trading at the same lag. Both begin scoring at the same wealth. Ending shortfall is one minus the ratio of annual growth factors raised to 5,479 / 365.25. Extra drawdown is the difference in maximum loss magnitudes. Counts use a 1e-10 tolerance in fractional units. All 351 wealth comparisons also agreed with a calculation using the baseline total return to within 1e-8 percentage points.

| Basket | Lag | Lower ending wealth | Deeper drawdown | Largest shortfall | Largest extra drawdown |
|---|---:|---:|---:|---:|---:|
| Bonds | 0 | 27/46 | 5/46 | 3.624% | 1.465 pp |
| Bonds | 1 | 25/46 | 6/46 | 3.306% | 1.495 pp |
| Bonds | 5 | 22/46 | 4/46 | 1.221% | 0.787 pp |
| Global | 0 | 37/71 | 25/71 | 2.977% | 2.969 pp |
| Global | 1 | 40/71 | 27/71 | 3.322% | 3.208 pp |
| Global | 5 | 40/71 | 29/71 | 3.429% | 2.451 pp |

The June 1, 2011 bond omission produced the largest ending shortfall. The March 2, 2020 global omission produced the largest extra drawdown. Paths overlap and counts are descriptive.

## P51.2–P51.4 · Monthly targets and independent checks

Both monthly rules target 20% BIL. Split the remainder equally or in proportion to reciprocal downside deviation across nine bond funds or eighteen country and real asset funds. Use the root mean square of negative daily total returns, replacing gains with zero and including all 126 observations through the previous close. Fall back to equal weights for insufficient history or any zero deviation. Allocate in 1e-24 units by largest remainder with ticker tie breaks.

Independent calculations reconstruct targets from index levels and check daily wealth, trading costs, turnover and bill exposure. Entry stays fixed in 2008. Delay subsequent orders by zero, one or five sessions without updating their targets. Charge 5 bp per dollar traded. Score after the 2008–2010 warmup. Differences below are downside minus equal in percentage points. Wins count higher growth over five consecutive three-year windows.

| Basket | Lag | CAGR gap | Maximum drawdown gap | Wins |
|---|---:|---:|---:|---:|
| Bonds | 0 | −0.679 | −3.794 | 1 |
| Bonds | 1 | −0.671 | −3.837 | 1 |
| Bonds | 5 | −0.652 | −3.833 | 1 |
| Global | 0 | −0.612 | −8.140 | 2 |
| Global | 1 | −0.610 | −8.053 | 2 |
| Global | 5 | −0.557 | −7.897 | 2 |

These exploratory tests reuse previously examined history. They do not authorize prospective use.

## P51.5 · Offline report and replay

Use the P50 result identifier and then each returned identifier in turn.

```sh
umask 077
uv run --offline --locked python -IB -m quantlab explore downside-weights freeze --missed-sha256 "$P50"
uv run --offline --locked python -IB -m quantlab explore downside-weights run --sha256 "$PLAN"
uv run --offline --locked python -IB -m quantlab explore downside-weights replay --sha256 "$RESULT"
```

Local replay at 87e1c38 matched both receipt and HTML. The private report passed offline Chrome checks at 1360, 390 and 320 pixels. At 66d4996 encrypted recovery verified 45 files across five bundles, all 12 weighting ledgers and the original HTML. Independent checks covered both fixed and revised shortfalls and comparator allocations. Integration passed 1,988 Python tests across Mac and Pi, 29 JavaScript tests and 231 browser checks.
