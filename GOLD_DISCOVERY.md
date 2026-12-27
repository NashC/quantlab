# Gold discovery signals

Use the frozen breadth panels from Worker 3 revision 47c295a. Build a new private
directory outside Git. Both jobs run in parallel and read historical files only.
The manifest is written after both complete. The explorer contains private data.

```sh
python -m quantlab.gold_discovery "$FROZEN_HISTORY" "$NEW_OUTPUT"
python -m quantlab.gold_explorer "$NEW_OUTPUT"
node tests/browser/gold_explorer.cjs "$NEW_OUTPUT/Gold.html"
```

Open Gold.html in Chrome. Select a market, month, instrument type and currency.
The first trading day is the modeled fill. All ranks use earlier sessions.
An exact US ticker search also explains Silver exclusions. CSV includes the
full snapshot identifier. Import tickers and ISINs as text to preserve zeros.

## G1 · Review queue

The US rebuild checks 252 returns, trailing 63 and 252 session turnover
availability, and prices against the frozen grades. Identity evidence and peer
matches come from the source panels. The queue links a receipt and exception
session to every affected Silver fill. Priority goes to historical stock
member-months with one daily exception and no peer or liquidity blocker.
A status 10 return needs convention review. The Cash5 flag denotes a
sensitivity test and never authorizes a promotion.

- review.csv ranks 32,701 receipt-date exceptions. Only the single_blocker
  column can be summed as distinct one-defect listing-months. The 35,957
  member_single months are a subset of 91,184 single_blocker months.
- silver.parquet contains 213,630 Silver windows. Join blockers.parquet and
  peers.parquet separately on id and k. A window may have several daily
  defects and several peers. The 43,555 peer windows include 32,848
  with exact returns. A match flags similar prices and requires identity review.
- grades.csv includes aggregate Bronze exclusions. No Silver, Bronze or
  experimental calendar observation is promoted by the build.

## G4 · Backtest input

```python
from pathlib import Path
from quantlab.gold_discovery import ranked_signals

ranks = ranked_signals(Path(output), "US", "ETF", "USD",
                       "2011-01-01", "2020-12-31", metric="momentum_126")
targets = ranks.loc[ranks.position_rank <= 10]
```

The reader verifies the hash and limits each ranking to one market and
currency. It excludes cash review flags by default. Set unique=True to
require a single identified listing worldwide in that month. Use members=True
for the historical US stock screen. Check monthly depth and missing dates
before running a strategy. No rows means no available signal. Use market,
receipt id and fill for joins. Never join on ticker alone.

The 27 panels yield 421,616 Gold listing-months in 25 markets. The 404,788
identified security-months deduplicate by ISIN and month and exclude 7,948
unkeyed rows. The current Paris panel includes the removals. All 4,308 fresh
rows and all 14 exclusions are checked. The 1,664 incremental calendar
candidates remain outside the catalog. Cash flags cover 2,006 listing-months.
All counts describe overlapping monthly signals through 2020.

The reader supplies candidates to a backtest. Recheck trade eligibility,
local price units, stale marks, exits and terminal proceeds in the execution
engine. The cross-market sample includes delisted-only segments, retrospective
directory labels and proxy calendars. No implication of representative
membership or fully verified total returns is intended.

## Gold in the Comparison Lab

Build once from the same frozen history and private signal package. Keep the
execution folder outside Git. The local launcher opens the Gold panel.

```sh
python -m quantlab.gold_execution "$FROZEN_HISTORY" "$NEW_OUTPUT" "$NEW_EXECUTION"
python -m quantlab.etf_lab --gold-folder "$NEW_EXECUTION"
```

The Lab can also read an execution package in its private root under
`gold-execution`. The browser supplies settings only. Both comparison arms
use the same venue, quote currency, calendar, dated eligibility and charges.
A basket is an optional filter on that eligibility. The equal-weight control
holds all eligible listings regardless of the ranked rule's position count.
Quarterly decisions occur in January, April, July and October.

At each decision the prior close determines ranks. A purchase requires an
exact unrecovered return with a positive traded close and volume at the fill.
The account earns returns only from the next session. A position that leaves
Gold still needs traded marks until its actual sale. No substitution, automatic
last-quote sale or free stale carry is permitted. An incomplete arm blocks the
performance comparison. The retrospective last observation only diagnoses
history endings. It cannot by itself prove a delisting.

