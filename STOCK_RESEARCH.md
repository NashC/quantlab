# US stock research · P82

## Archive screening and exits

At the 304,038-response checkpoint, the Pi screened 50,982 US common stock directory entries over the same 503 sessions. Run `python -IB -m quantlab.stock_archive_screen` on a verified projection with its matching quality report. This reads the pinned prefix even if later deliveries are present.

| Stage | Active | Delisted | Total |
|---|---:|---:|---:|
| Directory rows | 17,524 | 33,458 | 50,982 |
| Complete price paths | 4,988 | 379 | 5,367 |
| Preliminary candidates | 3,768 | 213 | 3,981 |

The action check covered 15,567 dividend records and 601 split records. Of the candidates, 1,678 had no reported actions, 2,072 require term review and 231 had unresolved issues. The exception counts overlap. For example, 4,474 unexplained daily adjustments affected 115 listings. The tighter price receipt check excluded one additional listing before action review. Empty endpoints do not independently establish no events. No listing is authorized by this inventory.

Run `python -IB -m quantlab.stock_historical_exits 2025-12-31` for the selected membership changes. Among 50 removals the [exit review](src/quantlab/stock_historical_exits.py) links 12 merger filings, identifies three exchange suspensions or proceedings, leaves 35 unclassified and verifies no settlements. Index removal alone cannot determine a sale price. The 50 recorded additions do not establish a complete starting roster.

### Liquidity preview and adjustment investigation

On the private Studio host, run `python -IB -m quantlab.stock_sample_preview` once against the verified default archive. The preparation step pins 304,038 responses and checks the packet digest. Studio reads only that private packet. Choose **Multi-year stocks → Check sample capacity** to apply the lookback, reset interval, target size and average daily dollar volume threshold. The seven-stock run and saved receipts remain separate.

The first 100 by the [fixed hash rule](src/quantlab/stock_universe_pilot.py) among 1,678 candidates with no reported actions include 94 active and six delisted listings. At $10 million over 63 sessions, 39–48 passed at 21-session resets across 21 decisions. No returns were used to rank candidates. Requiring complete histories and no reported actions uses future information. This sample measures data availability and liquidity only.

Run `stock_residuals.investigate(db)` immediately after `stock_archive_actions.classify(db)` in the pinned transaction. Of 4,474 flagged intervals, 46 involved cash, 12 occurred on split dates, one followed a non-session action and one was at the numerical threshold. Among 4,414 remaining intervals, 3,052 were compatible with four-decimal rounding under one adjustment factor across the surrounding action-free period. The other 1,362 failed that test. Prioritize JTAI (331 such failures) and confirm provider precision before interpreting FNGR, VYNE or MOB. All flags remain open.

### Dated evidence follow-up

- Run `python -IB -m quantlab.stock_opening_roster 2025-12-31` to compare the pre-2024 cutoff with the later notices. The opening evidence includes 15 additions and 15 deletions. Through 2025, 48 of 50 deletions have no earlier observed addition. The missing starting population has unknown size.
- Run `python -IB -m quantlab.stock_removal_identity` on the pinned Pi archive. Among 50 removals, 47 have a unique directory lead, two share identifiers (SIVB and FRC) and one fails the listing screen (ANSS). Both adjacent sessions show a positive close and volume for 36. These are retrospective observations only.
- Run `python -IB -m quantlab.stock_exit_delivery 2025-12-31` for dated issuer evidence. Six acquirer disclosures corroborate aggregate consideration and two establish issuance dates. No broker credit date is documented. Leave holdings unresolved.
- Run `stock_break_review.investigate(db)` in the same transaction as the residual review. The 1,362 intervals span 19 periods in 16 listings. JTAI, FULC and DFDV account for 820. Local tests identify 55 possible isolated marks affecting 110 intervals and 32 possible sustained shifts. These diagnostics never alter prices. JTAI's two-split hypothesis disagrees with all 503 marks and includes a later notice solely for retrospective review.

