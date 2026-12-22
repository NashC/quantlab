# US monthly archive membership audit

Run with the same private catalog folder and frozen checkpoint as MANDATE_HISTORY.md.
The 2021–25 fixed momentum run must use all qualified instruments. The audit and
run may use different matrix schemas only if their calendars, qualified lists,
source and economic return arrays agree. This audit targets the 187 early ends
from that window. It does not change the engine, its saved runs or research gates.

```sh
umask 077
set -C
PYTHONPATH=src python -B -m quantlab.rolling_universe "$RECEIPT" "$FOLDER" "$HISTORY" \
  "$PRIVATE/attrition.json" "$PRIVATE/eligibility.sqlite" > "$PRIVATE/eligibility.json"
```

Use new filenames in a private directory. Check the exit status and SQLite SHA-256
against the JSON. Retain the frozen files and code revision. The SQLite report
includes private directory data and historical selections. Keep it out of Git.

## What the tables mean

- trailing_eligible uses only the trailing lookback ending on the prior close.
  It requires one valid positive-volume bar per session, finite economic returns
  and vendor reconciliation within 1 bp daily and in cumulative growth units
  under either economic or discounted adjustment. Membership never requires
  pricing the fill or surviving the next interval.
- membership records eligible tickers and nullable selection rank. The fixed case
  repeats original membership. Rolling applies the baseline ticker, ISIN, venue
  and currency gates to the frozen directory, then respects matched public notices
  known by the preceding session. It drops old tickers when changes take effect.
  It never splices successor prices. Ticker_only relaxes identity gates to ticker
  syntax for candidates but still checks identity before applying notices.
- Avoid_announced excludes pending calls, mergers and liquidations. Opening_avoid_announced
  additionally requires eligibility at the initial signal. Ex_post_remove_187
  uses future information intentionally to isolate sensitivity to deleting those
  histories from rolling. Never use that case for strategy selection.
- Instruments holds retrospective classifications, mandates holds dated changes
  and picked_mandates lists known and effective changes for selected names. These
  records do not establish continuous coverage. Events separates announcements,
  trading stops and settlement terms. Empty amounts are unknown. Check linkage
  before using events. GET dates mark identification as a non-fund. Merger
  ratios do not resolve fractional cash. Attrition separates unusable tails,
  interior gaps, aliases and notices. A notice alone does not prove a payout.
- Accounts holds after-fee fill wealth. Metadata includes terminal wealth,
  annualized growth, drawdown sampled at fills and terminal close, and anomalies.
  Unfilled new slots remain cash with no yield. An isolated interior missing
  mark can be crossed only without recorded actions and with endpoint raw and
  adjusted ratios agreeing within 1 bp. No daily path is inferred. Known cash
  redemptions must settle with verified terms by the next valuation. Unresolved
  exits or missing sale marks stop the comparison. No forced final sale.

The later archive can include revised prices, backfilled aliases, venue changes,
OTC history and missing dead funds. Even the price-only table uses this vintage.
The comparisons measure sensitivity to universe construction. They cannot
identify pure survivorship bias or certify historically executable trades.
