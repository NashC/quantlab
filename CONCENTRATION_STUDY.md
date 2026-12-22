# Economic exposure, liquidity and concentration study

Use the same private archive, expanded catalog and original attribution JSON as
UNIVERSE_ATTRIBUTION.md. A new report requires fresh output names. Run in the
research environment on the APFS host and check exit status before using stdout.

```sh
umask 077
set -C
PYTHONPATH=src python -B -m quantlab.concentration_study "$FOLDER" "$PRIVATE/attribution.json" \
    "$PRIVATE/exposure-study.sqlite" > "$PRIVATE/exposure-study.json"
```

Keep market outputs private. Compare the SQLite SHA-256 with the JSON field
sqlite_sha256. Preserve the code revision and upstream receipts. This command
does not modify the simulator's saved runs or authorize investment research.

## Portfolio rules

Monthly first-session close, prior-close 252-return momentum, 63-session mean
dollar volume, 5 bp on each dollar traded, no final liquidation. The floors
are zero, $1M, $5M, $10M and $25M. Each window restarts at $10,000. All use
the same rolling listing-reset model through December 2025. Accounts stores
post-trade wealth and rebalance-only costs. Summary cost includes off-cycle
sales. Drawdown samples actual fills plus terminal close, so it misses intra-month
losses. Turnover for off-cycle exits uses that month's post-trade wealth.

- Base takes the first 20 at 5% each. Unique skips subsequent names in an
  occupied group, including products with inverse exposure.
- Gross05, gross10 and gross15 allocate in rank order. Each position takes the
  minimum of 5% capital, residual cash and remaining family gross budget divided
  by its absolute multiple. Continue down the ranking until fully allocated.
  Smaller caps usually increase the number of positions and change leverage.
  The effect combines diversification, leverage and changes in selection.
- SPY and QQQ are single purchases, independently checked against compounded
  economic returns after the initial fee. Diversified buys the three highest
  momentum funds equally from SPY IWM EFA EEM VNQ IEF TLT GLD DBC LQD HYG.
  The basket is illustrative and has no cash or trend filter.
- The windows overlap. The grid is exploratory. No policy was validated on an
  independent sample. Passive benchmarks and momentum differ in leverage and risk.

## Interpreting the database

Exposure stores directory identities and current classification evidence. Targets
records dated selections, intended weights, basis for the multiplier and actual
fill availability. Each 15-year selection path is shared across the three
account starts. An unavailable new purchase remains cash. If an existing position
cannot be marked, defer the rebalance up to two sessions using the frozen signal.
The resulting delay is recorded. An announced sale uses the last scheduled
trading close with a fee, with proceeds held in cash until the next rebalance.
No distribution beyond a sold position enters returns. The paired baseline
wealth checks cover all six zero and $1M threshold reference paths.

Groups are research assumptions. Some represent single stocks, others related
but nonidentical sectors, commodities or indexes. An unassigned ticker forms its
own group. No look-through into index holdings, option delta, financing exposure
or common factor adjustment is implied. Gross is the sum of target weights times
absolute mandate proxies. Effective groups is reciprocal concentration after
normalizing family gross to one. Peak group is the largest single family gross
across rebalance targets. Dates of selected target changes use issuer evidence.
Other multiples come from catalog objectives, then product names, then a 1x
assumption. Assumed weight and ungrouped ticker weight are reported separately.
These measures describe targets, not measured intraday leverage.

Listing evidence records reviewed iBonds start dates and closure notices.
The RJN October 2022 maturity month is excluded. The Global X notice screen
uses the five identifier matches, including the conflicting CHIH price tail.
Aliases are follow-up evidence for prior unresolved histories. They match
directory identifiers and filings, without splicing histories or inferring
an unchanged mandate or exact last trading date. The frozen directory can
contain revised data, missing dead funds and other identity errors.
