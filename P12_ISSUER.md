# P12.2 · SPY unit reconciliation and BIL settlement dates

**December 13, 2026 · Review open.** The SPY trust’s reported unit movements explain every fiscal year-end balance from 2007 to 2026. The check strengthens the case for continuity but cannot identify every action inside a year. The [P11 split count](P11_ISSUER.md) stays at 4,666 unsupported SPY sessions. Keep BIL’s payment-date simulation withheld.

## SPY shares outstanding

For each fiscal year ending September 30, subtract redemptions from the sum of opening units, units sold and units issued for reinvestment. Compare the result with that year’s **separately reported** outstanding units. All 20 residuals are zero. Ignoring the 332,020 reinvestment units would produce unexplained changes in the first four years.

The [September 2006 opening balance](https://www.sec.gov/Archives/edgar/data/884394/000095013607000545/file1.htm) is 431,250,096 units. The linked SEC filings give the annual closing counts in the trust’s financial statements or essential information. Use the unit transactions in the notes for 2007–08 and the changes in net assets for later years. Use the current-year unit column, excluding dollar amounts. Zero in the reinvestment column means no additional units in the reported movement schedule.

| Fiscal year and source | Units sold | Reinvestment units | Units redeemed | Units outstanding |
| --- | ---: | ---: | ---: | ---: |
| [2007](https://www.sec.gov/Archives/edgar/data/884394/000095013507007280/b67147a1nv30d.txt) | 1,838,900,000 | 80,264 | 1,754,500,000 | 515,730,360 |
| [2008](https://www.sec.gov/Archives/edgar/data/884394/000095013508007648/b72623a1nv30d.txt) | 3,304,850,000 | 95,213 | 3,022,850,000 | 797,825,573 |
| [2009](https://www.sec.gov/Archives/edgar/data/884394/000095012310005702/y02740e485bpos.htm) | 3,788,050,000 | 135,148 | 3,908,300,000 | 677,710,721 |
| [2010](https://www.sec.gov/Archives/edgar/data/884394/000095012310109631/b82994a1nv30d.htm) | 3,614,350,000 | 21,395 | 3,607,000,000 | 685,082,116 |
| [2011](https://www.sec.gov/Archives/edgar/data/884394/000095012311100622/b88694a1nv30d.htm) | 3,550,100,000 | 0 | 3,520,350,000 | 714,832,116 |
| [2012](https://www.sec.gov/Archives/edgar/data/884394/000119312512485808/d431348dn30d.htm) | 3,116,800,000 | 0 | 3,011,050,000 | 820,582,116 |
| [2013](https://www.sec.gov/Archives/edgar/data/884394/000119312513457894/d623691dn30d.htm) | 2,724,700,000 | 0 | 2,684,200,000 | 861,082,116 |
| [2014](https://www.sec.gov/Archives/edgar/data/884394/000119312514428689/d813757dn30d.htm) | 2,061,700,000 | 0 | 2,009,400,000 | 913,382,116 |
| [2015](https://www.sec.gov/Archives/edgar/data/884394/000119312515390230/d80506dn30d.htm) | 2,537,300,000 | 0 | 2,581,500,000 | 869,182,116 |
| [2016](https://www.sec.gov/Archives/edgar/data/884394/000119312516777823/d235904dn30d.htm) | 2,107,450,000 | 0 | 2,065,000,000 | 911,632,116 |
| [2017](https://www.sec.gov/Archives/edgar/data/884394/000119312517355427/d418234dn30d.htm) | 1,958,700,000 | 0 | 1,902,150,000 | 968,182,116 |
| [2018](https://www.sec.gov/Archives/edgar/data/884394/000119312518334730/d613130dn30d.htm) | 2,275,100,000 | 0 | 2,281,850,000 | 961,432,116 |
| [2019](https://www.sec.gov/Archives/edgar/data/884394/000119312519302203/d818891dn30d.htm) | 1,753,650,000 | 0 | 1,791,100,000 | 923,982,116 |
| [2020](https://www.sec.gov/Archives/edgar/data/884394/000119312520305082/d72640dn30d.htm) | 2,081,250,000 | 0 | 2,128,300,000 | 876,932,116 |
| [2021](https://www.sec.gov/Archives/edgar/data/884394/000119312521342303/d254116dn30d.htm) | 1,652,950,000 | 0 | 1,633,250,000 | 896,632,116 |
| [2022](https://www.sec.gov/Archives/edgar/data/884394/000119312522293237/d309469dn30d.htm) | 1,757,900,000 | 0 | 1,729,600,000 | 924,932,116 |
| [2023](https://www.sec.gov/Archives/edgar/data/884394/000119312524016958/d109104d497.htm) | 1,598,300,000 | 0 | 1,577,850,000 | 945,382,116 |
| [2024](https://www.sec.gov/Archives/edgar/data/884394/000119312525014030/d912756d497.htm) | 1,848,950,000 | 0 | 1,767,150,000 | 1,027,182,116 |
| [2025](https://www.sec.gov/Archives/edgar/data/884394/000119312525297563/d18808dn30d.htm) | 1,672,050,000 | 0 | 1,678,250,000 | 1,020,982,116 |
| [2026](https://www.sec.gov/Archives/edgar/data/884394/000119312526480231/d149828dn30d.htm) | 1,968,700,000 | 0 | 1,919,250,000 | 1,070,432,116 |

Across the whole period, 431,250,096 + 47,211,750,000 + 332,020 − 46,572,900,000 = 1,070,432,116. The [arithmetic check](tests/test_spy_units.py) verifies each transition offline. It checks transcription consistency only. Recheck the linked originals before relying on any row.

### Additional checks on the SPY transcription

The [2008 filing](https://www.sec.gov/Archives/edgar/data/884394/000095013508007648/b72623a1nv30d.txt) and the [2026 annual report](https://www.sec.gov/Archives/edgar/data/884394/000119312526480231/d149828dn30d.htm) describe 50,000-unit creation and redemption blocks. The 2008 report separately identifies reinvestment units. The [2010 prospectus](https://www.sec.gov/Archives/edgar/data/884394/000095012310007715/y02819e497.htm) connects SPY on NYSE Arca to CUSIP 78462F103 and the same block size.

All 40 reported gross sales and redemption counts are divisible by 50,000. From fiscal 2010 onward, outstanding units leave a remainder of 32,116 after division by 50,000. This detects some paired transcription errors that leave the annual balance unchanged. The tests also compare annual net changes against the two filings’ multi-year tables. The 2008 table gives +84,480,264 and +282,095,213 for 2007–08. The 2026 table gives +81,800,000, −6,200,000 and +49,450,000 for 2024–26. All five match. The trust published the comparative columns, so these checks add no independent publisher.

These annual intervals bracket the full May 31, 2007 to December 12, 2025 gap. The endpoints extend beyond the gap. Restated unit histories or offsetting events could still reconcile. A split of an underlying S&P 500 constituent affects a different security. [Marketlog’s US SPY entry](https://www.marketlog.com/symbol/spy-arcx) explicitly reports no split and identifies CUSIP 78462F103. Its [BIL](https://www.marketlog.com/symbol/bil-arcx/splits) and [EEM](https://www.marketlog.com/symbol/eem-arcx/splits) pages reproduce the known 2017 reverse and 2008 forward splits. This secondary summary lacks dated coverage boundaries and confirmed upstream independence. Do not turn either check into an empty split ledger.

For qualification obtain an explicit history of forward and reverse splits for SPY units from the trustee or an eligible independent provider, including the quiet intervals through the actual capture cutoff. Retain the two flagged long SPY responses and the [original coverage requirements](HISTORY_EVENTS.md).

## BIL distributions in 2008

The [original Amex registration](https://www.sec.gov/Archives/edgar/data/1064642/000095013507003393/b65620a1e8va12b.txt) identifies the SPDR Lehman 1–3 Month T-Bill ETF. [NSCC’s November 7, 2008 notice, page 5](https://www.dtcc.com/-/media/Files/pdf/2008/11/7/OTC217.pdf#page=5) maps BIL to **78464A680**. Use that historical identifier when looking for announcements. The [current sponsor page](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil) lists 78468R663. The NSCC entry establishes identity only.

| Ex-date and cash per original share | Findings | Missing evidence |
| --- | --- | --- |
| March 3 · $0.086739 | [Amex’s ordinary dividend convention](https://www.sec.gov/files/rules/sro/amex/34-51250.pdf#page=2) places the ex-date two business days before the record date. March 5 fits that convention, subject to any special ruling. The [issuer workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx) repeats February 5 and 11 across nine funds. [Marilux](https://marilux.dev/en/data/BIL/dividends) and [the EODHD comparison](P10_ACTIONS.md) support March 11 as the proposed payment. | Obtain the actual declaration or correction covering the March record and payable dates. A record-date rule cannot determine a payment date. |
| November 3 · $0.047174 | Both sources give November 5 for the record date. [FINRA’s 2008 calendar, page 4](https://www.finra.org/sites/default/files/NoticeDocument/p037658.pdf#page=4) confirms trading on November 11 without settlement. [NSCC A#6726, page 3](https://www.dtcc.com/-/media/Files/pdf/2008/10/20/a6726.pdf#page=3) moves November 11 dividend payments to November 12. This supports separate entries for the issuer’s nominal date and expected clearing date. | Obtain a BIL-specific event or DTC credit record. The [earlier download attempt](P11_ISSUER.md) failed. The indexed notice was rechecked on page 3 under Dividends. |

The [NSCC notice](https://www.dtcc.com/-/media/Files/pdf/2008/10/20/a6726.pdf#page=3) also moves a November 11 record date or due-bill redemption date **back** to November 10. That provision does not move BIL’s November 5 record date. Only the payable-date provision points **forward** to November 12. Do not apply a blanket holiday shift to all fields.

The [trust’s original book-entry provisions](https://www.sec.gov/Archives/edgar/data/1064642/000095013507003300/b65524a1e485bpos.txt) describe payment through DTC or its nominee. Participants handle onward payment under their arrangements with beneficial owners. A broker cash posting or equivalent evidence is needed to establish when a particular investor could reinvest. Keep the [timing sensitivities](P11_ISSUER.md#conditional-impact-on-one-distribution) as scenarios. No date, correction, eligibility decision or study was changed.
