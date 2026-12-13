# P9.2 · Investigate opposite price moves

Run this offline after [history diagnose](HISTORY.md) with `--schema 2 --all-differences`.
Choose one common XNYS window and supply exactly one comparison per included
symbol. A single diagnostic file can contain several symbols. Keep inputs
and results in a private directory outside the checkout.

```sh
umask 077
python -m quantlab.price_evidence "$diagnostics"/*.json \
  --quotes "$review/public-quotes.csv" \
  --additional "$review/context.csv" > "$review/price-evidence.json"
```

Both CSVs are optional. Exit zero means the report was created. It always
says `REVIEW` and cannot approve research, select a preferred vendor, repair
data or establish that a source is independent. The report records input
SHA-256 values. Compare those to the original receipts or regenerated reports.
It checks the supplied reversals against their prices, reported basis points,
threshold flags, split basis, feasible comparison counts and calendar. It
does not replay source captures, authenticate transcriptions, fetch URLs or
detect findings removed along with their counts.

## Evidence

Use raw USD prices in the share units traded that day. Supply the market
session date, even if the newspaper appeared the following morning. Keep the
original document, page and retrieval metadata privately. Use a public HTTPS
link without credentials or a query string.

| File | Exact header |
| --- | --- |
| Printed market table | `symbol,date,close,change,source,pdf_sha256` |
| Other observation | `symbol,date,close,basis,source,document_sha256` |

For newspaper rows supply the reported last and signed dollar change at
cent precision. A printed change can imply a prior close only when the
candidate has an action ledger and reports no split that session. Known
split dates and possible reimports also suppress this inference. Verify
whether the publication adjusted for a distribution before relying on this
inference. A published last price can differ from the official close.

Supply a lowercase SHA-256 for each document. Only `secondary` observations
may omit it, for example a manually inspected public history without a
retained file. Other bases distinguish `listing_close`, `closing_auction`,
`consolidated_last` and `corrected_close`. These are claims to check against
the original records. Keep adjusted prices, NAVs and similar ETFs outside
the quote table.

## Read the report

- Start with the largest absolute gap in `intervals`. Both providers use
  the same candidate split ratio. Two hypothetical returns replace one
  endpoint at a time and exclude cash distributions.
- Look up both `endpoints` by fund and date. Shared dates appear once and
  list all affected intervals. A difference above half a cent is material
  for triage. Direct matches allow half a cent, with a full cent for a
  prior inferred from two rounded numbers. Multiple matches are possible.
- The tier records the strongest *kind* of observation available, from
  primary claim to printed, inferred, secondary or missing. A tier counts
  a date once. A conflict can persist at any tier. `no_common_match`
  means no single provider matches every observation on that date.
  `both_direct` means each endpoint has a primary claim or printed last.
- Review `unused_quotes`, `funds` and their limitations. Missing comparison
  data yields null counts. The worklist covers direction reversals only.
  Check the full diagnostics for missing bars and same-direction gaps.

For unresolved dates, seek the historical listing venue, closing auction,
last eligible sale and any subsequent corrections. Check the period's
session hours and symbol. [NYSE Daily TAQ](https://www.nyse.com/data-products/catalog/daily-taq)
lists consolidated trade and administrative records back to 1993.
[TAQ Trades](https://www.nyse.com/market-data/historical/taq-trades) lists
Arca trades from October 2004. Verify field coverage and access for each
specific date before purchasing anything.
