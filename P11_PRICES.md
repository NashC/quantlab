# P11.3 · Which price disagreements persist?

On December 13, 2026 we replayed the [P9 historical audit](P9_AUDIT.md) diagnostics for May 30, 2007 through December 11, 2026. Consecutive price-return differences above one basis point formed **394 episodes across 1,474 daily intervals**. In 321 episodes the difference in compounded price returns was at most one basis point. Of those, 164 canceled exactly. The other 73 of the 394 episodes ended more than one basis point apart. A discrepancy inside such an episode can still affect volatility, drawdown, a signal or an execution.

## The largest disagreement

EEM's October 28, 2008 return differed by **435.23 bp**. The following day differed by −377.42 bp. The October 22–30 episode ended with zero compounded difference. Three observations help distinguish the October 28 closes.

- [JPMorgan's October 28 pricing supplement](https://www.sec.gov/Archives/edgar/data/19617/000089109208005277/e33397_424b2.htm) reports $24.24 and identifies Bloomberg as the data source. This agrees with EODHD.
- Notre Dame's *Observer* printed [$24.24, up $4.94](https://archives.nd.edu/observer/2008-10-29_v43_040.pdf#page=7), then [$22.60, down $1.64](https://archives.nd.edu/observer/2008-10-30_v43_041.pdf#page=7).
- The *Citrus County Chronicle* printed [$23.34, up $4.04](https://ufdcimages.uflib.ufl.edu/UF/00/02/83/15/01416/UF00028315_01416.pdf#page=10), then [$22.60, down $0.74](https://ufdcimages.uflib.ufl.edu/UF/00/02/83/15/01417/UF00028315_01417.pdf#page=12).

Both newspaper sequences imply a starting $19.30 and end at $22.60. Their intermediate values differ by $0.90. Neither supports the Marilux intermediate close within half a cent. The newspaper dates are the morning after each trading session. Shared upstream sources remain possible. Preserve this conflict and seek listing-venue and consolidated trade records, including conditions, publication times and corrections. No source wins by majority vote.

## Treasury study exposures

All 14 SPY daily gaps grouped into seven two-session episodes. Each had one close differing by more than half a cent. Observations support EODHD on five of those closes and Marilux on two. Six episodes cancel exactly, and November 24–29, 2010 leaves −0.1664 bp. Dollar figures below are public observations per share, in the units traded that day.

| SPY session | Reported price | Matching feed |
|---|---:|---|
| [July 9, 2007 · Times-News](https://tfpl.sfo2.digitaloceanspaces.com/Newspapers/Times-News_TN692/PDF/2007_07_10.pdf#page=5) | $153.00 | Marilux |
| [March 23, 2009 · Citi pricing supplement citing NYSE Arca](https://www.sec.gov/Archives/edgar/data/1318281/000119312509062835/d424b2.htm) | $82.22 | EODHD |
| [June 12, 2009 · Times-News](https://tfpl.sfo2.digitaloceanspaces.com/Newspapers/Times-News_2009-06/PDF/2009_06_13.pdf#page=10) | $95.08 | EODHD |
| [November 26, 2010 · Times-News](https://tfpl.sfo2.digitaloceanspaces.com/Newspapers/Times-News_2010-11/PDF/2010_11_27.pdf#page=10) | $118.80 | EODHD |
| [January 20, 2012 · Citrus County Chronicle](https://ufdcimages.uflib.ufl.edu/UF/00/02/83/15/02660/01-21-2012.pdf#page=6) | $131.54 | Marilux |
| [June 24, 2016 · StocksPriceHistory](https://stockspricehistory.com/quotes/SPY/history/2016-06-24) | $203.24 | EODHD |
| [July 16, 2019 · StocksPriceHistory](https://stockspricehistory.com/quotes/SPY/history/2019-07-16) | $299.78 | EODHD |

The [June 11, 2009 print](https://ufdcimages.uflib.ufl.edu/UF/00/02/83/15/01676/UF00028315_01676.pdf#page=8) of $94.82 and June 12 print of $95.08 support the positive move. That day's gap is +73.82 bp on raw prices and +73.81 bp on adjusted prices. The last two web histories are particularly weak evidence because their supplier may overlap the candidate.

IEF's October 20–22, 2008 episode ends at zero after gaps of +42.03 and −42.08 bp. Two of the 23 IEF episodes end more than 1 bp apart, on January 18 and January 31, 2008. The threshold can separate offsetting episodes. None of the 43 IEF closes differing by more than half a cent within flagged intervals has a supplemental observation here. Across the full window, 45 closes exceed half a cent, including two outside these intervals. The comparison uses the staged raw file and cannot establish adjusted returns. Seek the October 21 listing close first. BIL has no daily price-return gap above 1 bp. The [two payment disputes](P10_ACTIONS.md) remain separate.

Outside the pilot, [a Bloomberg-based quarterly table filed with the SEC](https://www.sec.gov/Archives/edgar/data/83246/000114420418055382/tv505507_424b2.htm) reports $38.91 for QQQ at September 30, 2008. This supports EODHD on the prior endpoint of the +111.19 bp October 1 gap. The second endpoint remains open.

## Offline replay

Use [complete schema 2 diagnostics](P9_PRICE_EVIDENCE.md) for every fund in the same audit, with the same quote CSV formats. Preserve private inputs and choose a fresh output file.

```sh
umask 077
uv run --locked --offline python -m quantlab.price_episodes \
  --audit "$AUDIT" "$DIAGNOSTICS"/*.json \
  --archive "$QL_HOME" --gld-workbook "$GLD_WORKBOOK" \
  --quotes "$PRIVATE_DIR/price-quotes.csv" --additional "$PRIVATE_DIR/price-additional.csv" \
  > "$PRIVATE_DIR/price-episodes.json"
```

The report checks the audit's per-fund diagnostic hashes, reference types and source identifiers, chronological pairs, counts, prices and daily gaps. It measures EODHD minus reference using both raw paths and the same candidate splits, excluding cash. Each episode starts at the previous session's close. Compounding uses the endpoint ratio multiplied by the intervening split ratios. An independent decimal product of daily gross returns matched all 394 episodes within 0.0000001 bp.

Only explicitly supplied prices count. There is no inference from signed changes. Among 1,053 closes differing by more than half a cent in flagged intervals, 40 have observations. An empty `common_matches` means no feed agrees with every observation within half a cent. Null means no evidence on that date. A null fund has no reference. GLD has only partial coverage. See [P10 impact](P10_IMPACT.md) for full-window metrics where available.

Newspaper rows retain PDF hashes. Filings and web tables are secondary transcriptions with URLs. The tool relies on the supplied audit and transcriptions and does not authenticate source documents, certify independence, replace observations or authorize a study.
