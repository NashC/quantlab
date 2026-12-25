# Gold discovery signals

Use the frozen breadth panels from Worker 3 revision 47c295a. Build a new private
directory outside Git. Both jobs run in parallel and read historical files only.
The manifest is written after both complete. The explorer contains private data.

```sh
python -m quantlab.gold_discovery "$FROZEN_HISTORY" "$NEW_OUTPUT"
python -m quantlab.gold_explorer "$NEW_OUTPUT"
node tests/browser/gold_explorer.cjs "$NEW_OUTPUT/Gold.html"
```

Open Gold.html in Chrome. Select a market, month, instrument type and currency.
The first trading day is the modeled fill. All ranks use earlier sessions.
An exact US ticker search also explains Silver exclusions. CSV includes the
full snapshot identifier. Import tickers and ISINs as text to preserve zeros.

## G1 · Review queue

The US rebuild checks 252 returns, trailing 63 and 252 session turnover
availability, and prices against the frozen grades. Identity evidence and peer
matches come from the source panels. The queue links a receipt and exception
session to every affected Silver fill. Priority goes to historical stock
member-months with one daily exception and no peer or liquidity blocker.
A status 10 return needs convention review. The Cash5 flag denotes a
sensitivity test and never authorizes a promotion.

- review.csv ranks 32,701 receipt-date exceptions. Only the single_blocker
  column can be summed as distinct one-defect listing-months. The 35,957
  member_single months are a subset of 91,184 single_blocker months.
- silver.parquet contains 213,630 Silver windows. Join blockers.parquet and
  peers.parquet separately on id and k. A window may have several daily
  defects and several peers. The 43,555 peer windows include 32,848
  with exact returns. A match flags similar prices and requires identity review.
- grades.csv includes aggregate Bronze exclusions. No Silver, Bronze or
  experimental calendar observation is promoted by the build.

## G4 · Backtest input

```python
from pathlib import Path
from quantlab.gold_discovery import ranked_signals

ranks = ranked_signals(Path(output), "US", "ETF", "USD",
                       "2011-01-01", "2020-12-31", metric="momentum_126")
targets = ranks.loc[ranks.position_rank <= 10]
```

The reader verifies the hash and limits each ranking to one market and
currency. It excludes cash review flags by default. Set unique=True to
require a single identified listing worldwide in that month. Use members=True
for the historical US stock screen. Check monthly depth and missing dates
before running a strategy. No rows means no available signal. Use market,
receipt id and fill for joins. Never join on ticker alone.

The 27 panels yield 421,616 Gold listing-months in 25 markets. The 404,788
identified security-months deduplicate by ISIN and month and exclude 7,948
unkeyed rows. The current Paris panel includes the removals. All 4,308 fresh
rows and all 14 exclusions are checked. The 1,664 incremental calendar
candidates remain outside the catalog. Cash flags cover 2,006 listing-months.
All counts describe overlapping monthly signals through 2020.

The reader supplies candidates to a backtest. Recheck trade eligibility,
local price units, stale marks, exits and terminal proceeds in the execution
engine. The cross-market sample includes delisted-only segments, retrospective
directory labels and proxy calendars. No implication of representative
membership or fully verified total returns is intended.

## Gold in the Comparison Lab

Build once from the same frozen history and private signal package. Keep the
execution folder outside Git. The local launcher opens the Gold panel.

```sh
python -m quantlab.gold_execution "$FROZEN_HISTORY" "$NEW_OUTPUT" "$NEW_EXECUTION"
python -m quantlab.etf_lab --gold-folder "$NEW_EXECUTION"
```

The Lab can also read an execution package in its private root under
`gold-execution`. The browser supplies settings only. Both comparison arms
use the same venue, quote currency, calendar, dated eligibility and charges.
A basket is an optional filter on that eligibility. The equal-weight control
holds all eligible listings regardless of the ranked rule's position count.
Quarterly decisions occur in January, April, July and October.

At each decision the prior close determines ranks. A purchase requires an
exact unrecovered return with a positive traded close and volume at the fill.
The account earns returns only from the next session. A position that leaves
Gold still needs traded marks until its actual sale. No substitution, automatic
last-quote sale or free stale carry is permitted. An incomplete arm blocks the
performance comparison. The retrospective last observation only diagnoses
history endings. It cannot by itself prove a delisting.

Strict mode blocks missing proceeds. The optional US stock scenario uses
estimated cash-only rows from the frozen breadth-v4 payment evidence, matched
by receipt, ticker, terminal close, amount and date. The first missing session
must immediately follow the last raw trade and be on or after effectiveness.
The payout replaces the old holding once. Cash stays at par until a scheduled
rebalance, without a sale fee. This approximation does not establish the date
of payment. Mixed packages, unknown proceeds and unmatched history endings
remain blocked. The account is marked at the end without a final sale.

Save Gold result JSON after a complete run. The Lab reruns the settings
against the same snapshot, checks the order and return inputs, and compares
the account paths before displaying results. Checksums use the Lab's existing
ten-decimal normalization. Run the integration check against a local Lab with
the v3 signal package using `node tests/browser/gold_lab.cjs "$LAB_URL"`
without the URL fragment.