Strict mode blocks missing proceeds. The optional US stock scenario uses
estimated cash-only rows from the frozen breadth-v4 payment evidence, matched
by receipt, ticker, terminal close, amount and date. The first missing session
must immediately follow the last raw trade and be on or after effectiveness.
The payout replaces the old holding once. Cash stays at par until a scheduled
rebalance, without a sale fee. This approximation does not establish the date
of payment. Mixed packages, unknown proceeds and unmatched history endings
remain blocked. The account is marked at the end without a final sale.

Save Gold result JSON after a complete run. The Lab reruns the settings
against the same snapshot, checks the order and return inputs, and compares
the account paths before displaying results. Checksums use the Lab's existing
ten-decimal normalization. Run the integration check against a local Lab with
the v3 signal package using `node tests/browser/gold_lab.cjs "$LAB_URL"`
without the URL fragment.

## Readiness and evidence

Build into a new private report folder. Run the first three jobs in parallel
from the frozen discovery and execution packages, then render the dashboard.

```sh
python -m quantlab.gold_scan "$NEW_EXECUTION" "$REPORTS"
python -m quantlab.gold_exits "$NEW_EXECUTION" "$REPORTS"
python -m quantlab.gold_cash_review "$FROZEN_HISTORY" "$NEW_OUTPUT" "$REPORTS"
python -m quantlab.gold_readiness "$REPORTS"
python -m quantlab.etf_lab --gold-folder "$NEW_EXECUTION" --gold-readiness "$REPORTS/trials.csv"
```

Readiness.html filters single-year, three-position, equal-weight trials using
63-session momentum, reversal and low volatility. Each market, asset and
currency is scanned from its first through last year of coverage, including
incomplete years. The Lab offers settings where at least two rules completed
on identical dates. These are retrospective feasibility filters, with possible
selection bias. The Lab recalculates orders, daily wealth and costs.

Reversal ranks lower trailing returns first. Equal weighting, inverse volatility
and risk parity use the eligible basket without momentum selection. Risk rules
require at most 50 eligible names and positive sample variance using 63 sessions
before each fill. Risk parity uses 10% shrinkage toward diagonal covariance.
The older execution package remains available for replay. Version two adds
estimated cash terms from the earlier breadth-v2 terminal register, requiring
matching issuer IDs, single cash consideration and matching final quotes.
No estimate is applied in strict mode.

The US evidence queue compares adjusted gross returns with both
(close + cash) / prior and close / (prior - cash). These may share vendor
errors. A convention match alone cannot resolve an issuer amount or authorize
a Gold upgrade.

## Offline cash convention sensitivity

Use private, frozen inputs and a separate output directory. All dates end by
2020-12-31. Run from the checkout with the same environment as the strict scan.

```sh
python -m quantlab.gold_issuer_check "$ISSUER_DIRECTORY" "$REPORTS/cash_review.csv" "$REVIEW" "$NEW_EXECUTION" "$FROZEN_HISTORY"
python -m quantlab.gold_mark_audit "$FROZEN_HISTORY" "$NEW_EXECUTION" "$REPORTS/trials.csv" "$REVIEW"
python -c 'from pathlib import Path; import sys; from quantlab.gold_scan import scan; scan(Path(sys.argv[1]), Path(sys.argv[2]), sensitivity=True)' "$NEW_EXECUTION" "$REVIEW"
```

- issuer_checks.csv compares the US Silver queue and eligible US ETF cash
  records against the available State Street and five iShares workbooks.
  Nonempty months identifies the Silver queue. An amount match allows half
  a unit in the fifth decimal place. Absence of coverage remains unverified.
- mark_audit.csv counts first blockers. A single trial can encounter further
  blockers after a first mark is reconstructed.
- cash_sensitivity.csv uses the same Gold ranks and strict entry requirements.
  Only held returns, including sales, can use the alternative. It assumes
  reinvestment on ex-date, without settlement delay or taxes. Terminal
  estimates are disabled. The separate fingerprint prevents loading these
  rows as strict presets.
