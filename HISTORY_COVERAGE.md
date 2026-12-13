# Historical ETF coverage

The audit asks how many US regular sessions have one daily bar per fund, from the earliest targeted close through a supplied date. Run it separately for each provider and snapshot. Merging snapshots before counting can hide missing rows and revisions.

## First close targets

The reference cutoff below is **December 11, 2026**. Counts are XNYS expectations under `exchange_calendars` 4.13.4 and do not describe downloaded data. These targets use documented trading or closing-price history where available. Fund launch can precede the first trade. Where evidence establishes only the start of a price series, obtain exchange confirmation before calling an earlier session untradeable.

| Symbol | Start | Sessions | Basis |
|---|---|---:|---|
| SPY | 1993-01-29 | 8,526 | [First AMEX trade in a filing](https://www.sec.gov/Archives/edgar/data/1222333/000119312513023294/d473476dfwp.htm) follows [State Street’s January 22 inception](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy). |
| QQQ | 1999-03-10 | 6,984 | [Invesco inception](https://www.invesco.com/us/en/financial-products/etfs/invesco-qqq-trust-series-1.html) and [launch-day coverage](https://www.cbsnews.com/news/nasdaq-100-stock-starts-trading/). Check ticker continuity across the fund’s full history. |
| IWM | 2000-05-26 | 6,676 | [Citi’s ETF history, Annex A](https://www.citibank.com/icg/docs/GEONAVI8_Index_Supplement.pdf#page=86) and [price catalog](https://eoddata.com/stockquote/AMEX/IWM.htm) start four days after [fund launch](https://www.ishares.com/us/literature/fact-sheet/iwm-ishares-russell-2000-etf-fund-fact-sheet-en-us.pdf). |
| EFA | 2001-08-17 | 6,367 | [Closing-price history in a filing](https://www.sec.gov/Archives/edgar/data/72971/000119312511000353/d424b2.htm) and [price catalog](https://eoddata.com/stockquote/AMEX/EFA.htm) follow [August 14 launch](https://www.ishares.com/us/literature/fact-sheet/efa-ishares-msci-eafe-etf-fund-fact-sheet-en-us.pdf). |
| IEF | 2002-07-26 | 6,135 | [AMEX debut](https://www.plansponsor.com/bond-etfs-debut/) after [July 22 launch](https://www.ishares.com/us/literature/fact-sheet/ief-ishares-7-10-year-treasury-bond-etf-fund-fact-sheet-en-us.pdf). |
| TLT | 2002-07-26 | 6,135 | [AMEX debut](https://www.plansponsor.com/bond-etfs-debut/) after [July 22 launch](https://www.ishares.com/us/literature/fact-sheet/tlt-ishares-20-year-treasury-bond-etf-fund-fact-sheet-en-us.pdf). |
| EEM | 2003-04-11 | 5,956 | [Daily closing history in a filing](https://www.sec.gov/Archives/edgar/data/1318281/000119312508091327/dfwp.htm) and [price catalog](https://www.eoddata.com/stockquote/AMEX/EEM.htm) follow [April 7 launch](https://www.ishares.com/us/literature/fact-sheet/eem-ishares-msci-emerging-markets-etf-fund-fact-sheet-en-us.pdf). |
| VNQ | 2004-09-29 | 5,587 | [Citi’s ETF history, Annex A](https://www.citibank.com/icg/docs/GEONAVI8_Index_Supplement.pdf#page=86) and [price catalog](https://www.eoddata.com/stockquote/AMEX/VNQ.htm) follow [Vanguard’s September 23 inception](https://institutional.vanguard.com/assets/corp/fund_communications/pdf_publish/us-products/fact-sheet/F0986.pdf). |
| GLD | 2004-11-18 | 5,551 | [State Street listing date](https://www.ssga.com/us/en/institutional/etfs/spdr-gold-shares-gld) and [price catalog](https://eoddata.com/stockquote/AMEX/GLD.htm). |
| BIL | 2007-05-30 | 4,917 | [Daily history](https://www.eoddata.com/stockquote/AMEX/BIL.htm) and [intraday history](https://stockdataarchive.com/stocks/bil/) begin after [State Street’s May 25 listing](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil). Treat May 25 and 29 as unresolved if earlier history is offered. |

BIL limits the potential ten-fund panel to 4,917 closing observations or 4,916 close-to-close returns through the reference cutoff. Confirm the actual overlap before comparing portfolios. Do not splice a proxy or fill a hole with a previous close.

## Reading a report

`quantlab.history_coverage.coverage(symbol, dates, through=cutoff)` accepts the unsuffixed ticker, an iterable of US session dates and a `datetime.date` cutoff inclusive of that date. Supply a cutoff after the latest expected close has settled. XNYS is the lab’s common US equity calendar, including short sessions. It cannot establish a security-specific halt, venue exception or absence of trades. Check anomalies against exchange records.

- **PASS** requires every expected session exactly once and no other dates. Order is irrelevant for this check. Price quality, action completeness, point-in-time availability, rights and permission to use a dataset require separate checks.
- **REVIEW** reports consecutive missing sessions as `leading`, `internal`, `trailing` or `entire` gaps. A trailing gap measures stale coverage relative to the cutoff. Even a provider with a deliberately shorter window will show a leading gap.
- `observed_first`, `observed_last` and `observed_sessions` refer to unique matched sessions. `unexpected` counts all rows per date outside the calendar or window, including earlier and later rows. `duplicates` gives the full multiplicity of repeated dates. `duplicate_rows` counts copies beyond the first and can overlap `unexpected_rows`. Do not add these counts.
