# QuantLab data roadmap

**14 December 2026 · Historical ETF research · Wave 1 implemented**

**Goal — answer one investment question with an approved dataset and reproduce the answer offline.** Start with the [SPY, IEF and BIL comparison](PORTFOLIO_STUDY.md). Keep worldwide collection running separately. Measure progress in reproducible studies and hours of manual review per study.

[Immediate work](#immediate-work) · [When to stop](#when-to-stop-investigating) · [Next studies](#next-studies) · [Future backlog](#future-backlog) · [Research findings](#research-findings)

## Immediate work

**Blocked on evidence.** The [December 13 three-fund snapshot](P14_OPERATIONS.md) contains all 4,917 expected closes per fund from May 30, 2007 through December 11, 2026. All three funds failed qualification. The older snapshot lacks IEF. Use the newer snapshot for diagnosis without importing it again.

The [combined study review](STUDY_REVIEW.md) now runs the receipt, split, cash and qualification checks together. Both studies remain blocked. The archive lacks both completion times. Six records narrow the split investigation to 4,666 SPY sessions, while the primary issuer evidence still has gaps for all three funds. The September 2007 IEF payment dominates the staged cash differences. A fresh receipt alone cannot fix these issues.

| Order | Action | Evidence that closes the task |
|---|---|---|
| 1a · Receipts | Check the [shared inventory](HISTORY_ACQUISITION.md) and original transfer records. Leave both unknown completion times unset. File dates, import times and macOS quarantine events cannot establish them. | Two verifiable UTC completion times for one pair on the same New York day, with reviewed settings and usage rights. Otherwise record the need for a replacement. |
| 1b · Splits | Compare the [missing intervals](SPLIT_HISTORY.md) with current [independent event evidence](HISTORY_EVENTS.md). Check BIL’s 2017 reverse split and evidence for periods without splits. | Documented coverage for every required interval through the **capture cutoff**, even when it is later than the study end. An empty response by itself proves nothing. |
| 1c · Cash | Review [19 amount differences and one missing payment](P14_ACTIONS.md). Start with IEF’s September 4, 2007 payment of $0.333602 per share. Keep the disputed close separate. | Reconciled issuer terms and paired adjustments. Preserve the originals and [decision history](ACTION_CORRECTIONS.md). A diagnostic correction cannot repair the vendor release. |
| 2 · Recheck | Run [scoped qualification](HISTORY_QUALIFICATION.md#qualify-a-study-window) and [Treasury preflight](P10_COMMAND_CENTER.md#decision-workflow) against the same snapshot and evidence. Inspect the three-fund panel. | Save the exact report privately. A pass allows owner review. For a block, save the failing fund, dates, reason, required evidence and retry condition. A missing report is a failed check. |
| 3 · Deliver | After owner data approval, publish and verify the scoped release. Obtain [separate study registration](MARKET_STUDY.md) and the owner's decision to run. Use the clean recorded checkout. | Execute and confirm all four portfolios at 5 and 15 bp entry costs. Reproduce the decision and eight ledgers offline. Withhold interpretation on any replay failure. |

**Replacement rule.** If original completion evidence is unavailable, identify what else a new pair must fix before using free quota. The planner blocks overlapping requests by default. Use the [unreceipted pair exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) only after checking for other usable deliveries. Recheck the reservation before download. For a permitted [fresh capture](HISTORY_ACQUISITION.md#scan-one-retrieval), use the latest completed session, record both actual completion times after close and before the next open, and retain the original study dates. Never splice deliveries.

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

## Next studies

**Target ten distinct questions with verified replays.** Include negative findings. Count fee variants and reruns once.

1. **Reuse the evidence.** Try the fixed SPY/BIL allocation question if it has not run already. Compare hands-on review minutes, new downloads and blockers across the first two studies. Automate the costliest repeated step.
2. **Add one exposure per question.** Consider TLT for duration, GLD for diversification, then EFA and EEM for international exposure. Qualify each exact window. The [47-fund list](ETF_UNIVERSE.md) was selected retrospectively and cannot establish past investability.
3. **Scale only recurring checks.** Use the existing [worldwide quality queue](WORLD_SCREEN.md). Group findings by cause and market. Sample screened and flagged records separately to detect missed issues and false alarms. Keep screening distinct from research qualification.

**Operating limits.** Keep [acquisition](HISTORIAN.md) within the existing quota with no extra charges. Preserve 50 GiB free on the Mac plus restore and database growth margins. Track [database integrity and backup coverage](WORLD_MAINTENANCE.md) separately. Keep receipts and raw data private. Consider a provider purchase only for a named gap after checking rights, independence, coverage and cost.

## Future backlog

**Capture now, build later.** Preserve dated active and delisted directories, unchanged source files, observed retrieval times and revisions as they arrive. Today's downloads cannot recover what a vendor showed an investor years ago.

| Trigger | Feature to retain | Proof of readiness |
|---|---|---|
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

After each study, record the dataset and policy versions, replay result, unresolved decision-sensitive findings, elapsed review time and incremental spend in the private study record. Promote the next backlog item only when its trigger occurs or it removes a recurring blocker. Keep the [frozen weekly experiment](ROADMAP.md) separate.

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