- evidence_priority.csv ranks unverified events by completed sensitivity
  trials requiring just that one alternative mark. Total trial counts
  overlap across events. Check historic units, share basis, entitlement and
  payment terms before treating any amount as confirmed.

The [GBTC filing](https://www.sec.gov/Archives/edgar/data/1588489/000119312519326175/d845671dex991.htm)
describes a distribution of Bitcoin Gold rights to holders of record on
December 4, 2017. That event is excluded from the cash model. The sensitivity
does not authorize any grade change or demonstrate historical tradability.

## Reviewed cash comparisons

The opt-in supplement pins the execution release, the offline sensitivity
file and the reviewed event list. A different release needs a new review.
The default remains strict. Rebuild with the untouched files from the offline
cash scan and a separate private output folder.

```sh
python -m quantlab.gold_gap_review "$FROZEN_HISTORY" "$NEW_EXECUTION" "$REPORTS/trials.csv" "$RECOVERY"
python -c 'from pathlib import Path; import sys; from quantlab.gold_scan import scan; scan(Path(sys.argv[1]),Path(sys.argv[2]),review=Path(sys.argv[3]))' "$NEW_EXECUTION" "$RECOVERY" "$REVIEW"
python -m quantlab.etf_lab --gold-folder "$NEW_EXECUTION" --gold-readiness "$RECOVERY/reviewed_trials.csv" --gold-reviewed "$REVIEW"
```

Only the listed issuer-supported ex-dates in gold_reviewed.py can supplement
held returns. The formula assumes gross cash reinvestment at the ex-date
close, including the cash option for DSM. Payment timing, taxes and stock
elections are outside this model. The Oslo review pairs the announced date
with the subsequent annual report. Ordina's 2019 minutes contain an
inconsistent payment year, which is unused. The sources appear beside each
applied event in the Lab. No signal grades, fills or estimated exit terms
change. The reviewed snapshot is distinct even when no cash is used.

price_review.csv groups repeated first blockers by listing and day. Hits
count trials. Trading lines count positive volume observations in that
market panel on the same date. Adjacent prices are diagnostic only.
A matching canonical close lacks volume proof and may share upstream
data. No replacement trade is inferred.

## Independent source pilot

Run gold_gap_review first. The following commands use its output directory
and the offline sensitivity evidence queue. The document reader uses optional
pypdf (tested with 6.21.4). The commands default to offline mode. Add
`--fetch` to request missing public files with curl. Existing files remain
untouched. No EODHD credential or scheduled collector is involved.

```sh
python -m quantlab.gold_price_sources "$RECOVERY" "$NEW_EXECUTION"
python -m quantlab.gold_documents "$RECOVERY" --queue "$REVIEW/evidence_priority.csv"
```

source_checks.csv compares a bounded Korean sample from Naver and one
Brazilian listing from [B3](https://www.b3.com.br/en_us/market-data-and-indices/data-services/market-data/historical-data/equities/historical-quote-data/).
The B3 reader selects regular-market quotes by ISIN, ticker and quotation
factor. Naver may use different adjustments. Positive volume and agreement
on adjacent closes are screening conditions only. Check historical identity,
price basis, corporate actions and both affected return intervals before use.

documents.csv records checks of a fixed set of issuer and exchange PDFs.
linked_evidence.csv joins those findings to the trial queues. The timestamp
is the check time, not the original publication or retrieval time. A matching
document hash and text confirm only that the expected evidence is present.
Unfamiliar bytes require review. An exchange closure requires rebuilding
the affected calendar and signals. Neither reader writes to the execution
package, changes grades or issues new trading permissions.

## Requalification sandbox

The expanded price screen includes the frozen KOSPI and KOSDAQ queues.
Use a separate private report directory with the original price_review.csv.
The optional fetch stops on request failure. Source candidates are never
added to the engine automatically.

```sh
python -m quantlab.gold_price_sources "$RECOVERY" "$NEW_EXECUTION" --expand-korea
python -m quantlab.gold_requalify "$FROZEN_HISTORY" "$NEW_EXECUTION" "$RECOVERY" "$REPORTS/trials.csv" "$RECOVERY/pse"
```

For the second command supply the pinned exchange files in RECOVERY.
Use PSE.pdf from the document pilot, PSE-March.pdf from the
[exchange quarterly report](https://documents.pse.com.ph/wp-content/uploads/sites/4/2021/02/Quarterly-Report-2Q2020.pdf#page=98)
and PSE-November.pdf from the [November notice](https://documents.pse.com.ph/CircularOPSPDF/CN-2020-0096.pdf).

The isolated Philippine 2020 replay checks the original signals and first
blockers before removing four closed sessions. It excludes listings with
bars on those dates and bridges only adjacent traded closes without actions
or adjustment conflicts. It recomputes 252-session eligibility and peer
exclusions, reranks on 63 sessions and records outcomes for common stocks
and ETFs. The experimental packets are inputs for numerical checks only.
The calendar and trial files do not replace the strict or reviewed packages.

## Calendar checks and supplemental return trials

Use the verified PSE replay folder for the optional standalone Lab view.
The Lab checks the frozen release and exact replay bytes before offering
gross and net returns. No same-period benchmark completed. The normal
strict and reviewed catalogs stay separate from this replay.

```sh
python -m quantlab.gold_calendar_screen "$FROZEN_HISTORY" "$NEW_EXECUTION" "$RECOVERY"
python -m quantlab.gold_supplements "$FROZEN_HISTORY" "$NEW_EXECUTION" "$RECOVERY" "$REPORTS/trials.csv"
python -m quantlab.etf_lab --gold-folder "$NEW_EXECUTION" --gold-recovery "$RECOVERY/pse"
```

The calendar screen looks for sessions with at most 5% of the surrounding
median traded lines, requiring a median of at least ten. It cannot detect
an omitted trading session. Sparse calendars and provider outages require
separate investigation. The [Bucharest announcement](https://m.bvb.ro/info/Anunturi/Announcement%20Trading%20sessions%20schedule_December_24%20and%2031_13112020.pdf)
supports the two December 2020 flags. No Romanian or Thai calendars are changed.

The Korean replay needs the expanded checks and original cached windows,
plus 123310-2017-09-22.txt and 145670-2017-09-22.txt from the same Naver
request format. It validates both sides of each missing or untraded close
against the frozen release, checks action overlap and restricts supplements
to holding returns. Naver symbols do not independently establish historical
share-class identity. The output therefore remains exploratory. changes.csv
compares first blockers with the pinned original trial list. The first
2015 ETF conflict remains unresolved. On 27 November 2017, 250780 has
a matching close but a sequence gap that requires raw receipt review.

## Exchange calendar recovery and provider discontinuities

These reports use only the frozen discovery panels. Keep each run separate
from the reviewed Lab packages.

```sh
python -m quantlab.gold_discontinuities "$FROZEN_HISTORY" "$NEW_EXECUTION" "$OUT"
python -m quantlab.gold_exchange_days "$NEW_EXECUTION" "$OUT/schedules"
python -m quantlab.gold_insert_replay "$FROZEN_HISTORY" "$NEW_EXECUTION" "$REPORTS/trials.csv" "$OUT/documented"
```

The first report distinguishes missing observations between two traded
sessions, zero volume and sequence breaks between adjacent calendar rows.
It retains dates with at least two instances of a category. Common dates
can reflect holidays, halts or reporting gaps. Counts alone cannot identify
the cause.

The schedule report records evidence for 2011–2020 by venue and year.
Annual Euronext notices are linked in venue_years.csv. Early closes count
as sessions. The 2015 Euronext schedule remains unverified. For partial
corrections, all other dates retain the original calendar assumptions.

- Bangkok uses the [2015 special holiday notice](https://publish.sec.or.th/nrs/6451se.pdf),
  [April 2020 trading announcement](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=2020033663&symbol=S11),
  [July notice](https://www.sec.or.th/EN/Pages/News_Detail.aspx?SECID=8238) and
  [September notice](https://www.sec.or.th/EN/Pages/News_Detail.aspx?SECID=8388).
  Recover the missing April session data before recalculating signals.
- Bucharest uses the [2015 notice](https://m.bvb.ro/info/Anunturi/announcement_BVB%20trading%20days%20for%20December_08122015.pdf)
  and the 2020 notice above. Philippine corrections use the three pinned
  reports from the earlier calendar replay.

The insert replay consumes the frozen flat, zero-volume insert inventory
and checks its hashes, trading endpoints, action exclusions and both price
series. Only inserts on independently documented closed dates enter this
scenario. All other intervals stay on hold. Returns are measured across
real closes. No synthetic trades, eligibility changes or fills are
introduced. The comparison holds the original Gold rankings fixed and is
separate from any replay that rebuilds the signal universe.

### Endpoint follow-up replay

Use a fresh private directory with the pinned review-verified/evidence.json. Run
gold_endpoint_accounts with the original five frozen inputs, output us-v2.json
in this directory and add --include-us. Run gold_review_resolution on the
directory. Supply its resolved.json to the Lab with --endpoint-report. Earlier
resolved reports require a rebuild because the US action view shadowed Xetra.
The original screened.json remains available for the unmodified baseline.

The corrected replay has 61 screened, 74 under review and 359 blocked. Eight
Xetra plans changed reasons or flags. All valuation paths stayed identical.
The 43 Korean two-session files must match as a set for offline replay.
Sixteen matched both closes, 23 matched returns within ten basis points only
and four had invalid daily high/low ranges. No observation grants eligibility.

### Market repair pilot

Run the following modules with private frozen paths. Keep generated data outside the checkout.

- `gold_b3_paths ROOT HISTORY DECADE_JSON OUTPUT` checks contiguous interior gaps. Entry, rebalance and ended observations remain protected. A candidate means every gap in one listing-month is bridged. It does not imply a complete comparison.
- `gold_cash_conventions ROOT HISTORY RESOLVED_JSON EVENTS_CSV SAVED_PARQUET OUTPUT` requires disjoint and exhaustive daily coverage by strict and archived returns. It checks the two adjacent raw closes for each distribution. The 1 bp residual threshold measures arithmetic agreement only.
- `gold_eligibility_queue ROOT OUTPUT` counts each eligible listing-month by its first failure. Korean request targets retain every relevant role, including both entry and boundary when a date is shared. Deduplicate by listing and session for gap counts and by feed and day for request counts. No network calls are made.
- `tests/browser/verify_repair_pilot.py ROOT HISTORY WIDE SAVED_PARQUET` independently rebuilds the counts and checks bridge returns and dividend conventions. WIDE contains decade.json, chains.json, conventions.json and eligibility.json.

The discovery cutoff is 2020-12-31. No pilot modifies strict eligibility or authorizes trades.

### Gold and Silver in the Comparison Lab

Start an isolated Lab with the frozen execution directory and private dividend pilot.

```sh
PYTHONPATH=src .venv/bin/python -m quantlab.etf_lab \
  --gold-folder "$ROOT" --silver-folder "$WIDE" --lab-root "$PRIVATE_LAB"
```

Use execution-v2 for ROOT and the market-wide directory for WIDE. The Lab verifies execution.json, the selected market tape, gold.parquet, WIDE/dividend-paths.json and WIDE/../../cash-reconciliation/sensitivity.parquet. Keep those files private. The Silver option requires the original Gold package without other overlays. Missing or changed evidence disables Silver. No network access or live database is required.

Open the backtesting panel and select **Load Silver example · US ETFs 2019** or **Load Silver example · Toronto 2013**. Run the comparison, expand Dividend evidence, save the JSON and select **Run matching Gold control**. Replay the downloaded file in the same workspace after restart. Receipts bind the tier, plan, source release, cash events and both accounts. Old strict receipts retain their original format. Without the optional persistent workspace, use JSON to keep results after closing the page.

Silver selects the unique-line filter and disables estimated exits. The matching control retains those settings. Changing between supported markets preserves the tier. Unsupported markets reset to Gold with a visible notice. The ranking and risk model always see strict inputs. Only missing interior observations in supported paths can use gross cash on the ex-date. Both legs require strict entry, rebalance and terminal prices. Distribution support does not certify listing history, independent issuer evidence or formal study eligibility.

Run `tests/browser/verify_silver.py ROOT WIDE` with PYTHONPATH=src to check the 328-pair grid. Run `node tests/browser/gold_silver.cjs LAB_URL` with Playwright and Chrome for desktop and narrow-screen replay. The server timings exclude rendering and are measured after the strict control queried the tape.

### Fixed benchmarks and exploratory exchange marks

Choose Fixed equal-weight benchmark in Gold comparison. Enter one ticker for a single passive holding or up to 50 distinct names for equal weights. The strategy basket is separate. Both sides use the same market, asset class, currency, dated filters, costs and rebalance schedule. Every benchmark ticker must resolve uniquely and qualify on every scheduled date. Missing names block the run.

When the private Silver directory also contains the pinned chains.json, Brazil is available for BRL exploration. Only verified interior chains between observed prices are considered. The following strict return must agree, and a rejected chain excludes its entire candidate month. This adds 20 possible holding marks. The 20 fixed Brazilian requests did not gain a complete pair. Keep this pilot separate from the US and Toronto completion scorecard.

Run `python -m quantlab.silver_blockers ROOT WIDE HISTORY OUTPUT` against the private frozen inputs. The report preserves each missing observation on both sides, including failures beyond the first one. Each cause is counted once per affected pair. Among 227 blocked pairs, 137 require execution, exit or eligibility evidence. The remaining 90 have interior issues only. Removing all interior problems would give an upper bound of 191 complete pairs out of 328. No such assumptions are applied to performance.

### US and Toronto holding intervals · offline pilot

Run `python -m quantlab.silver_blockers ROOT WIDE HISTORY WIDE/review-72.json` once
with the frozen release. Use `python -m quantlab.silver_intervals ROOT WIDE HISTORY OUT.json`
to reproduce the experiment. HISTORY must include the original canonical-v3 action
and feed files and the frozen breadth directories. Both commands require new output files.

The fixed 328 comparisons include 70 Gold and 31 additional Silver completions.
Only 55 of the 227 blocked pairs have exclusively missing or zero-volume holding
observations and associated successor failures. Require unchanged raw and adjusted
zero-volume prices or an entirely absent run, a positive-volume resumed trade
and a matching strict next return. Reject intervening actions including off-session
events. The observed price ratio spans the whole gap. Never allocate it across days.

The pilot adds 11 flat-only, 12 missing-only and 9 mixed-route comparisons
(25 Toronto, 7 US). These are interval sensitivities only. No daily volatility,
daily drawdown, new trading permissions or changes to either Lab tier.

### Comparison Lab interval preview

Use `interval-review.json` as the interval output name inside the Silver folder.
The Lab checks its exact digest and release before offering the 32 fixed configurations.
Recalculate costs at 0–100 whole basis points per side. The controls are independent
of the Gold and Silver forms. The pinned comparison uses 5 bp and includes the first
purchase without a final liquidation. Only interval results are available.

An optional fifth output argument to the interval command records every failed
interval in both accounts. A separate `--compound` run with output `compound73.json`
checks repeated zero-volume and resumed-trade sequences within a single hold.
It adds six Toronto candidates sharing one sequence. Thirteen comparisons have
changing zero-volume marks and four have actions. Keep compound output outside
the preview. Run `tests/browser/verify_intervals.py ROOT WIDE [--compound]`
with the frozen raw inputs at WIDE/pilot-inputs for the independent account check.

Run `python -m quantlab.gold_dividend_paths ROOT HISTORY WIDE OUT --international`
to inspect the other 23 venues. Of 709 cash-only monthly paths, 537 have archive
support, 20 have issuer support and 152 lack an approved overlay. A supported
monthly path does not establish annual portfolio eligibility.

### International Silver portfolio coverage

With frozen execution-v2 and the matching Silver package, use
`python -m quantlab.gold_dividend_paths ROOT HISTORY WIDE WIDE/dividend-expansion73.json --international`
then `python -m quantlab.silver_world ROOT WIDE WIDE/world74.json`.
The Lab checks the release before offering the international examples.
Select an example and run Silver, then run the matching Gold control.
Brazilian dividend-only runs are separate from the existing B3 exchange replay.

The fixed 2011–2020 discovery grid uses each venue's available yearly choices.
Both portfolios rank the same eligible universe in local currency, selecting
1, 3, 5 or 10 positions by 63-session momentum versus low volatility, rebalanced
monthly or quarterly at 5 bp per side. No estimated exits or membership filter.
All entries, sales and final valuations require strict closes.

Across 23 venues the 557 supported monthly paths contain 562 distinct payments.
366 of 3,624 pairs complete under Gold. Silver adds 146 across 16 venues (80
stock and 66 ETF configurations), leaving 3,112 blocked. Only 93 distinct
payments appear in newly complete pairs. Counts measure configuration coverage,
not independent investment opportunities or future performance. No Gold upgrades.

Run tests/browser/verify_international.py with ROOT WIDE to check cash arithmetic.
Run tests/browser/verify_world_grid.py and tests/browser/verify_silver.py with
ROOT WIDE WIDE/world74.json to verify both legs and new daily account paths.

### International blocker queue and listing sensitivity

Run `python -m quantlab.world_blockers ROOT WIDE HISTORY WIDE/coverage77.json`
against the pinned international bar files. The Lab and coverage dashboard
display aggregate counts when this frozen report is present. The diagnostic
uses no live archive or issuer files. Every strict price must match a raw
listing, session and close. Each comparison must match both reference accounts.

Of 3,112 blocked configurations, 2,285 include underfilled selections,
execution, rebalance or lifecycle issues. Of the remaining 827, 234 require
missing observations and successors alone, 152 need volume sequences alone,
112 require both and 51 require cash review alone. A queue row groups both
legs and all holding intervals. Listing sessions are distinct within a row.
Counts are upper bounds assuming every required observation is resolved.
Status 3 is grouped with missing observations and status 2 with volume review.

Monthly ISIN counts reconcile to the full archive before applying any filter.
Within-venue, single-currency uniqueness would admit 5,794 additional listing
months. Reranking and rechecking every new holding gains 30 pairs and loses 20.
The trial does not establish historical identity or promote data. Keep the
global protection for all standard portfolios.

### Four international interval cohorts

Run `python -m quantlab.market_intervals ROOT WIDE HISTORY WIDE/market-intervals.json`.
Inputs include the 23 frozen venue bar sets plus all 24 non-US action histories.
Keep the report separate from daily Gold and Silver. In the Lab, open
International intervals to recalculate costs on the 48 fixed comparisons.

| Venue | Required evidence | Tested | Interval completions |
|---|---|---:|---:|
| SW | Missing sessions and subsequent trade | 45 | 29 |
| XETRA | Missing and zero-volume sequences | 42 | 5 |
| LSE | Zero-volume sequences | 38 | 0 |
| KO | Zero-volume sequences | 32 | 14 |

Counts are paired configurations with unchanged selection and trading boundaries.
All 38 London pairs have changing zero-volume prices. Three Swiss cash events
affect the 16 remaining Swiss pairs. Neither condition is waived. No daily return
or risk metric is inferred inside an interval. Verify the frozen report with
`tests/browser/verify_intervals.py ROOT WIDE --international` using the pinned
HISTORY at WIDE/history77. The check rebuilds positions, prices, fees and turnover.

### International interval expansion and structural coverage

Use the same pinned ROOT, WIDE and HISTORY as the four-venue checks.
Generate the following reports in order, keeping all output private.

```sh
python -m quantlab.market_intervals "$ROOT" "$WIDE" "$HISTORY" "$WIDE/global83.json" --global
python -m quantlab.interval_evidence "$ROOT" "$WIDE" "$HISTORY" "$WIDE/evidence83.json"
python -m quantlab.structural_coverage "$ROOT" "$WIDE" "$WIDE/structural83.json"
```

Of 498 comparisons blocked solely by missing or volume sequences, 227
complete at interval frequency. These include the original 48. A separate
Swiss archive-cash sensitivity adds 16 distinct comparisons. Four use an
opening-anchor distribution, six a strict successor distribution and six
a distribution on the resumed trade. Only the last group credits cash inside
the interval. All three events still require independent issuer confirmation.
There are no Gold or Silver promotions.

Review of changing zero-volume marks found 44 distinct London intervals,
47 on Xetra and 11 in Korea, including one Korean adjustment discrepancy.
All remain blocked without traded prices. In the separate structural review,
1,672 pairs lack sufficient observed listings on a required date. Another
518 have full selections and fail entry, boundary or exit checks. Of the
remaining 95, seven still require identity or cash review and 88 meet the
local-line count. Only 17 of those 88 complete after reranking. Global
uniqueness remains the default. These simulations cannot be added together.

Use the independent interval verifier with --global and --swiss. For both
modes the frozen HISTORY directory is WIDE/history77.
