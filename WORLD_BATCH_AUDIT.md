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

### Batch preview

The batch preview uses a matching replay-verified [quality snapshot](WORLD_SCREEN.md#batch-quality-report). It checks each reviewed fund's directory identity, venue and original price-row digest. It can run after additional receipts arrive in the same vintage. A changed or blocked input appears in `skipped_rules` for review.

```sh
audit_dir="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-trade-dates.XXXXXXXX")"
uv run --locked --offline python -B -m quantlab.world_trade_dates --batch \
  --out "$audit_dir/batch-preview.json"
```

Use `--database PATH --quality-snapshot PATH` together to replay a saved checkpoint. If maintenance has moved on, rebuild the first 8,784 receipts and generate a verified snapshot for that private projection.

```sh
uv run --locked --offline python -B -m quantlab.world_database 2026-12-13 \
  --limit 8784 --out "$audit_dir/first.duckdb"
uv run --locked --offline python -B -m quantlab.world_quality 2026-12-13 \
  --database "$audit_dir/first.duckdb" --verify --snapshot "$audit_dir/first-quality.json.gz"
uv run --locked --offline python -B -m quantlab.world_trade_dates --batch \
  --database "$audit_dir/first.duckdb" --quality-snapshot "$audit_dir/first-quality.json.gz" \
  --out "$audit_dir/first-preview.json"
```

The quality command exits 2 if the archive has more receipts than the replayed prefix. Check that it wrote a snapshot for the requested checkpoint before proceeding. The private preview records exact proposed exclusions, including prior values, receipt IDs, source ordinals, reasons and a hash of the reviewed dates and citations. The scope is trade availability on the recorded listing venue. Treat liquidation proceeds as separate cash evidence.

| Additional fund scope | Proposed exclusions | Reviewed trading dates |
|---|---:|---|
| ASHX | 11 | NYSE Arca trading ended March 13, 2024. [DBX ETF Trust filing](https://www.sec.gov/Archives/edgar/data/1503123/000008805324000103/st_prosaistkr24-10.htm) |
| BSCO, BSJO, BSMO | 2 each | One Invesco supplement establishes the December 13, 2024 Nasdaq closing trade date for all three. [Invesco filing](https://www.sec.gov/Archives/edgar/data/1657201/000119312524267884/d941760d497k.htm) |
| CHIH | 678 | NYSE Arca trading began December 11, 2018 and ended February 16, 2024. The archive shows 483 earlier bars and 195 later bars, including one later positive-volume row. [NYSE listing bulletin](https://www.nyse.com/publicdocs/nyse/markets/nyse/rule-interpretations/2018/NYSE-RB-18-136.pdf) · [Global X filing](https://www.sec.gov/Archives/edgar/data/1432353/000143235324000016/ck0001432353-20221031.htm) |

The first checkpoint produced **1,215** proposed exclusions and **10,378** retained rows across nine reviewed histories. The review list found leading or trailing runs of reported zero volume at 425 delisted US ETF addresses with an unambiguous directory entry and at least one positive-volume bar. Preview version 2 ranks by rows still outstanding after matching reviewed exclusions to each receipt and side. It leaves **419 histories** for follow-up, including 416 without a proposal and three with an unresolved leading edge. Use those observations to locate dated filings. They do not establish listing dates, explain gaps or authorize exclusions.

### Global X group review

The common Global X notice supports the February 16, 2024 last trading day for CHIE, CHII, CHIK, CHIM, CHIR, CHIS and CHIX. The December 11, 2018 opening notice also supports the first trading day of CHIK, CHIR and CHIS. CHIR's verified reverse split connects the earlier directory identity with the later liquidation identity. The preview applies venue boundaries and preserves the recorded share units. [Liquidation filing](https://www.sec.gov/Archives/edgar/data/1432353/000143235324000014/a497-internationalfundsrel.htm) · [NYSE opening notice](https://www.nyse.com/publicdocs/nyse/markets/nyse/rule-interpretations/2018/NYSE-RB-18-136.pdf) · [CHIR reverse split](https://infomemo.theocc.com/infomemos?number=51483)

EMFM used the amended May 17, 2024 NYSE Arca closing date. The superseded February date would have tagged 63 earlier observations, including 53 with positive volume. CHIC and CHIU remain open for venue and ticker-continuity review. [Amended filing](https://www.sec.gov/Archives/edgar/data/1432353/000143235324000327/ck0001432353-20231031.htm) · [OCC confirmation](https://infomemo.theocc.com/infomemos?number=54631)

The eight completed evidence reviews add **81 proposals** across the same first checkpoint. The revised preview has **1,296 proposed exclusions across 17 histories** and **412 histories with unresolved boundary rows**. Liquidation distributions remain in their original action records.

To inspect the automatic preview and its latest diff, use the private output from [maintenance](WORLD_MAINTENANCE.md#inspect-the-last-run).

```sh
maintenance="$HOME/Library/Application Support/QuantLab/Market/Historian/maintenance"
uv run --offline --locked python -B -m quantlab.world_trade_dates \
  --read-published "$maintenance/trading-date-preview.json.gz"
```

### Repeated price blocks

Six distinct US addresses have the same raw open, high, low, close and volume on 481 dates from January 2, 2015 through December 1, 2017. The stored response bytes reproduce the match for AYTEF, BNE, EEMD_old, EVXX, FDTB and FIXT_old. One row in each copy reports positive volume. EVXX and FDTB both began trading in 2023, after every observation in their delivered histories. Keep both deliveries for evidence and hold their prices for review. [EVXX shareholder report](https://www.sec.gov/Archives/edgar/data/1540305/000139834424005799/fp0086740-3_ncsr.htm) · [FDTB listing notice](https://www.cboe.com/us/equities/notices/new_listings/details/?etf=true&firm_name=Foundations+Investment+Advisors%2C+LLC&first_trade_dt=2023-10-03&ipo=true&symbols=FDCE%2CFDGR%2CFDTB%2CFDVL)

The BNE identity and venue match its December 8, 2020 commencement and pre-open halt on September 27, 2024. The reviewed rule proposes 481 earlier rows and three later rows for exclusion from the NYSE Arca trading input. It retains 956 price rows, including both boundary dates, and leaves both distributions in the archive. The 8,784-receipt baseline now previews **1,780 exclusions across 18 histories**. Only BNE was added in this review. [BNE listing circular](https://nasdaqtrader.com/content/newsalerts/2020/infocircular/BNEcircular.pdf) · [Fund commencement](https://www.sec.gov/Archives/edgar/data/1540305/000139834422013065/fp0077250_ncsrs.htm) · [Liquidation supplement](https://www.sec.gov/Archives/edgar/data/1540305/000089418924005007/bne-liquidationstickerx082.htm)

An exact quarterly OHLCV scan in the US market from 2015 through 2026 flagged **27 addresses in 76 groups** at this checkpoint. The scan requires at least 35 unique dates and 20 distinct closing prices per block, including rows whose volume is zero. It ignores adjusted close and needs matching date sets. The counts omit partial overlaps, shorter blocks and less varied prices. Use each group as a review lead, especially when listings share an issuer, security identity or ticker across time. The scan grants no exclusions or research approval.

```sh
uv run --locked --offline python -B -m quantlab.world_duplicate_blocks 2015 2026 --market US
```

Use `--out PATH` in a private directory to retain the matching groups. Run the scan and `world_trade_dates --batch` against the same replay-verified quality snapshot after new receipts land. Compare membership and BNE's retained and proposed counts before applying any derived export.

## Free VIX futures pilot

Use the November 2026 VIX contract (VXX26) and adjacent December 2026 contract (VXZ26) around their November 17 transition. The Cboe files retain session, last trade, daily settlement, volume and open interest. Use the published contract calendar and specification to interpret the November 18 final settlement for the expiring contract. [Cboe historical files](https://www.cboe.com/markets/us/futures/market-statistics/historical-data/futures/) · [Contract specification](https://www.cboe.com/tradable_products/vix/vix_futures/specifications)

- Outgoing VXX26 rose from a 22.5309 settlement on November 16 to 24.7417 on November 17. Incoming VXZ26 settled at 22.6881 on November 17 and 21.9372 on November 18. A hypothetical mark-to-market roll at the November 17 settlements gives +1.4599 points across those two holding intervals before costs. The 2.0536-point spread between the two November 17 settlements does not enter the holding P&L. Settlement marks are valuation inputs and do not establish executable fills. [November contract CSV](https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_2026-11-18.csv) · [December contract CSV](https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_2026-12-16.csv)
- The archived free FinzData comparison has ten matched contract-days across November 13–20. All ten closes agree with Cboe settlement. Eight volumes and nine open-interest values agree. The November 17 outgoing-contract volume and November 19 incoming-contract volume match Cboe's next recorded session. Use a fixed calendar roll for this pilot. A future volume- or open-interest-driven roll needs verified field semantics and publication timing.
- The pilot establishes a reproducible settlement check without purchasing data. It leaves paid history, private retention rights under a future subscription, publication timing and execution quality open.