## Two-year stock screening

Open **Multi-year stocks** in `python -IB -m quantlab explore studio` to run the original basket or an exploratory subset, inspect the three matched wealth paths and trade dates, change settings and save a private receipt. Paste its hash into **Replay saved run** on the same clean revision. The browser and CLI share the same calculations, receipt format and verification checks. The broader inventory above remains separate.

For a saved custom run from the command line, use `python -IB -m quantlab.stock_multiyear --symbols ABNB FICO UBER --top 2 --start 2024-01-02 --end 2025-12-31 --save`. Replay with `--replay RECEIPT` alone.

**Custom comparisons.** In Studio select any nonempty subset of the seven, set the maximum holdings no higher than the number selected and use exchange sessions for both dates. The first close starts the lookback. Allow at least the lookback plus three sessions, including entry and liquidation. All three displayed portfolios use the same dates. Equal weight holds only the chosen names and SPY remains the benchmark. Existing claims outside the window are excluded. Results selected after inspecting performance are exploratory. The separate liquidity preview always uses its original sample and dates.

The [study rules](STOCK_LONG_PROTOCOL.md) fix seven scheduled additions from 2023. Use a clean checkout and the local receipt archive. Save privately and reproduce the exact inputs and outputs on the same Git revision.

```sh
.venv/bin/python -IB -m quantlab.stock_multiyear --save
.venv/bin/python -IB -m quantlab.stock_multiyear --replay RECEIPT
```

Replace RECEIPT with the returned hash. To explore a different setting use `--lookback` for trailing return intervals, `--top` for the number of holdings, `--minimum` for minimum average daily close times volume in dollars, `--interval` for sessions between resets and `--fee-bp` for one-way costs. Changing settings creates a sensitivity check. Selection uses observations through the decision close only. The next close determines fill prices. A liquidity screen can leave fewer holdings or keep cash when none qualify.

Compare `ranked` only with `matched_equal` and `matched_spy`. The two `full_` accounts start earlier. SPY is held without interim resets and dividends accumulate in cash after payment. The filing checks establish identity at specific dates. Continuity between filings and an exhaustive historical index roster remain unverified. Later filings serve only as retrospective evidence. No trading authority is implied.

### First exploratory comparison

The fixed panel has 503 sessions from December 29, 2023 through December 31, 2025. It includes 24 dividend events and a single split. Returns are cumulative after 5 bp per dollar traded. Every account starts at $10,000. Values below include unpaid claims at the final close.

| Comparison | Account | Ending value | Net return | Worst drawdown | Fees |
|---|---|---:|---:|---:|---:|
| Full period | Seven equal weights | $13,179.80 | +31.80% | −24.52% | $21.16 |
| Full period | SPY | $14,716.54 | +47.17% | −18.51% | $12.21 |
| After 63 intervals | Three momentum leaders | $9,743.71 | −2.56% | −29.71% | $74.35 |
| After 63 intervals | Seven equal weights | $11,763.73 | +17.64% | −24.52% | $18.65 |
| After 63 intervals | SPY | $13,360.99 | +33.61% | −18.56% | $11.56 |

A separate fixed-point fee calculation using the same normalized inputs reproduced the selections and all 2,326 daily values within a cent. The result describes one previously explored group of entrants. It does not establish a population effect. The [action audit](src/quantlab/stock_long_actions.py) documents the issuer precision used for SPY, two BX declaration discrepancies and the ex-date availability assumption for JBL. The [identity audit](src/quantlab/stock_long_identity.py) records filing checkpoints and gaps. The final SPY dividend is still receivable on December 31.

## Quarterly stock cohorts

In the local Studio, choose **Stock cohorts** and **Check local archive** with the default archive and a clean checkout. Select a runnable date and **Run and save**. Every saved packet in the private Studio stock-cohorts directory includes source hashes, the full price window, assumptions and both accounts. The server reads it back and recalculates it. This local check does not establish encrypted recovery.

