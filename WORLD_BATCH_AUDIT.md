# First worldwide batch audit

December 14, 2026. The audit uses the 8,784-receipt December 13 projection and the 12 addresses selected by the batch report. Six were screened and six were in review. Each row below records a targeted check. The sample supports specific findings rather than an estimate of archive-wide error rates.

| Address | Screen | Audit finding |
|---|---|---|
| CGCV | Review | The September 30, 2026 ex-date is confirmed at $0.1268 per share. The vendor records $0.127 and its adjustment factor changes on September 28. The amount rounding alone cannot explain the timing. Keep the adjusted-price finding open. [Capital Group distributions](https://www.capitalgroup.com/individual/investments/exchange-traded-funds/historical-distributions?etf=CGCV) |
| COIA | Review | The February 13, 2026 return of about 33.25% agrees with a secondary close history and is plausible for the fund's daily 2× mandate. Keep the observed jump. The secondary supplier's independence is unknown. [ProShares](https://www.proshares.com/our-etfs/leveraged-and-inverse/coia) · [Close history](https://www.financecharts.com/etfs/COIA/summary/price) |
| EFAS | Review | Seven regular sessions lack a bar near inception, including the vendor's December 1, 2016 cash ex-date. Nasdaq's listing notice supports the trading window. The separate December 28 issuer declaration cannot establish the disputed December 1 event or whether trades occurred on the missing days. [Nasdaq circular](https://www.nasdaqtrader.com/content/newsalerts/2016/infocircular/EFAScircularBXPSX.pdf) · [Global X announcement](https://cms-stage-cdn.globalxetfs.com/2016-Year-End-Dividends.pdf) |
| AIMS | Screened | The first archived bar is February 10, 2026 and agrees with Nasdaq's listing date. The observed span has every mapped regular session. [Nasdaq listing notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=ETP2026-20) |
| BKAG | Screened | The archive starts at the issuer's April 24, 2020 inception date. The observed span has every mapped regular session. [BNY fund facts](https://im.bnymellon.com/content/dam/im/documents/compliancedocs/factsheet/monthly/4856.pdf) |
| DRMP | Screened | The first bar agrees with Cboe's June 11, 2026 listing date. The observed span has every mapped regular session. [Cboe listing](https://www.cboe.com/us/equities/listings/listed_products/symbols/DRMP/) |
| CGVIC | Review | Six observed bars leave 222 candidate gaps. The prospectus describes NAV-based NextShares trading, so the gaps and prices need product-specific evidence. Retain the gaps as unresolved. [Causeway prospectus](https://www.sec.gov/Archives/edgar/data/1693128/000119312518112966/d568171d497k.htm) |
| CTRU | Review | Five zero-volume bars follow the July 26, 2022 closing trade date. Exclude them from the derived trading input. Keep the separately flagged December 2021 adjustment open. [ARK liquidation supplement](https://www.sec.gov/Archives/edgar/data/1579982/000110465922080847/tm2221379d1_497.htm) |
| FEMA | Review | Nasdaq began listing the fund on June 1, 2022. The same fund adopted FIXT on February 15, 2023 and stopped trading on October 17, 2024. Exclude 503 earlier bars and six later bars. The central history remains a candidate pending reconciliation of ticker continuity and returns. [Nasdaq listing](https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2022-53) · [Symbol change](https://www.sec.gov/Archives/edgar/data/1727398/000089418922008828/R2.htm) · [Issuer liquidation notice](https://procureetfs.com/wp-content/uploads/2024/10/Disaster-Recovery-ETF-to-Close-Press-Release.pdf) |
| AQGX | Screened | Three zero-volume bars follow March 30, 2023, the last trading date of the AI Quality Growth ETF. Apply the trade-date exclusion. [OCC liquidation memo](https://infomemo.theocc.com/infomemos?number=52105) |
| DVXV | Screened | Three zero-volume bars follow the August 26, 2026 trading halt. Preserve the separate August 31 liquidation event for eventual cash reconciliation. [WEBs liquidation supplement](https://www.sec.gov/Archives/edgar/data/1580843/000121390026090266/ea0302118-01_497.htm) |
| FIEG | Screened | The issuer identifies this security as an ETN and says it moved to OTC as FIEGF after the April 12, 2019 close. The two archived bars make a thin sample. Leave coverage and venue classification open. [Deutsche Bank supplement](https://www.sec.gov/Archives/edgar/data/1159508/000095010319004961/dp105348_424b3-etna5.htm) |

The first and last observed bars describe the delivery. The checks above address dates, known events or identity as specified for each row. They confer no study approval.

## Trading-date exclusion

Run the preview or apply the version 1 rule to a private export. The command requires the exact reviewed checkpoint and matching directory identities. It never opens a writable connection to the archive.

```sh
uv run --locked --offline python -B -m quantlab.world_trade_dates
audit_dir="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-trade-dates.XXXXXXXX")"
uv run --locked --offline python -B -m quantlab.world_trade_dates \
  --out "$audit_dir/trading-dates-export.json"
```

| Address | Source bars | Retained | Excluded |
|---|---:|---:|---:|
| AQGX | 352 | 349 | 3 |
| CTRU | 163 | 158 | 5 |
| DVXV | 280 | 277 | 3 |
| FEMA | 1,108 | 599 | 509 |
| Total | 1,903 | 1,383 | 520 |

The export retains both sets of bars with receipt hashes and ordinals. Recombine the sets in session and ordinal order to reproduce the original row digest. Use only the retained set when testing trade availability. Liquidation proceeds require independent cash evidence. The exporter leaves other addresses and both source databases untouched.

Once maintenance has imported newer receipts, replay the first 8,784 receipts into a fresh private DuckDB file with `quantlab.world_database 2026-12-13 --limit 8784 --out PATH`. Pass that file as `--database PATH` when reproducing the export.

## Free VIX futures pilot

Use the November 2026 VIX contract (VXX26) and adjacent December 2026 contract (VXZ26) around their November 17 transition. The Cboe files retain session, last trade, daily settlement, volume and open interest. Use the published contract calendar and specification to interpret the November 18 final settlement for the expiring contract. [Cboe historical files](https://www.cboe.com/markets/us/futures/market-statistics/historical-data/futures/) · [Contract specification](https://www.cboe.com/tradable_products/vix/vix_futures/specifications)

- Outgoing VXX26 rose from a 22.5309 settlement on November 16 to 24.7417 on November 17. Incoming VXZ26 settled at 22.6881 on November 17 and 21.9372 on November 18. A hypothetical mark-to-market roll at the November 17 settlements gives +1.4599 points across those two holding intervals before costs. The 2.0536-point spread between the two November 17 settlements does not enter the holding P&L. Settlement marks are valuation inputs and do not establish executable fills. [November contract CSV](https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_2026-11-18.csv) · [December contract CSV](https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_2026-12-16.csv)
- The archived free FinzData comparison has ten matched contract-days across November 13–20. All ten closes agree with Cboe settlement. Eight volumes and nine open-interest values agree. The November 17 outgoing-contract volume and November 19 incoming-contract volume match Cboe's next recorded session. Use a fixed calendar roll for this pilot. A future volume- or open-interest-driven roll needs verified field semantics and publication timing.
- The pilot establishes a reproducible settlement check without purchasing data. It leaves paid history, private retention rights under a future subscription, publication timing and execution quality open.
