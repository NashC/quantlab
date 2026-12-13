# SPDR distribution decisions

Reviewed December 13, 2026 for the [sector and industry archive](HISTORY_COVERAGE.md#sector-and-industry-archive) through December 11. Amounts are USD per share on the event date unless stated otherwise. Decisions below concern reconstructed cash. Keep the source files, adjusted-price series and validation flags unchanged. [ETF qualification](ETF_QUALIFICATION.md) is separate.

## Two high-confidence exclusions

**XHB** — Count one March 2026 dividend of $0.217863. The [State Street workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx), first sheet row 11326, gives March 23 as the ex-date and record date and March 25 as the payment date. The [quarterly schedule, page 3](https://www.ssga.com/library-content/products/fund-data/etfs/us/distribution/SPDR_Dividend_Distribution_Schedule.pdf#page=3) and [Cbonds](https://cbonds.com/etf/337/) agree on the dates. Exclude the additional March 26 entry. It has the earlier record date, lacks a payment date and would overstate the one-day cash return by about 7.56 basis points. The workbook has **no row** for March 26.

**XSW** — Exclude the September 18, 2023 entry. Workbook row 13330 records **explicitly zero** dividend and no gains. The scheduled September 19 record and September 21 payment dates do not indicate that any cash changed hands. The extra entry would overstate that day's cash return by about 7.68 basis points. The [2024 prospectus, Financial Highlights](https://www.sec.gov/Archives/edgar/data/1064642/000119312524248849/d865666d497.htm) and the subsequent financial statements agree on the fiscal total.

| Fund and fiscal year ending June 30 | Workbook amounts in quarter order | Workbook sum | Filed distributions |
|---|---|---:|---:|
| XHB 2026 | 0.157512 + 0.179940 + 0.217863 + 0.159873 | 0.715188 | [0.72, p. 117](https://connect.rightprospectus.com/SSGA/TADF/78464A888/NCSR?site=FundsOld&SPV=true) |
| XSW 2024 | 0 + 0.035610 + 0 + 0.135242 | 0.170852 | [0.17, p. 94](https://connect.rightprospectus.com/SSGA/TADF/78464A599/NCSR?site=FundsOld&SPV=true) |

For both ETFs, removing the disputed payment brings the vendor total within half a cent of the filing. Retaining it misses by over seven cents. The impact is the disputed cash divided by the previous raw close times 10,000, before rounding. Neither event coincides with a split. Both vendor adjusted series already reflect the disputed cash. Use raw closes and the reviewed cash ledger for a reconstruction. Do not add cash to an adjusted series. These conclusions use the issuer ledger and fiscal statements. No exchange cancellation notice or vendor explanation was located.

## Older material events

| Event | Evidence and treatment |
|---|---|
| XHS, December 18, 2015 | Prefer $0.496883, payable December 29. Row 11511 has $0.036236 income and $0.460647 short-term gain. FY2016 sums to $0.110491 income and $0.460647 gains, matching the [filed $0.11 and $0.46](https://www.sec.gov/Archives/edgar/data/1064642/000119312520285598/d96436d497.htm) after rounding. The competing series misses the $0.57 total. The September 2015 share split predates all four payments. |
| XHE, December 21, 2012 | Prefer $1.017166 payable January 4, 2013. Row 11460 includes $0.138126 income, $0.614377 short-term gain and $0.264663 long-term gain. Including the last component brings the annual sum to $1.099874 against [FY2013 $1.10](https://www.sec.gov/Archives/edgar/data/1064642/000119312513413682/d599138d485bpos.htm). The same filing supports a missing XAR gain, but exact terms and a usable XAR close remain open. |
| XHB, December 29, 2014 | Exclude the second December entry. Row 11371 records $0.047282 ex December 19, payable December 30. [Marilux](https://marilux.dev/en/data/XHB/dividends) agrees. The workbook sums to $0.178652 against [FY2015 $0.18](https://www.sec.gov/Archives/edgar/data/1064642/000119312515356460/d26524d485bpos.htm). |
| XBI, March 20, 2008 | Prefer zero. Row 11232 is explicit. The $0.691368 year agrees with [FY2008 $0.69](https://www.sec.gov/Archives/edgar/data/1064642/000095013508005960/b72158a1nvcsr.txt). The same filing supports a missing March 2006 XHB payment, but leaves its precise terms open. |
| XLF, March 18 and September 19, 2016 | Prefer $0.122995 in March, also reported by [Marilux](https://marilux.dev/en/data/XLF/dividends). The September distribution was [0.139146 shares of XLRE per XLF share](https://www.sec.gov/Archives/edgar/data/886982/000110465919001615/a19-1003_16424b2.htm). Keep that event blocked until the system can account for property and fractional settlements. |

## When the workbook is unreliable

* **September 15, 2006** — All nine original sector funds repeat their December 15 amounts exactly. Even provider agreement can conceal an error. For XLB, substituting the [CMoney](https://addition.cmoney.tw/etf/us/XLB/cashdividend) and [Finabase](https://finabase.io/symbol/xlb/dividends) candidate $0.18296 for $0.38364 brings the workbook fiscal sum to $0.783583. For XLE, [Twelve Data](https://twelvedata.com/markets/776406/etf/nyse/xle/historical-data/dividends) gives $0.17668 in place of $0.18369, yielding $0.672353. Both fit the [September 2006 filing](https://www.sec.gov/Archives/edgar/data/1064641/000095013506007241/b62739a1nvcsr.txt) at $0.78 and $0.67. Keep the exact amounts open pending an original payment record. The filing favors the provider for XLF, XLI, XLK, XLU, XLV and XLY. XLP fits both totals.
* **XLP and KIE** — XLP's December 18, 2009 workbook entry duplicates XLV's $0.171410. [Marilux](https://marilux.dev/en/data/XLP/dividends) reports $0.24865, consistent with the provider and [FY2010](https://www.sec.gov/Archives/edgar/data/1064641/000095012311101705/b89324a1nvcsr.htm). KIE's September 21, 2012 workbook entry duplicates June 15. [Slickcharts](https://www.slickcharts.com/symbol/KIE/dividend) and [FY2013](https://www.sec.gov/Archives/edgar/data/1064642/000119312513413682/d599138d485bpos.htm) support approximately $0.19 on the then-current basis. Preserve the provider cases for review.
* **September 17, 2010** — The workbook omits ten industry payments supported in aggregate by [FY2011](https://www.sec.gov/Archives/edgar/data/1064642/000119312512437488/d429564d485bpos.htm). [KRE](https://marilux.dev/en/data/KRE/dividends) and [XME](https://marilux.dev/en/data/XME/dividends) have corroborating payment dates of September 29. Do not turn a missing row into a zero.
* **KCE** — [Issuer NAV history](https://www.ssga.com/library-content/products/fund-data/etfs/us/navhist-us-en-kce.xlsx), rows 3427 and 3426, reports 1,750,000 shares outstanding on both May 6 and May 7, 2013. NAV moves from $39.712114 to $39.894390. Treat the apparent 0.8 factor as a possible feed basis change. Investigate all 29 affected early payments together with prices. NAV can itself be restated and cannot establish a legal split or a traded close.
* **December 1999 and 2000** — [Fiscal totals](https://www.sec.gov/Archives/edgar/data/1064641/000095013504000354/b49183s1e485bpos.txt) support counting XLB's gains only once and cast doubt on XLU's additional 1999 payment. Keep the dates open. Combined dividend and gain rows can mask different ex-dates and payment dates.

## Evidence versions

The [action correction archive](ACTION_CORRECTIONS.md) records eight cash scenarios. Six exclusions cover XHB in 2014 and 2026, XSW in 2023, XBI in 2008 and both XLB extras in 1999 and 2000. Two replacements use the issuer components for XHE and XHS. XLB uses the earlier combined payment in each scenario. The precise allocation by date remains uncertain. Other preferences in this report remain open. No fund qualifies on the strength of these scenarios alone.

The publisher links roll forward. Match the SHA-256 before using these row or page numbers. The two PDFs are State Street's June 30, 2026 annual financial statements. The fiscal check uses the absolute value of the distribution line in Financial Highlights. Fiscal sums can hide offsetting errors, and secondary feeds may share a supplier. Keep primary documents and case receipts private.

| Document | SHA-256 |
|---|---|
| State Street US distributions | `7012b78bb2fea80ba3c341f571c26e22a90f60923a94cabfcf6ed2c900efdc3a` |
| XHB annual financials, PDF page 121 | `951fa7d59d8f4de0d6052e2f2055b220b14b663a648bfcbd925dc92bb04e82aa` |
| XSW annual financials, PDF page 98 | `60013e6ae006f03229c3b9287083357bca7f7fd1d12b25665ea3848f6e0eb91f` |
| KCE NAV history | `c4372ea51372ba26854b8d5b208ff166b33e6392f536ea8e58793c3ebd7609fc` |