The [protocol](STOCK_COHORT_PROTOCOL.md) fixes 12 independent comparisons. The [notice inventory](src/quantlab/stock_notices.py) records 27 additions and 27 removals in 11 dated releases. The [runner](src/quantlab/stock_cohort_runner.py) requires complete identity coverage. March 2025 is blocked by conflicting EXE, CHK and warrant identifiers. December 2025 is blocked by multiple listings with the same CRH identifier. June 2025 lacks verified notice coverage. No missing quarter is scored as cash.

| Effective date | Basket | Net return | SPY | Worst basket drawdown |
|---|---|---:|---:|---:|
| 2023-03-20 | FICO | −0.33% | +3.71% | −4.31% |
| 2023-06-20 | PANW | +1.21% | +3.86% | −9.79% |
| 2023-09-18 | BX, ABNB | −10.03% | −1.61% | −11.22% |
| 2023-12-18 | UBER, JBL, BLDR | +1.40% | +1.50% | −6.19% |
| 2024-03-18 | SMCI, DECK | −2.33% | −3.04% | −14.03% |
| 2024-06-24 (prior) | CRWD, GDDY, KKR | −8.12% | −0.76% | −10.64% |
| 2024-09-23 | PLTR, DELL, ERIE | +1.76% | +2.00% | −6.07% |
| 2024-12-23 | APO, WDAY | −3.17% | −0.42% | −10.06% |
| 2025-09-22 | APP, HOOD, EME | −1.30% | +1.12% | −8.72% |

The initial three receipts and source evidence on revision `0c2117a` replayed from encrypted snapshot `5777f0fe80e6`. The expansion adds four dates after identity review and a change to volume checks. A zero-volume warning now requires an exact match to all flagged bars, each outside the full 22-session window. This retrospective change followed the first three results. Preserve the original three separately.

Revision `d72ab87` reproduced seven baskets and twelve sensitivities from encrypted snapshot `71751ecbe528`. Two additional September baskets use [reviewed cash terms](src/quantlab/stock_cash_events.py). Opening holders accrue dividends on the ex-date. Only settled cash funds trades. End value includes unpaid claims, including $12.64 for DELL in September 2024 and $1.29 for EME in September 2025. Payment dates model availability. The four reviewed payouts are the full current dividend scope.

Equal and custom weights can reset every five or ten sessions after purchase. The final sale supersedes a reset and costs apply to both sides of every trade. Compare with unchanged weights over the same window. The general engine accepts longer qualified paths. Studio remains limited to these event windows.

The [SPY proxy importer](src/quantlab/stock_roster.py) checks the December 2022 schedule from March 1, 2023 onward. The rendered SEC schedule was tested after reconstructing its table. Direct SEC download was blocked, original markup remains unverified and the FMC share counts differ across filings. No proxy position establishes index membership.

Custom whole-percentage portfolios and the five-session leader are exploratory sensitivities. The latter ranks each stock by its fifth close after inclusion divided by the inclusion close, splits ties equally, enters at the following close and holds for at most 15 intervals. Compare with equal weight and SPY over exactly those dates. All strategies require evidence for every member even when its weight is zero.

The [membership history](src/quantlab/stock_membership_events.py) also records selected off-cycle changes. Open **Other index changes** for their announcement and effective dates. The opening roster and off-cycle completeness remain unknown. The [event diagnostics](src/quantlab/stock_event_review.py) compare all 2,274 zero-volume flags for FICO, JBL and CRH to their windows and value four distributed securities at same-day closes for investigation only. The marks do not establish settlement.

The sample is incomplete and selected by evidence availability. No pooled estimate is reported. A separate [action review](src/quantlab/stock_action_resolution.py) documents six gross terms across 16 same-day collisions and checks CADE, MOGO and MGIC continuity. None of these observations authorizes a price splice or payout correction.

## Dated additions pilot

