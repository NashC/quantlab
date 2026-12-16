# QuantLab | What to buy and what to preserve

**Decision on 12 December 2026 · $0 now.** Archive the evidence you cannot recreate later. Most valuable here are the exact weekly inputs and the owner's dated decision. Buying today's history cannot recover either.

[Roadmap](ROADMAP.md) · [Risk and research choices](DESIGN.md) · [Validation and replay](PROTOCOL.md)

The [integrated roadmap](ROADMAP.md#current-handoff) assigns acquisition and research work. See [batch review and replay](WORLD_SCREEN.md#group-the-findings-and-replay-a-cleaned-dataset) and [data conventions](#research-findings) for the current technical references. The original collection plan follows below.

## Reference data

Use the [private reference tools](REFERENCE.md) for a named diagnostic question. Keep each vintage separate and preserve the source units and rights. [Alpaca Basic](ALPACA.md) remains deferred pending archive rights. The [Mac reference checks](REFERENCE.md#scheduled-checks-and-encrypted-recovery) automate the Treasury pair at no additional cost.

## Historical ETF qualification

For the ten-fund software track, use the [provider comparison](HISTORICAL_PROVIDERS.md) and [private snapshot procedure](HISTORY.md). The schedule below describes the original study. Keep archived decisions and future research separate.

## Collection schedule

| When | Preserve privately | Purpose and limit |
|---|---|---|
| Before opening returns | Dated prior, alternative action, economic mechanism, disconfirming evidence, thresholds, opportunity cost, previous trials and AI influence | Make a change of mind observable. Link to the registered family. |
| S1 once | Two grouped Marilux exports for 2007-01-03 through 2015-12-31. Clip BIL to 2007-07-02. If full-history originals already exist, use the [owner preparation command](README.md#if-you-already-have-full-history-downloads). Save original bytes and export settings. | Development only. Reject later rows in the evaluator. Retain unadjusted and adjusted series separately. |
| S2 once after freeze and quota reset | Both symbols again, 2015-01-02 through 2025-12-31. Retain the 2015 overlap, action checks and the exact evaluation receipt. | Score 2016–25 once. Structural checks may report failure reasons without exposing the later path. |
| Every eligible weekend in S3 | Both exports covering the trailing year through the final scheduled regular session. Preserve each distinct version, session calendar, retrieval receipt, validation result, changed rows, run ID and clock. | Rebuild daily returns inside one vintage. Sufficient history for 220 sessions subject to completeness. Weekly snapshots establish what the lab had by the cutoff. They cannot establish first publication on each trading day. |
| Before each deadline | Prior holding, SPY close, moving average, target even if unchanged, decision UTC, planned fill, freeze and input hashes, or an explicit miss | This is irreplaceable prospective evidence. Never reconstruct the target from later prices. |
| Next batch | Raw proxy fill, receipt time, previous holding's earned return, costs, actual exposure, passive controls, anomalies, pending marks and corrections | Append later evidence without editing prior records. A corrected simulation belongs in a separate view. |
| On an action, discrepancy or review | Issuer event link and as-of date, split ratio, distribution and applicable ex/pay dates, source and confidence. Record observed spread context when available and permitted. | Reconcile large factor jumps. A current quoted spread cannot recover past trading costs. No automated issuer scraping. |
| Weekly and quarterly | All-in owner time, data maintenance, disputes, decisions avoided, spend, backup hashes and quarterly restore results | End collection on closure after outstanding marks settle. Retain the approved archive and negative findings. |

Weekly manual collection means one visit with two grouped downloads. Check freshness, adjustment mode and update duration. Do not run an always-on service. If automated later, keep the same deadlines, retry limits and visible missing-week behavior. A stalled process must become visible at the next run.

The private ZIP or CSV exports and their receipts are the Sprint 1 source of record. Revisit a local SQL query layer when a registered question needs recurring joins across datasets or vintages. Keep the original exports and hashes for replay.

## Weekend feed and rights

[Marilux downloads](https://marilux.dev/en/data) list full daily history up to five tickers per download, three free downloads per account per day. Use both [SPY](https://marilux.dev/en/data/SPY/) and [BIL](https://marilux.dev/en/data/BIL/) in each, once unadjusted and once adjusted for splits and dividends. Select **Daily, Regular only, US Eastern** explicitly. The ticker links default to extended hours. One spare request can retry a failed export. Wait for a reset if both must be replaced.

The catalog starts 2003-09-10 for SPY and 2007-05-30 for BIL. [Terms §3](https://marilux.dev/en/terms) allow private research, backtesting and retention of downloads and derived work after ordinary closure. Breach can require deletion. Do not redistribute raw files. The download FAQ allows personal AI analysis. Lab policy still keeps all real files out of agent sessions.

**Verify at acquisition.** Do the two grouped settings each consume one free allowance after the [three-day API trial](https://marilux.dev/en/pricing)? Does the regular-session daily close exclude extended trading on short days? Do volume units match raw shares through BIL's split? Are both windows complete? If unresolved, quarantine, preserve the reason and use fixtures. No verified historical availability archive or correction deadline. No account, entitlement, file contents or checkout was tested during planning.

## When to change feeds

1. **Keep the primary** if complete and sustainable. Consider a fallback if coverage or rights fail, data handling exceeds 15 minutes on three occasions, or two preventable misses occur within six eligible weeks. Fix the actual cause first. Calendar mistakes do not warrant a subscription.
2. **Test automation at $0.** [EODHD Free](https://eodhd.com/help/plans) covers one trailing year of daily prices, splits and dividends. A batch uses six calls across `SPY.US` and `BIL.US` using [daily prices](https://eodhd.com/financial-apis/api-for-historical-data-and-volumes) and [two action endpoints](https://eodhd.com/financial-apis/api-splits-dividends). Free history can support a new prospective series. It cannot replace the long backfill.
3. **Check comparability.** Run a separate quality check over the available common year. Reconcile dates, session definitions, distributions, unit conversions and all common weekly targets after warm-up. Investigate return differences above 1 bp and every target disagreement. If the primary is unavailable, require issuer spot checks and a standalone data qualification. No silent substitution. A new feed requires its own snapshot, freeze and prospective start. Historical comparisons using the same period remain dependent.
4. **Buy only if needed.** Request one month of EODHD EOD Historical All-World only if missing historical coverage, older corrections or a decision-changing replication requires it. State which discrepancy the money could resolve. If the answer cannot change a decision, skip it. Verify spans and local total before payment. Cancel renewal immediately if approved. Revert to the free window afterward. Never repurchase solely to keep retained data.

**Watch volume units.** [EODHD methodology](https://eodhd.com/help/methodology) specifies raw OHLC, adjusted close and volume in post-split shares. To reconstruct as-traded volume, divide reported volume by the product of all subsequent new/old share ratios through retrieval. For a 1-for-2 reverse split, 100 reported shares represent 200 earlier shares. Raw $50 × 200 gives $10,000. Truncating actions at the price end date could halve measured turnover. Isolate later split metadata inside the owner importer, use it only to restore units and never expose later prices or events to signals. Reject unverifiable units. Corrections can reach back indefinitely. [Provider terms](https://eodhd.com/financial-apis/terms-conditions) warn that prices may be indicative.

## Total incremental cost

| Choice | Cash commitment | What it buys |
|---|---|---|
| Marilux files or EODHD Free qualification | $0 upfront, $0 monthly and $0 annually within allowances | Manual backfill or limited API validation respectively. No separate exchange charge shown for the selected downloads. |
| One approved deep backfill | [USD pricing](https://eodhd.com/pricing/) lists $19.99 once for a month, then $0 with renewal canceled | Deep API access and separate actions, no guarantee of historical vintages or complete records. |
| Continuing paid access, declined | $239.88 over twelve monthly payments or $199 prepaid annually | [Plans](https://eodhd.com/help/plans) include VAT and report no extra exchange or non-display charges. Confirm local currency and total. |
| Existing Mac, software, local storage, independent encrypted backup, interactive Codex | $0 incremental assuming available capacity and allowance. Electricity unmetered. No new hardware or cloud plan. | Verify backup availability. If absent, record recovery as unproven before release. [API billing is separate](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform). No credits assumed or paid inference allowed. |

EODHD requires [personal eligibility](https://eodhd.com/help/personal-use). Its [storage policy](https://eodhd.com/help/storage) permits private originals, encrypted backups and derived results after downgrade. Standard monthly payments are nonrefundable. [AI and automation guidance](https://eodhd.com/help/ai-tools) permits private use within the plan. Never share access, raw data or results. Recheck terms before any use for clients or outside capital. Use only personal accounts, devices and credentials.

## Data that should wait

- **One-company forecast, only after S5C approval.** Use [SEC submissions and XBRL](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) for discovery. Save the original filing accession, period, publication evidence, first retrieval, cited passage and amendment lineage where permitted. Keep management guidance and owner forecasts as separate dated records. A current aggregate cannot reconstruct a prior forecast. [EDGAR access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) specifies a declared user agent, a 10 requests/second ceiling and possible subsequent corrections. Prefer manual retrieval for a single company.
- **Cross-sectional equities.** Only reconsider a licensed history with dead securities, identifier changes, delisting proceeds, dated membership and as-published fundamentals once a registered question requires it. Require a sample demonstrating those fields, private retention rights and a separate budget first.
- **Do not collect by default.** Options, ticks, order books, full news archives, broad filings, analyst estimates or macro releases. A forecast against consensus would need legally retainable contemporaneous forecasts before the first comparison. Start only when a named question warrants the series.

## Archive and release design

Keep the existing SQLite archive, DuckDB projection and Python checks. Keep the batch report and versioned proposals private. The [screening guide](WORLD_SCREEN.md#first-batch-report) covers the checks and replay procedure.

| Stage | Responsibility | Boundary |
|---|---|---|
| 1 · Preserve | [Historian](HISTORIAN.md) stores original responses, request identity, receipt times and hashes. Reuse saved jobs within a vintage. | Store a later refresh as a new vintage. Identical bytes can share storage while each actual delivery retains its own receipt. Never infer a transfer time from a copy. |
| 2 · Normalize | [DuckDB](WORLD_DATABASE.md) decodes a fixed receipt prefix and screens affected addresses. Trace a row by vintage, receipt ID and source ordinal. | Keep raw and adjusted fields, rejected rows and duplicate observations distinguishable. Market and code identify a request. Research needs a dated instrument and venue match. |
| 3 · Evaluate | Read a verified checkpoint after the maintenance writer releases it. Emit a small JSON report and a review table with counts, examples and source references. | Defer on lock contention. Mark stale, partial or unverified reports explicitly. A failed report cannot publish a clean result or consume provider quota. [DuckDB concurrency](https://duckdb.org/docs/current/connect/concurrency) |
| 4 · Derive | Apply reviewed transformations to a separate view or export. Keep unknowns visible. Rebuild the affected scope when inputs change. | No mutation of originals or the verified projection. Reuse [action decisions](ACTION_CORRECTIONS.md) for eligible ETF snapshots. A new snapshot needs fresh validation. |
| 5 · Release | For formal studies, use the existing [study review](STUDY_REVIEW.md) for the exact fields, dates, evidence, assumptions and intended trades. | A screen or cleaned export grants no research approval. Keep prior releases replayable. |

**Handle revisions explicitly.** Record the economic date, provider publication time when supplied and actual UTC receipt time separately. Compare overlapping vintages on matched instruments and fields. Separate added and removed rows, changed raw observations, changed actions and historical adjusted-price recalculations. Recompute the full affected adjustment path when an action changes. [EODHD overwrites corrections and recalculates adjusted history](https://eodhd.com/help/methodology). A current download cannot establish earlier availability.

**Replacement rule.** Run inventory for the selected study before opening the export page. Compare CSV hashes across archived ZIPs and recover transfer evidence from the original delivery where possible. The planner blocks overlap by default. Use the [unreceipted pair exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) when a receipted pair would advance qualification after the independent evidence checks. Recheck the reservation before download. For a permitted [fresh capture](HISTORY_ACQUISITION.md#scan-one-retrieval), use the latest completed session, record both actual completion times after close and before the next open, and retain the original study dates.

### Choose the correct release path

| Question | Inputs and approval path |
|---|---|
| Does replacing 20 percentage points of SPY with IEF help a portfolio starting with 20% BIL? | [Treasury protocol](PORTFOLIO_STUDY.md) uses one approved paired Marilux release and its validated adjusted prices. Follow `history qualify` → `history release` → `market-study register` → `execute` → `confirm`. |
| How do different fixed SPY/BIL allocations compare? | A separately scoped [general study](RESEARCH.md) reconstructs returns from raw prices and reviewed actions with a reference feed. Use `research check` → `build` → `verify` → `register` → `run` → `replay` with its own approvals. |

If IEF alone stalls, check the SPY/BIL question independently. Shared receipt or action gaps may block both. Reuse verified source evidence across workflows. Their release IDs, split rules and approvals are distinct. The general workflow’s optional `--reference-splits` cannot clear the Treasury gate.

## When to stop investigating

- **Block the affected use** for ambiguous identity, currency or units, corrupted inputs, unexplained required gaps, repeated histories across funds, missing receipts or unreconciled required actions.
- **Investigate a flagged observation** by checking session, venue, field definition, action and independent evidence. Preserve genuine extremes. Never invent a trade at a stale or interpolated price.
- **Defer a discrepancy** once all required checks pass and it cannot change the proposed use. Record its scope and reopen it if inputs, dates or trading rules change. When evidence is exhausted, park the blocked study until the recorded retry condition occurs.

The [general research policy](RESEARCH_POLICY.md) retains its 1 bp buy-and-hold and 0.5 bp periodic limits. One basis point (bp) is 0.01 percentage point. [Grade A](RESEARCH_GRADES.md) permits review, B is a proposal, C permits raw inspection and D requires quarantine. No grade grants approval. Keep any future Grade B release process separate and versioned. Revisit it only if repeated cases pass all evidence checks and fail solely on sensitivity measures irrelevant to the proposed use.

### Optional follow-up — could a disputed observation change the answer?

The [IEF reconstruction](IEF_RECONSTRUCTION.md) estimates a 3.20 bp change in candidate ending wealth from the proposed payment. After the insert, allowing either observed quote and either amount for eight other IEF cash differences bounds the candidate’s relative ending wealth spread at 0.019104 bp and maximum drawdown spread at 0.944641 bp. These figures assume ex-date reinvestment, common splits and fixed SPY and BIL issuer cash. They do not cover comparator uncertainty, establish an official close or validate the vendor-adjusted series.

**The [synthetic rehearsal](STUDY_REVIEW.md#test-decision-sensitivity-on-invented-prices) tests the decision rule on four paired paths.** Keep both portfolios on the same observations. After an authorized run, bound both passive 80/20 minus candidate 60/20/20 differences using consistent quotes for shared holdings. Match the study’s return convention or label the exercise a separate scenario. At the primary 5 bp fee, use unrounded values.

| Conservative bounds | Interpretation |
|---|---|
| Minimum drawdown reduction ≥ 5 percentage points **and** maximum annualized growth cost ≤ 1 percentage point | All covered paths meet the proposed decision rule. |
| Maximum drawdown reduction < 5 percentage points **or** minimum growth cost > 1 percentage point | All covered paths miss at least one requirement. |
| Otherwise | Inconclusive. Narrow the bounds or investigate influential dates. A wide interval alone does not establish a reversal. |

The [study protocol](PORTFOLIO_STUDY.md) governs the decision. The 15 bp run provides context. Rebalancing deserves its own tests. In the [monthly reset analysis](P14_UNCERTAINTY.md), holding the two disputed IEF reset prices equal across scenarios reduced the ending wealth uncertainty ceiling from 60.02 to 1.60 bp. Check those dates before reviewing every other close.

## Futures and options pilots

The [free VIX futures pilot](WORLD_BATCH_AUDIT.md#free-vix-futures-pilot) reproduced a settlement-based transition from the November to December 2026 contract using public Cboe files. In ten matched observations, the saved FinzData closes agreed with Cboe settlement. Two volumes and one open-interest value differed. Keep volume-based roll selection out of the pilot.

**Use existing or free samples first.** Before a purchase, name the study and missing fields, check retention and backup rights, identify upstream sources and compare total cost per usable contract history or chain-day. Record coverage, storage and manual review time. Hold bulk orders and intraday expansion. No new spending is authorized.

1. **Futures first.** Reuse the December 13 FinzData check. All 279 matched final VX/VXM closes agreed with [Cboe settlements](https://www.cboe.com/markets/us/futures/market-statistics/historical-data/futures/), but 45 volumes matched the next trading session and two low-volume records were absent. Keep volume-dependent use on hold. Test previous, same and next sessions for diagnosis only. A blanket shift would break the 234 same-session matches. This free sample leaves paid coverage unknown.
2. **Test one roll.** Compare two adjacent contracts, such as ES, across one roll. Save contract definitions, expiry, multiplier, session, last trade, daily and final settlement, volume and open interest. Retain preliminary and final observations and publication times. Reconstruct the roll from actual contracts using only information available at the decision time. Keep the continuous series separate. Use product-specific validity checks, including negative prices where permitted. [CME settlements](https://www.cmegroup.com/education/courses/introduction-to-equity-index-products/understanding-equity-index-daily-and-final-settlement) · [Databento publication timing](https://databento.com/docs/datasets/glbx-mdp3) · [CME negative prices](https://www.cmegroup.com/notices/ser/2020/05/SER-8595.pdf)
3. **Then test options.** Reconstruct one expired equity or ETF chain around expiration and test an [OCC deliverable adjustment](https://infomemo.theocc.com/infomemo/search-memo). Pin underlying, expiry, strike, right, multiplier, deliverable and actual quote time. Check bid, ask, sizes, volume, open interest availability, missing versus zero bids and stale quotes. [Cboe Option EOD Summary](https://datashop.cboe.com/option-eod-summary) distinguishes the 15:45 Eastern and closing snapshots. [Half-day quote labels](https://datashop.cboe.com/faqs) can retain 15:45 for a 12:45 observation. Confirm the exact file convention before simulating fills.

## When to add tools

Keep the [locked dependencies](pyproject.toml) for the next build. Use DuckDB SQL for counts, joins and comparisons, and Python for provider conventions, calendar selection and evidence checks. Evaluate additional tools only when a measured problem justifies the maintenance cost.

| Trigger | Candidate | Prove before adopting |
|---|---|---|
| New feeds repeat the same DataFrame validation | [Pandera](https://pandera.readthedocs.io/en/stable/supported_libraries.html) | Catch a changed schema, unit or null policy while preserving the original row and diagnostic. |
| Several dependent SQL datasets require manual rebuild ordering | [dbt with DuckDB](https://github.com/duckdb/dbt-duckdb) | Rebuild only affected datasets and reproduce the existing checks and release hashes. |
| Operators repeatedly coordinate backfills across providers | [Dagster backfills](https://dagster.io/docs/guides/build/partitions-and-backfills/backfilling-data) | Resume a failed partition without duplicate requests or bypassing the shared budget. |
| Options scans or portable snapshots exceed the current time or disk budget | [Parquet with DuckDB](https://duckdb.org/docs/data/parquet) | Benchmark representative filters, storage and replay. Retain the original receipts. |

## Checks by research use

| Research use | Required evidence or test | Proof of readiness |
|---|---|---|
| Repeated fixed-window study blocks caused solely by transfer precision | Evaluate provider transfer receipts or independently verified time bounds under a separate policy proposal | Bind evidence to the exact files and show that both transfers met the session and same-day requirements. Test known-good transfers, repeat downloads with identical content and transfers that cross a cutoff. Require a new policy version and review before a release uses it. |
| First historical rebalance study | Extend existing cost and reset tests to payment-date cash and stale-fill rules | Replay trades under alternate eligible prices and reconcile positions, fees and cash. |
| Next signal-driven study | Historical availability times, signal stability, order cutoffs and next eligible fills | Future data changes cannot alter earlier signals. No order uses a close learned after its cutoff. |
| First universe selected dynamically | Dated security master, ticker reuse, exchange transfers, historical membership, closures and delisting proceeds | Recreate a past eligible universe including failed funds and trace each exit. |
| First macro or fundamental signal | Effective, publication and ingestion timestamps, revision vintages and reporting lags | Replay an as-of query around a revision without exposing later information. Mark unknown publication times explicitly. |
| First non-US portfolio | Local calendars, early closes, time zones, currency units, FX timing and withholding assumptions | Reconcile a foreign holding across a holiday, dividend and currency conversion. |
| Repeated provider disagreements | Stratified vendor audit by era, venue, liquidity, active status and event type | Separate confirmed errors from disagreements. Publish sample sizes, unresolved counts and evidence of supplier independence in the private report. |
| Multiple studies share a release | Experiment index, correction impact report and automated regression replay | A changed input identifies dependent studies while the original results remain reproducible. |
| First futures study | Contract definitions, expiries, multipliers, settlement, rolls and margin | Reconcile a roll using actual contracts and separate the continuous signal series from traded prices. |
| First options study | Historical chains, expired contracts, adjusted deliverables, spreads, exercise and assignment | Reconstruct an expired position through a corporate action and settlement. |
| Intraday research or prospective deployment | Timestamped quotes, liquidity, gaps, latency, paper fills and reconciliation | Demonstrate realistic fills and recovery from a missing feed before considering live use. |

## Research findings

These are published practices and examples. The actions in the right column are recommendations for QuantLab. None of the sources sets a universal tolerance for ETF backtests.

### Financial databases and historical revisions

| Finding | How to use it |
|---|---|
| [EODHD](https://eodhd.com/help/methodology) publishes current history and overwrites corrections without preserving revision times. Its delisted series can end early. | Keep dated source snapshots and compare later deliveries. Flag missing terminal proceeds. A current download cannot establish what was observable in 2007. |
| [CRSP](https://www.crsp.org/research/) tracks a security over its life with a permanent identifier. [Databento](https://databento.com/docs/conventions/symbology) documents ticker reuse. | Give each security a stable internal ID and date its symbol and venue mappings. Test both a renamed fund and an unrelated security that later reuses its ticker. |
| [Kenneth French’s Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) documents a CRSP change from month-end dividend reinvestment in legacy monthly returns to compounding daily returns with ex-date reinvestment. | Pin the dataset format and calculation convention alongside the vintage. Reconcile a dividend month under both methods before classifying a difference as an error. |
| [ALFRED](https://fred.stlouisfed.org/docs/api/fred/alfred.html) records initial releases and revisions. January 1990 US unemployment was first reported at 5.3% and revised to 5.4% in 1996. | Store the economic period, public availability and local receipt separately. A query as of March 1990 should return 5.3%. Intraday use also needs a reliable release time. |
| [CRSP’s published index restatement policy](https://www.crsp.org/wp-content/uploads/2023/11/CRSP-Index-Restatement-Policy-and-Guidelines.pdf) gives a three-basis-point index move as a general review trigger. | Rank corrections by affected holdings and decision impact. This historical policy concerns index republication. Applying 3 bp to every raw quote would answer a different question. |

### What a price or return represents

**Use evidence specific to the field.** For a distribution, start with the issuer declaration. For an official close, seek the venue’s dated record and contemporaneous rule. [NYSE Arca’s closing-price rules](https://www.nyse.com/publicdocs/nyse/regulation/nyse-arca/NYSE_Arca_Rule_1.1.pdf) illustrate auction and fallback methods. [BlackRock’s disclosure](https://www.ishares.com/us/literature/brochure/finding-dividend-income-ishares.pdf#page=5) describes historical iShares market-price returns based on bid/ask midpoints. An issuer return therefore cannot settle the [2007 IEF closing-price dispute](P14_PRICES.md). Check upstream independence before counting agreeing websites as separate witnesses.

**Reconcile formulas before correcting data.** For a cash-only ex-date with a prior close of $100, a $1 dividend and a $101 close, the two calculations differ by about 2.02 bp with identical source observations.

| Calculation | One-day return |
|---|---:|
| [EODHD backward adjustment](https://eodhd.com/financial-academy/financial-faq/adjusted-close-and-close-whats-the-difference) · 101 / (100 − 1) − 1 | 2.0202% |
| [Economic return](RESEARCH_ACTIONS.md) · (101 + 1) / 100 − 1 | 2.0000% |

Keep both series. Never add the dividend a second time to a dividend-adjusted return. For liquidity measures, [EODHD’s split-adjusted volume](https://eodhd.com/help/methodology) needs a price in matching split-adjusted units. A split alone should leave comparable dollar volume unchanged.

### Trading and backtesting

| Finding | Test before relying on a result |
|---|---|
| [Landis and Skouras](https://www.sciencedirect.com/science/article/pii/S0378426621000868) separate security, observation and formation-date filters. [Shumway](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1997.tb03818.x) documented large omitted delisting returns in historical CRSP data. | Include a failed security in a test universe until its actual exit. Trace proceeds or flag them unknown. One bad observation should not erase the security’s entire history. |
| [QuantConnect’s research guide](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/research-guide) shows how future adjustments can distort historical price-level screens. | Add a later split to a fixture. Earlier dollar-price eligibility and signals must remain unchanged. |
| [Market-on-close orders](https://www.quantconnect.com/docs/v2/writing-algorithms/trading-and-orders/order-types/market-on-close-orders) have submission deadlines. [Stale fills](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts) can produce unrealistic trades. | A signal requiring the final close trades at the next eligible opportunity. A carried valuation during a halt cannot fill an order. Check the actual venue cutoff. |
| [CFA Institute](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/backtesting-and-simulation) discusses rolling tests, sensitivity analysis and historical selection bias. | Record prior trials, freeze the question and test plausible inputs. Label retrospective results honestly. A second replay on the same history checks reproducibility only. |
