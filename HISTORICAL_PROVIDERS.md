# Historical ETF feeds | P4.7b

**12 December 2026 · Spend $0 now.** Use the existing files and scheduled receipts to test the importer. If the [coverage audit](HISTORY_COVERAGE.md) finds a decision-changing gap in older bars or corporate actions, the first paid candidate is one month of EODHD Historian. Upgrading the same feed cannot independently explain a discrepancy.

The goal is daily US regular-session history from each fund’s first trading session, including raw OHLC, volume with a documented share basis, adjusted close, cash distributions and splits. A private archive must remain usable after cancellation, including its encrypted backups. These are published offers for one person’s research. No account, checkout, actual ticker response or completeness was tested in this comparison.

## Shortlist

| Source and advertised price | What it provides | Fit for an immutable private archive |
|---|---|---|
| [EODHD Free](https://eodhd.com/help/plans) · $0 | One trailing year of daily prices and both action feeds, 20 calls per day. | Keep collecting. Additional requests cannot extend the historical entitlement. |
| [EODHD Historian, EOD Historical All-World](https://eodhd.com/pricing) · US$19.99 monthly or US$199 annually | Advertises 30+ years depending on instrument and endpoint. Includes [daily bars](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) and separate [dividend and split APIs](https://eodhd.com/financial-apis/api-splits-dividends). Confirm each start date, including pre-2003 SPY. | [Eligible personal users](https://eodhd.com/help/personal-use) can [keep private originals, results and backups after downgrade](https://eodhd.com/help/storage). No sharing. [Terms](https://eodhd.com/financial-apis/terms-conditions) warn of indicative prices and nonrefundable payments. Verify checkout currency and total. |
| Marilux · $0 daily CSV on the ticker pages below. [Stocks Advanced](https://marilux.dev/en/pricing) costs US$16.99 for 30 days. | Manual raw and adjusted exports offer a separate comparison. The API includes actions and 20+ years of bars. Paired price files alone cannot establish an event ledger. | [Terms §3](https://marilux.dev/en/terms) permit internal retention after ordinary closure and prohibit raw redistribution. Breach can require deletion. Verify regular-only output, volume units and free grouping limits before export. |
| [Tiingo](https://www.tiingo.com/pricing) · Starter $0, Power US$30 monthly | [Daily prices and actions](https://www.tiingo.com/documentation/end-of-day), 30+ years advertised. | Exclude both. [Terms §1.6](https://www.tiingo.com/tos/) prohibit validating another dataset. Starter forbids durable storage even of results. Paid data including backups must be deleted when access ends. |
| [Norgate US Stocks Platinum](https://norgatedata.com/stockmarketpackages.php) · US$346.50 for six months or US$630 annually | History to 1990, [US ETFs from 1993](https://norgatedata.com/data-package-faq.php). | Exclude. [License §21](https://norgatedata.com/subscribe/eula.php) and [retention FAQ](https://norgatedata.com/faq.php) require removing exported data, snapshots and backups after expiry. |

## What the free catalog can cover

These Marilux dates describe advertised download ranges. Measure actual gaps against expected sessions separately.

| Earliest advertised date | ETFs |
|---|---|
| 2003-09-10 | [SPY](https://marilux.dev/en/data/SPY/), [QQQ](https://marilux.dev/en/data/QQQ), [IWM](https://marilux.dev/en/data/IWM/), [EFA](https://marilux.dev/en/data/EFA/), [EEM](https://marilux.dev/en/data/EEM/), [IEF](https://marilux.dev/en/data/IEF/), [TLT](https://marilux.dev/en/data/TLT/) |
| 2004-09-29 | [VNQ](https://marilux.dev/en/data/VNQ) |
| 2004-11-18 | [GLD](https://marilux.dev/en/data/GLD/) |
| 2007-05-30 | [BIL](https://marilux.dev/en/data/BIL/) |

The seven funds in the first row all have [earlier target dates](src/quantlab/history_coverage.py). Paying for those earlier bars alone adds no dates to a study requiring all ten funds. BIL limits the common price window, and the first return needs another close. Test [QQQ’s QQQQ interval](https://marilux.dev/en/data/QQQ) for continuity and [BIL’s 2017-11-30 reverse split](https://marilux.dev/en/data/BIL/) for unit errors. Never substitute a proxy before inception.

## Before any purchase

1. Document which gap would change a research decision. Save current terms, eligibility, quote and per-symbol coverage evidence privately. Require owner approval and cancel renewal if buying a single month.
2. Budget 30 requests before retries for ten funds, one [price](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) and two [action](https://eodhd.com/financial-apis/api-splits-dividends) requests per fund. The [Pi ledger](collector/README.md#shared-eodhd-quota) still caps all clients at 18 calls per UTC day. The daily batch needs 14 before retries. Schedule any backfill separately through that ledger, preserving capacity for routine jobs. Reject inconsistent vintages across batches.
3. Preserve JSON, request parameters without credentials, retrieval times and hashes. [Dividend JSON](https://eodhd.com/financial-apis/api-splits-dividends) preserves historical cash per share in `unadjustedValue` and current-share cash in `value`. Use ex-dates, verify same-day action order and parse splits as new shares per old share. Apply [volume conversion](DATA.md#when-to-change-feeds) before using raw prices.
4. Reconcile actions with issuer evidence and daily returns with a separate feed. Investigate session gaps, unexplained actions and discrepancies above the [existing 1 bp threshold](DATA.md#when-to-change-feeds). [EODHD revises history](https://eodhd.com/help/methodology) without publishing earlier vintages. Keep snapshots separate, avoid stitching and leave the archived evaluation untouched.