The [June 7, 2024 S&P notice](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20240607-1472747/1472747_finaljuneshuffle546.pdf) names KKR, CrowdStrike and GoDaddy as additions effective before the June 24 open. [Entry evidence](src/quantlab/dated_additions.py) links each share class to pre-announcement filings and uses June 10 as the first conservative decision close. The complete announcement cohort determines inclusion. Later directory status and end-of-period survival do not select the stocks. Missing evidence stops the entire comparison.

The pilot asks how the three entrants performed together immediately after inclusion. It uses June 24 as the decision close, buys equal dollar amounts at the June 25 close and liquidates after 20 return intervals at the July 24 close. SPY follows the same schedule. Both accounts start with $10,000, use fractional shares and pay five basis points on purchases and sales. The comparison assumes close execution with no additional spread, taxes, impact or interest. It does not license ongoing membership inference or simulate the full index.

| Account | Ending cash | Net return | Worst drawdown |
|---|---:|---:|---:|
| Three additions | $9,188.08 | −8.12% | −10.64% |
| SPY | $9,924.00 | −0.76% | −4.23% |

This is one exploratory event selected retrospectively. It cannot estimate a general index effect. The three stocks are outside the earlier 598-stock screen. The original receipts include empty action responses and a GoDaddy zero-volume observation dated March 31, 2015. The scoped check requires complete valid bars and no reported actions during this window, and reconciles raw and adjusted paths. A single provider cannot independently establish event absence. A different window requires new evidence.

### Reproduction

From the research checkout with private inputs available, use a new output file outside the checkout. The loader matches the first 304,038 original receipt records to the frozen metadata digest and verifies the selected payloads. It creates a temporary database in memory. Later collection may continue independently.

```sh
.venv/bin/python -IB -m quantlab.additions_pilot --out "$PRIVATE_RECEIPT"
.venv/bin/python -IB -m quantlab.stock_exit_evidence
.venv/bin/python -IB -m quantlab.independent_june
```

The exit review keeps the 13 inactive listings separate. The principal events all occur after the window. The [Cadence merger](https://www.sec.gov/Archives/edgar/data/1614184/000114036121035867/brhc10030203_8k.htm) also exposes ticker reuse within the window. Confirm the predecessor and survivor histories before connecting observations. MOGO and MGIC require date reconciliation. No broker settlement time was inferred.

The independent dividend check compares the archived [State Street distribution workbook](https://www.ssga.com/library-content/products/fund-data/etfs/us/spdr-etf-historical-distributions.xlsx) to original EODHD captures. Ex-dates and payable dates matched in 14 of 14 reviewed June cases. Cash amounts differed by at most $0.0005 per share. Replacing the amounts in a diagnostic calculation resolved zero discrepancies. The remaining 51 cases lack independent cash comparisons. No original history or adjustment policy changed.

## Stock and ETF discrepancy review

Use the schema 2 venue and action reports from the [follow-up checks](ARCHIVE_BACKTESTS.md#follow-up-evidence-checks). Retain each original digest separately. The archive checkpoint must match both reports. Supply the venue report, adjustment report and a new private output path.

```sh
.venv/bin/python -IB -m quantlab.stock_evidence_review "$VENUES" "$VENUE_SHA256" --out "$PRIVATE_OUTPUT"
.venv/bin/python -IB -m quantlab.shared_adjustment_review "$ADJUSTMENTS" "$ADJUSTMENT_SHA256"
```

The stock command requires exact US identities, three clean captures and complete price sessions. It compares raw close, cash and split terms against adjusted returns and cumulative wealth. It also checks payable dates after the opening anchor. The ETF command tests the blocked comparison set, including observations outside the disputed dates. Add `--details` to inspect individual ETF cases privately.

### What the 2021–2025 sample supports

With warm-up, 563 of 598 stocks fit at least one existing adjustment convention. Of the 35 that failed, 16 had daily mismatches, eight had mixed or cumulative failures, and 11 had simultaneous distributions and splits with unresolved share basis. Twenty-three stocks need payment review for 27 undated payments and eight payable dates before the ex-date. A further 99 payments have dates beyond the window. Carry documented entitlements forward without assuming spendable cash.

All 598 had positive observations after the test window. This is a retrospective check only. The 13 inactive directory entries need exit timing and proceeds evidence. Of the 563 numerical matches, 539 had no additional payment or exit review flag. All 598 still lack verified dated identity and membership in this screen. The complete-history filter also excludes early exits and late entrants. Never rank the survivors as if they had been known in advance.

### Why the diagnostic cannot replace the existing calculation

The blocked ETF sample had 125 discrepancies on 29 shared dates. The four June clusters accounted for 65, all with cash distributions. For a distribution following a weekday market closure, the diagnostic divides the raw price ratio by one minus cash divided by the current close. Otherwise it uses the previous split-adjusted close as the cash denominator. A weekend alone does not trigger the change. It evaluates one rule over the whole history at the existing daily and cumulative one-basis-point limits.

This hypothesis was developed after inspecting the ETF data. It fit 132 of 155 comparable blocked ETF histories. The remaining share-basis case could not be evaluated. On the separate stock sample, 434 histories fit both the existing checks and the diagnostic, six fit only the diagnostic, 129 fit only the existing checks and 17 fit neither. Eleven ambiguous events and one nonpositive current cash basis were excluded. The comparison shares the same provider and time period. It provides no independent evidence of the provider's method. Keep the current gates and obtain original distribution terms and independent raw and adjusted closes before changing any result.

## Reproduce the inventory

Run `.venv/bin/python -IB -m quantlab.stock_coverage` from a clean research checkout. The audit checks the local Historian and matching quality receipt lineage before reading prices. On macOS it works from a private clone so the scheduled writer can continue. The report is aggregate only and cannot authorize a backtest.

At the December 13 directory vintage with 304,038 responses, the US Common Stock directory had 17,524 active and 33,458 delisted listings. All active and 33,356 delisted listings had all three response types. An empty response still counts as a response. The other 102 delisted listings lacked all three. Missing or shared ISINs affected 6,642 active and 26,387 delisted listings.

| Period | Active observed | Delisted observed | Active preliminary | Delisted preliminary |
|---|---:|---:|---:|---:|
| 2025 | 15,288 | 4,635 | 3,770 | 213 |
| 2021–2025 | 16,264 | 16,396 | 2,751 | 126 |
| 2016–2025 | 16,290 | 24,655 | 2,012 | 81 |
| 2011–2025 | 16,294 | 26,585 | 1,545 | 57 |

Observed listings have a unique address and at least one expected US session in the requested period with positive raw close, adjusted close and volume. Preliminary counts additionally require exact sessions including the ETF engine’s warm-up, one receipt per endpoint, a unique nonempty ISIN, USD and supported venue. Neither count proves tradability. Delisted is a directory label at the snapshot date. A listing may have exited after the period. A partial history can reflect a genuine listing or exit. Never use the preliminary list as the historical universe.

## Reproduce the synthetic portfolio

Run `.venv/bin/python -IB -m unittest discover -s tests -p 'test_stock*.py'`. The end-to-end fixture in [test_stock_portfolio.py](tests/test_stock_portfolio.py) demonstrates these contracts.

1. Supply a scoped, complete primary listing history to `stock_master`. Give each security and listing a stable ID and a source. Store an inclusive start, exclusive end and the first close at which a record was known. A ticker change can keep the same security. Ticker reuse cannot transfer shares.
2. Give `stock_universe.select` explicit membership events and raw USD bars with their availability dates. At each decision close it resolves ticker history and screens trailing mean daily dollar volume over 1–252 sessions. Missing membership blocks a decision. Missing liquidity observations exclude that member.
3. Supply every session’s actions, including explicit empty lists. `stock_actions` applies documented terms to opening shares before the close. Dividends use pre-split shares. The ledger records documented cash claims at face value, including those due after the final observation. It releases them once at the first simulated close on or after the documented cash availability date. A sale or delisting preserves prior claims. Pending amounts enter wealth and the turnover denominator but never fund trades. A missing terminal payment cannot be treated as zero. Missing or premature availability dates, unresolved chains and unsupported terms block this version. Stock consideration still requires immediate delivery.
4. `stock_portfolio.simulate_fixture` fills equal weights at the next close. It cancels retired targets and divides the allocation among remaining targets. An empty target returns to cash. The fee is charged on gross traded dollars. The ledger retains decisions, signed dollar orders, shares, actions, cash, fees, turnover and net wealth. It assumes fractional shares, no taxes, no market impact and no interest.

## Historical release remains blocked

The current directory does not provide authenticated membership histories or terminal proceeds. The synthetic interface trusts the caller to supply a complete scoped event record. It cannot detect an event omitted from an asserted empty day. The next pilot needs independently sourced dated changes, evidence of actual cash availability and reconciliation of raw bars and corporate actions. Include a ticker reuse, acquisition and documented loss in the pilot. Require independent account reconciliation and encrypted replay before publishing results.

## Evidence review at 304,038 responses

The US archive has one active directory, one inactive directory and 99,290 receipts each for prices, distributions and splits. These cannot establish historical index membership or exit proceeds. Of 572,219 distribution rows on unique common-stock codes, 523,297 have a payable date later than the ex-date. Another 44,079 lack a parseable payable date and 1,767 show an earlier date. Investigate special distributions separately. Never impute a settlement from the last price, or use a vendor date as proof of broker credit.

**Twitter example.** The archive ends TWTR prices on October 27, 2022. The [SEC merger filing](https://www.sec.gov/Archives/edgar/data/1418091/000119312522272772/d411753d8k.htm) reports a $54.20 cash entitlement per qualifying share on completion. The [S&P announcement](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20221027-1457121/1457121_5twtr-4xpo.pdf) replaces Twitter with Arch Capital before the November 1 open. Neither event establishes when an account could spend the proceeds. Keep the case blocked and store the first known timestamp separately from the effective date.

**Pilot evidence.** [EODHD historical constituents](https://eodhd.com/financial-apis-blog/reworked-sp-500-historical-constituents) provide candidate membership intervals. Check plan access, boundary conventions, re-entry and announcement times against dated notices. The [delisted directory](https://eodhd.com/financial-apis/delisted-stock-companies-data-2) identifies inactive tickers. Link security changes using verified issue-level records. [CRSP’s data guide](https://www.crsp.org/wp-content/uploads/2023/08/CRSP10-User-Guide.pdf) distinguishes delisting values and payment dates. Values can represent quotes, so verify their nature before booking cash.

**Independent ledger.** The exact-fraction test in [test_stock_settlement.py](tests/test_stock_settlement.py) uses algebraic purchase and sale amounts, independently of the engine’s iterative fee calculation. It covers five fee rates, an unpaid dividend after sale, a later delisting, non-session dates, and an outstanding final claim.

### Laptop comparison

Double-click **Compare Stocks.command** in this checkout with the project virtual environment installed. For text output and a private standalone HTML report without opening a browser, use:

```sh
.venv/bin/python -IB -m quantlab.laptop_compare
.venv/bin/python -IB -m quantlab.laptop_compare --replay RECEIPT
```

The first run checks the local EODHD archive and pins the exact eight-symbol panel. Subsequent runs check that panel's SHA-256 and rerun the engine without the large archive or network. Use `--rebuild` to recheck the original source. A changed panel requires review. Use the same clean revision and environment for replay.

The default compares equal weighting of all seven stocks with three trailing 63-session total-return leaders. Both reset every 21 sessions at 5 bp per side. SPY is a buy-and-hold reference on identical dates. Use the custom comparison options above to change the experiment. Raw data, receipts and reports stay under `~/.quantlab/history/exploration-p17/laptop-comparisons`. The report shows cumulative net returns and maximum peak-to-trough drawdowns. This sample was previously explored.
