# QuantLab roadmap

**Integrated plan · Laptop research and portfolio decisions**

[Handoff](#current-handoff) · [Next builds](#next-builds) · [Research](#research-agent) · [Data](#data-agent) · [Scorecard](#scorecard) · [Priorities](#acquisition-priorities) · [Formal studies](#from-evidence-to-the-first-result) · [History](DEVELOPMENT_HISTORY.md#p16-through-p53)

## Current handoff

### Current sprint · Gold and Silver backtesting

Prioritize completed, reproducible comparisons on existing data. Keep EODHD as the primary archive. Buy or collect independent evidence in batches when it can change a decision, recover complete comparisons or establish the basis for a Gold promotion.

| Mode | Intended use | What the Lab must enforce |
|---|---|---|
| Gold | Strict control for research and potential formal evaluation | Preserve the current strict tape and eligibility rules. Formal use still requires the study’s own evidence and approval gates. |
| Silver | Exploratory backtests | Opt in to dated, validated holding returns. Report every use and show the matching strict outcome, including failures. Never promote an input through a successful run. |
| Bronze | Discovery | Show coverage and defects only. Exclude from performance comparisons. |

**First release.** Start with the 2011–2020 US and Toronto cash pilot. Of 5,551 cash-only listing-months, 5,339 replayed, including 74 with issuer support throughout. The other 212 remain blocked. These counts describe listing-months. Measure the actual increase in complete strategy and benchmark pairs separately. Hold Korean acquisition for authorized access. Keep Brazilian bridges outside the initial Silver release.

| Parallel work | Owner | Acceptance |
|---|---|---|
| Evidence and engine | Worker 1 | Pin the release and dividend evidence. Permit only supported interior returns. Preserve rankings, entry, rebalance, terminal prices, exit treatment and costs on both legs. |
| Comparison workflow | Worker 2 with Worker 1 | Choose the tier before running. Display support, limitations, strict comparison and reasons. Preserve mode and source identity on export and replay. Keep existing saved runs compatible. |
| Independent validation | Worker 3 | Check reconstructed returns, duplicate actions, boundaries, timing and both accounts. Verify identical results where no repair is used and no silent fallback on missing evidence. |
| Product acceptance | Shared | Test a newly completed run, unchanged control and unresolved case. Track complete pairs by tier, blocked reasons, changed conclusions, replay equality and latency. Verify recovery before formal use. |

**Paired Lab pilot.** On frozen release `7db23ecc`, 70 of 328 planned comparisons completed under strict Gold and 101 under exploratory Silver. All 70 prior pairs stayed unchanged. The other 227 requests remained blocked. Worker 3 independently matched the counts. These are annual discovery trials for US and Toronto stocks and ETFs, monthly and quarterly, 1/3/5/10 positions, 63-session momentum against low volatility, 5 bp per side. This grid measures usability, not strategy quality or the completion rate of arbitrary requests. See [running the tier comparison](GOLD_DISCOVERY.md#gold-and-silver-in-the-comparison-lab).

**Next decision.** Test passive benchmarks and user-selected baskets. Rank causes across the 227 blocked requests by additional complete pairs, including the benchmark. Check saved comparisons after encrypted restore and test the production workspace separately before deployment.

Focus subsequent sprints on the highest-impact blocker measured by additional complete pairs. Do not pursue every price difference or add arbitrary ticker exceptions. The following P1–P4 requirements still apply.

### Broad historical backtesting

**Decision.** Pause all individual-name investigations, including outstanding ETF price, cash and session cases. Preserve their evidence and existing results. Resume only for a reproducible cross-market defect or an explicitly chosen research question. Do not acquire individual quotes or create new ticker exceptions during this sprint.

The product goal is a fast, repeatable comparison on usable EODHD history. Measure the breadth of dated, investable choices and how often user requests complete. The 586 available fixed ETF windows (359 strict plus 227 scoped holding replays out of 3,280) are a regression fixture. The 54 sensitivity comparisons overlap those windows. None of these figures counts securities.

| Priority | Parallel owner and deliverable | Acceptance |
|---|---|---|
| P1 · Market-wide qualification | Worker 1 publishes a frozen panel by market, asset class, currency and month. | Reconcile every input row to eligible signal or explicit exclusion. Identify unavailable markets, separate dated signals from executable returns and record the source fingerprint. |
| P2 · Scalable backtesting | Worker 2 measures laptop performance. Worker 1 integrates the existing engine with cached data. | Rank from preceding signals, use exact dated fills, match benchmark dates and costs, report failures. Measure cold start and warm median/p95 across small and large eligible universes. Target under five seconds warm. |
| P3 · Universal research interface | Worker 2 owns comparison UX. Worker 1 connects available markets to the research controls. | Select market, asset, instruments, rule, benchmark, dates and costs. Show coverage and explain unavailable choices. Export settings, reopen and reproduce a supported result. Aim for a first comparison within two minutes. |
| P4 · Automated quality pipeline | Worker 1 runs batch checks. Worker 3 independently tests rule validity and sector controls. | Group defects by cause, count affected listings and months, rerun changed groups, and compare with a full scan. Permit automatic corrections only after independent evidence, a reversible rule and an unchanged strict control. |

**Shared contract.** Use private frozen copies and a discovery cutoff of 2020-12-31. Use market plus stable listing ID, an explicit currency, signal and fill dates, coverage status, reason and release ID. Summaries include model, start, end, fee_bp, cagr, drawdown, volatility and turnover. Never filter a historical selection by future completeness. Missing execution evidence blocks a run. Holdout, BIL/IEF and retirement work stay parked. Existing acquisition, writer ownership, backups and deployment stay with their operators.

**Scorecard.** For each snapshot report distinct eligible listings, eligible divided by observed listing-months, calendar span and gaps, and the fraction of actual requested comparisons completed including blocked requests in the denominator. Keep scheduled test workloads separate. Measure retrieval and simulation separately. Track automated resolutions divided by detected discrepancies, with unmeasured quantities marked unknown. Report archive inventory separately from the execution package. Never extrapolate coverage to unseen receipts.

**Sequence.** Start all four lanes on the same frozen package. Use the first cross-market scan to select reusable fixes by additional usable listing-months. Then test a fresh-profile comparison, blocked case and replay on the laptop. Expand only through independently checked rules. The historical phase numbers and assignments below are superseded for the current sprint.

### First broad scan · execution release `7db23ecc`

Across 25 markets, 10,246 market/listing keys contributed 421,616 observed signal months. With no cash flag and a unique global ISIN line, 9,620 listings passed at least once. Of 395,077 eligible listing-months, 394,432 had a strict fill price and 645 did not. Primary exclusions in check order were 2,006 cash flags, 7,948 missing identifiers and 16,585 multiple lines. No price repair was applied. These are retrospective coverage counts. Full holding paths, exits and investment decisions require their own checks.

**Try it.** Start `python -m quantlab.etf_lab --gold-folder PACKAGE` with the frozen execution directory. Open Gold backtests, then Explore markets and data quality → Scan cached markets. Choose a market, asset and year. Use this universe resets optional filters and requires a single ISIN line. Check the dates, strategy, control and cost per side, then run. Export JSON for replay. The first scan verifies local files. Missing tapes are reported separately.

**Reproduce.** Run `python -m quantlab.gold_inventory PACKAGE` for the monthly report. Verify with `python tests/browser/verify_gold_inventory.py PACKAGE` and exercise Studio using `node tests/browser/gold_inventory.cjs http://127.0.0.1:PORT/etf-lab`. Run from a configured checkout with the full frozen package. Keep private outputs outside Git.

**Next decisions.** Test dated, deterministic primary-line selection against the unique-line baseline across all markets. Keep currency and exchange units explicit. Report new eligible months and newly completed comparisons without treating concurrent listings as separate exposures. Require coverage and failure counts for a fixed request grid before adding more strategies. Retain blocked observations without replacement. Keep the broader archive outside this release until the same checks run on a verified new snapshot.

### Broad pilot results · after 334c625

* **Identity.** `python -m quantlab.gold_identity_pilot PACKAGE` selects one prior-month listing per ISIN in fixed market and ID order and checks continuity of asset class and currency. It gained 7,960 listing-months but lost 16,423, including start-up history. Keep the 386,614-month experimental screen separate. The same-month reference is retrospective. Neither establishes point-in-time directory coverage.
* **Archive.** `python -m quantlab.gold_candidate_stage PACKAGE BREADTH_V14 NEW_PRIVATE_FOLDER` stages peer-held US Silver candidates separately. 946 listings and 32,031 months have 252 consecutive prior strict returns. Reconcile peer evidence and cash, run cross-market identity checks and verify exits before considering promotion. No new Gold months were credited.
* **Completion.** `python -m quantlab.gold_completion_grid PACKAGE` emits private JSON for the 54 scopes spanning 2020. Run `python tests/browser/verify_gold_grid.py PACKAGE REPORT` to verify the failure counts. Quarterly top three, 63-session momentum versus low volatility, 5 bp per side, unique lines, strict closes and no exit estimates produced **2 complete pairs**. First failures by leg were 48 holding marks, 38 insufficient coverage, 5 exits and 3 executions. The other 14 legs completed. This fixed workload does not measure all user requests.
* **Product.** The market chooser shows other currency units excluded and minimum monthly and quarterly eligible counts. Zero months stay visible in the minimum. Missing prices are never used to remove securities from the ranking.

**Next focus.** Group missing held marks by date and shared cause across venues. Separately report requests with insufficient eligible positions. Compare any new evidence rules against the same fixed workload, with all 54 requests retained. No lowering the position count after observing failures.

### Holding and execution coverage · after 983f2f3

A separate 2011–20 scan across all 25 markets found 382,410 strict one-month paths among 395,077 eligible listing-months. Count one first failure per path. Entry accounts for 645, holding for 11,149, the next rebalance or final valuation for 469, and history ending after entry for 404. The 54 quarterly comparisons above retain their original denominator. No future observation selects a holding.

Run `python -m quantlab.gold_monthly_coverage PACKAGE NEW_PRIVATE_OUTPUT` followed by `python -m quantlab.gold_holding_batch PACKAGE FROZEN_HISTORY NEW_PRIVATE_OUTPUT`. The second command groups all missing observations, including those following earlier failures. It is diagnostic only. Of 18,197 missing interior observations, 6,334 fit the cash arithmetic checks. Exactly 6,250 incomplete monthly paths have only those gaps. Test independent distribution and share-basis evidence in bulk before any replay. Investigate clusters of missing market dates separately. Never fill entry, sale or terminal marks with a cash estimate. Keep the original controls and individual-name pause in force.

### Earlier sprint · MVP-5 through MVP-9

Ship a repeatable US ETF comparison on the laptop first. Keep the cutoff at 2020-12-31. Use a frozen release, rank only from the information available at the signal close and retain failed attempts. Never use a full-period survivor list as a historical universe. Keep the original strict tape immutable.

| Parallel lane | Owner | Acceptance for this sprint | Next milestone |
|---|---|---|---|
| MVP-5 · Automatic qualification | Worker 1 | Rebuild dated ETF eligibility from verified local inputs. Publish counts, exclusions, dates and input fingerprints. Fail on a changed or ambiguous release. | Recheck affected histories after verified deliveries and prove equivalence with a full rebuild. |
| MVP-6 · ETF universe | Lab | Rank US ETFs quarterly on preceding signals. Execute ten positions against SPY with matched dates and costs. Show failures without replacement. | Expand to six tested portfolio rules, then ten. |
| MVP-7 · Bulk corporate actions | Worker 3 with Worker 1 | Group cash, basis, exit and missing evidence by listing and day. Prioritize isolated gaps by the number of affected windows. Keep diagnostics separate from authorized marks. | Independently confirm cash precision, split units, successor terms and settlement before a new qualified replay. |
| MVP-8 · One workspace | Lab | Choose universe, strategy, dates and costs, explain gaps, export and exactly replay after restart. Prevent cross-universe replay. | Demonstrate an unassisted first run in under two minutes and warm repeat in under five seconds. |
| MVP-9 · Coverage dashboard | Workers 1 and 3 with Lab | Present monthly eligibility, complete histories, strict comparisons and ranked blockers together. Label snapshots and unknown metrics. | Add verified delivery changes, acquisition timing, freshness and recovery status by release. |

**Denominators.** The stock builder at 032caee has 111 strict completions out of 3,280 rule windows. Another 25 are qualified only as scoped holding replays across 23 overlapping periods. NTRI still needs independent May 3–4, 2017 closes. Keep this grid separate from the combined scan below and the new ETF grid. Record each snapshot and never count overlapping windows as distinct histories.

**Three-sprint plan.** First prove the above workflow. Then automate batch requalification and integrate reviewed releases into Studio. Finally run a fresh-profile acceptance test including a blocked case, encrypted restore, timing and independent numerical checks. Defer new international integrations, niche rules, optimization extensions, household features and trading. Keep acquisition and operational protections running under their existing owners.

**Coverage targets, initial / expanded.** Measure 200 / 500 five-year ETF histories, 500 / 1,500 five-year stock histories, 750 / 1,500 ten-year histories overall, 50% / 80% fixed combined completion and 100% exact supported replay. The initial frozen US ETF screen found 217 five-year and 102 ten-year continuous signal and price candidates. These counts describe availability, not blanket authorization. Do not use them to preselect winners. Report raw responses independently from the older Gold snapshot.

### MVP release gate · One repeatable laptop comparison

Prioritize a complete investment question over new strategy variants. From a fresh session, choose an eligible historical universe, compare a rule against a passive alternative with matching dates and trading assumptions, inspect net results and exclusions, save, restart and reproduce. Demonstrate a blocked run and its remedy too. Keep discovery through 2020-12-31. Live trading, global completion and detailed tax accounting are outside this release.

| Parallel work | Owner by function | Acceptance |
|---|---|---|
| MVP-1 · One workspace | Lab | Navigate coverage, configuration, results and saved runs without reimport. Invalidate stale results. Demonstrate desktop and phone use. |
| MVP-2 · Data funnel | Data and Lab | Refresh a timestamped dashboard from frozen inputs. Separate receipts, listings, listing-months and completed trials. Filter by market, asset and dates. Explain failures and show gaps and retrieval timing where measured. |
| MVP-3 · Historical execution | Validation | Independently reconcile dated sector controls, prior signals, subsequent fills, holding marks, costs and exits. Never condition selection on future survival. |
| MVP-4 · Library | Lab | Search, duplicate, compare and exactly replay compatible saved runs. Explain mismatches. Verify recovery from encrypted storage before formal use. |

Use the fixed combined scan (514/2,964 completed) for progress towards 50%, retaining blocked attempts. The frozen execution package has 10,246 distinct market/listing keys and 421,616 signal months. After cash flags, 1,139 listings cover every month in 2016–20 and 557 in 2011–20. Aim for 1,500 and 750 respectively. These are coverage objectives, never universe filters or launch requirements. Measure time from opening to first comparison (target under two minutes), warm cached comparison (under five seconds), exact replay (all supported fixtures) and unassisted completion. Mark unmeasured indicators explicitly.

Keep Gold expansion in the background. Prioritize issuer evidence by affected windows, validate rounding and share basis independently, broaden issuers and recalculate multi-year eligibility. Compare with strict inputs before any promotion. Keep trial suites and snapshots separate. Allocate effort to application usability (35%), coverage (30%), validation (20%), portfolio integration (10%) and maintenance (5%). After MVP, connect personal holdings and forward tracking.

### Product direction

Start with a question about an investment. Find an eligible universe, test a rule, compare it with a passive portfolio, measure the effect on an allocation, save the experiment and reproduce it without writing code. Optimize for time to a credible comparison. The wider portfolio workflow is complete when the owner can do this from a fresh session using private cached data, including an understandable explanation when a run is blocked.

**Baseline.** Main through `ee46d22` includes continuous accounts, rolling comparisons, the allocation explorer and stress tests. The optimizer adds three methods and 15 sensitivity cases. [Lab guide](ARCHIVE_BACKTESTS.md#walk-forward-portfolio-construction). Existing holdings, ledger, attribution and replay tools should be connected before adding more independent screens. Merged code and installed applications have separate status.

**Earlier priorities.** Run P0 and P1 together. Keep discovery through 2020-12-31, the historical holdout closed and formal studies separate. BIL/IEF remains parked. Pause retirement and household planning. Use isolated frozen inputs for research. Maintain acquisition, encrypted recovery, disk and quota protections. Coordinate before moving shared files. Keep personal records private.

| Phase | Outcome | Proof of progress |
|---|---|---|
| P0 · Data and speed | Worker 1 expands usable EODHD coverage. Worker 2 makes repeated laptop runs fast. | Report requested, eligible and blocked listings by date, missing sessions, identifier and action issues, retrieval time and warm runtime. Count distinct histories separately from strategy variants. |
| P1 · Discovery | Worker 3 checks sector inputs and validates rules against passive controls. | Publish dated peer groups, traded costs, stability and matched returns. Preserve failed attempts. |
| P2 · Personal portfolio | Connect existing holdings and cash-flow imports to exposure and risk views. | Distinguish measured account performance from replayed weights. Flag pricing, currency, holdings overlap and basis gaps. |
| P3 · Research library | Compare saved experiments on common terms. | A fresh session can reload, verify, filter and rank compatible results. Explain incompatible settings and missing periods. |
| P4 · Portfolio decisions | Test funded allocations and limits. | Show marginal return, drawdown, concentration, risk contributions and trading costs versus the original account. Only calculate taxable gains with sufficient basis. |
| P5 · Forward tracking | Freeze signals and observe future outcomes separately. | Time-stamp decisions before fills, record the benchmark, reconcile subsequent outcomes and document review criteria. |
| P6 · Later research | Evaluate factors, fundamentals, regimes and international strategies. | Advance only with suitable coverage and an unresolved investment question. |

### Earlier four parallel initiatives

| Track | First implementation | Acceptance check |
|---|---|---|
| A · Unified Studio | Worker 2 connects research, portfolio comparisons and saved experiments in one workspace. | Load once, change a strategy and inspect a matching portfolio without reimport. Edits invalidate stale results. Verify keyboard, mobile and desktop use. |
| B · Search and eligibility | Worker 1 supplies dated coverage and timing. Worker 2 adds local search and selection. Worker 3 cross-checks the sector sample. | Show eligible dates, gaps, exclusions and the first blocker. A listing with prices alone cannot enter a historical universe. |
| C · Portfolio construction | Worker 2 adds bounded weights, risk contributions and funded passive blends. Worker 3 checks independent calculations. | Each target respects its cap, weights and risk shares reconcile, and net wealth reflects actual trades. Match passive dates and costs. |
| D · Library and leaderboard | Worker 2 connects local experiments to replay and comparison. Worker 3 supplies compatible results. | Save and reopen, reject edits, group by data, universe, dates, pricing, fees and schedule. Show blocked and unmatched records without ranking them. |

Use the common fields `model`, `start`, `end`, `fee_bp`, `cagr`, `drawdown`, `volatility` and `turnover`. Record data and settings identifiers, valuation and validation status. Keep signal dates distinct from fills. First demonstrate A–D on existing discovery data. Then expand supported coverage and link personal imports. Before formal use, reproduce the same inputs and results from encrypted storage. The earlier work below records dependencies and past decisions. It does not reopen later dates for discovery.

### Earlier stock coverage work

**First delivery on the four tracks.** [Pi inventory and exit review](STOCK_RESEARCH.md#archive-screening-and-exits) found 5,367 complete price paths among 50,982 listings. Of 3,981 preliminary candidates, 231 have action exceptions. None is automatically eligible. Studio now runs the matched multi-year comparison for the original seven stocks. The [100-stock pilot](STOCK_RESEARCH.md#liquidity-preview-and-adjustment-investigation) supports liquidity checks only. All 4,474 flags across 115 names remain open. Next, investigate the 1,362 intervals inconsistent with rounding across an action-free period, verify the opening roster and link former listings to dated security IDs and exit payments. Require a sample fixed from information available at the start before enabling broader backtests.

**Usable backtest coverage first.** The [custom stock comparison](STOCK_RESEARCH.md#two-year-stock-screening) covers 127 nonempty subsets of the seven reviewed stocks, with adjustable dates and matched controls. Track new securities and longer histories separately from new combinations. Next, extend previously verified quarterly baskets beyond 20 trading intervals where issuer identity, actions and endpoint evidence cover the entire extended period. Keep the original shorter window available when an extension fails.

**Dated evidence follow-up.** [Four audits](STOCK_RESEARCH.md#dated-evidence-follow-up) narrowed the incompatible periods to 16 listings. Prioritize a dated opening constituent file and security identifiers for all removals. Check provider adjustment precision and split chains for JTAI, FULC and DFDV. Reconcile broker delivery timing separately from the six issuer confirmations. Keep the broad backtest blocked.

**Stock research follow-up.** The [stock Studio](STOCK_RESEARCH.md#quarterly-stock-cohorts) supports nine exploratory baskets. Its 30 results replayed from encrypted snapshot `6907f0e934a9` at `afa47a0`. Keep March and December 2025 blocked on EXE and CRH identities, and June 2025 on missing notice evidence.

The [multi-year comparison](STOCK_RESEARCH.md#two-year-stock-screening) covers seven 2023 additions and SPY across 503 sessions in Studio and the command-line tool. The next priority is broader historical coverage. Confirm a dated opening roster, map holdings to security identities and verify additions, removals and delisting proceeds through the end date. Keep funds and index constituents distinct. Extend the action review and validate coverage on a second independently chosen group before comparing more strategy variants.

### Prior data quality milestones

**D1–D5 · Data quality and organization.** Make the archive searchable from acquisition through backtest. Start with US ETFs. Keep the original Historian receipts immutable and DuckDB rebuildable. Record corrections as reviewed, reversible rules. Publish private research panels and retain results with their exact inputs. P84 can proceed independently on qualified inputs. Earlier P16.D identifiers below describe the collector and existing evidence handoff.

| Track | Lead | Parallel work | Acceptance check |
|---|---|---|---|
| D1 | Research | Data Explorer with search, coverage, freshness, storage and exceptions | Reconcile totals to one checkpoint and hand selected eligible ETFs to the strategy builder. |
| D2 | Joint | Integrate the existing classification and historical identity work | Show exposure source and uncertainty. Keep unknowns and ticker reuse visible. |
| D3 | Data | Group missing, duplicate, invalid and stale observations by cause | Separate ordinary inception and exits from unexplained gaps. Retain original rows and measure affected histories. |
| D4 | Data + Research | Reconcile splits, distributions and total returns | Separate conventions, missing evidence and contradictions. Quantify impact before approving corrections. |
| D5 | Research | Generate versioned eligibility manifests for exact windows and use cases | Bind report, rules, matrix, code and source. Reject stale, mismatched or tampered versions. Replay published selections. |

**Grades apply per instrument, window and purpose.** A requires independent reconciliation and separate formal approval before use. B requires documented strong internal evidence. C supports exploratory runs with disclosed limitations. D is investigation only. F blocks missing or invalid inputs. Never infer A or B from an empty warning list or silently upgrade the existing research authorization.

**US ETF pilot verified on revision `4f4fa8f`.** Open the [data explorer](ARCHIVE_BACKTESTS.md#data-explorer) to filter the archive and build a strategy. The seven linked research handoffs and the Data inventory, coverage and lineage fixes are integrated in this branch. The explorer publishes automatically on each new window check. It does not run on a schedule. The separate [study-specific grading policy](RESEARCH_GRADES.md) remains unchanged.

| 2021–2025 with warm-up · 304,038 archive receipts | Observed result |
|---|---|
| D1 + D5 | 9,045 listings split into 1,163 exploratory, 826 for investigation and 7,056 missing, insufficient or unsupported. The 32.30 MiB panel and manifest reproduced the P83 universe, return and volume bytes and result. Independent calculations checked 60 fills and 5,020 balances. |
| D2 | Unknown exposure fell from 1,116 to 308 among eligible listings. There are 230 high-confidence issuer matches and 625 name clues. Seventeen have dated mandate caveats. |
| D3 | All 52 single-session gaps reconcile to 44 in the existing queue plus four duplicate identifiers, three unsupported venues or currencies and one missing identifier. On April 6, 2023, two duplicate identifiers account for the difference between 17 and 15. |
| D4 | 1,151 eligible listings have warnings. For 804, individual days require backward discounting. Another 200 require it under the cumulative test. A separate terminal wealth comparison exceeds one basis point in absolute value for 850. Empty split responses affect 802. These groups overlap. |

**Verified release.** Revision `ab98b06` passed full integration. The Linux export test passed separately on the Pi. Both vaults passed full checks. The restored encrypted panel, manifest and result reproduced all 60 fills and 5,020 account balances. An independent calculation matched 1,753,804 daily observations and the 850 cash differences above one basis point.

**[Follow-up evidence checks](ARCHIVE_BACKTESTS.md#follow-up-evidence-checks) · same 304,038-response checkpoint**

| Workstream | Finding | Next action |
|---|---|---|
| April 6, 2023 | FINRA reported volume for 16 of the 17 symbols. Three archived retries repeated the gap. | Check dated identities and obtain independent daily bars. Keep all 17 blocked. |
| Adjustment conflicts | All 156 exclusions reproduced. The 246 daily breaches cluster most on June 20, 2023 and June 20, 2025. | Confirm discount conventions with independent source evidence. The post-closure hypothesis fails on 129 previously matching stocks. |
| Exposure labels | 27 verified issuer identities cover 116 of 141 previously unlabeled monthly positions. Unknown exposures fall to 281 on reclassification. | Review the remaining 18 held tickers first. Check historical mandate changes before using these labels for selection. |
| Wider archive | 170,333 stock and ETF listing entries screened, including 108,399 without captures. 598 US stocks reached the action and lifecycle review gate. | 563 reconciled numerically. Verify dated identity, membership and exits on a small pilot including entries and exits before scoring. |

**Release and next decision.** Revision `11653a0` passed full integration and encrypted replay of the four evidence reports and both runs. The [stock and ETF review](STOCK_RESEARCH.md#stock-and-etf-discrepancy-review) leaves every new candidate outside the backtest universe. Prioritize a point-in-time pilot including renamed, acquired and inactive securities. Reconcile disputed price adjustments independently before changing the methodology.

Keep original observations and publish a before-and-after eligibility comparison for each proposed correction. Keep BIL/IEF parked.

**Dated stock pilot.** Revision `36099a0` passed full integration and encrypted recovery of both investigations. The [June additions pilot](STOCK_RESEARCH.md#dated-additions-pilot) checks three announced entrants independently of the 598-stock screen. It supports one retrospective entry event only. The issuer check covers 14 of 65 disputed June cash cases. Higher cash precision resolved none. The exit review found 11 acquisitions, a depositary conversion and a ticker change across the 13 inactive entries.

**Earlier investigation plan.** Establish the CADE predecessor and successor chain and reconcile MOGO and MGIC dates. Obtain independent prices and remaining issuer distributions. Define a fixed set of rebalance notices before viewing further outcomes. Require dated entry, exit, settlement and trading evidence for every selected name. Keep a broader historical stock strategy blocked until its universe can be reconstructed without selecting survivors.

### Existing research platform

**P83 · [Visual ETF strategy builder](ARCHIVE_BACKTESTS.md).** Use the existing qualified US ETF archive while stock evidence remains open.

| Track | Deliverable | Check |
|---|---|---|
| P83.1 | Search names and venues, filter by curated exposure, save named lists | Reopen only when every ticker remains eligible. |
| P83.2 | Combine ranking with momentum, moving-average, volatility, drawdown and liquidity screens | Keep future closes out of signals. |
| P83.3 | Equal weight, inverse volatility or risk parity with caps and cash | Compare modeled risk with a direct covariance calculation. |
| P83.4 | Execute after one to five sessions, with fees and optional ETF benchmark | Replay frozen inputs and legacy receipts. |
| P83.5 | Compare wealth, drawdown, annual performance, orders and risk | Verify desktop and mobile layouts on saved runs. |

The independent preset check matched 60 fills and 5,020 account values on 1,163 funds. Repeat the check on restored inputs whenever the strategy engine changes. P84 will separate chronological evaluation from exploration and track all variants.

**P82 · US stock backtesting.** Build a historical stock portfolio from information available on each decision date. Keep exits, acquired companies and inactive listings in the record. A complete price panel alone cannot establish an investable universe.

| Parallel track | Owner | Deliverable | Acceptance evidence |
|---|---|---|---|
| P82.1 | Research + Data | Audit US common stocks by active and delisted directory over 1, 5, 10 and 15 years through 2025. | Reconcile denominators, missing responses, calendar gaps and ambiguous identities to a verified checkpoint. Separate observed coverage from eligibility. |
| P82.2 | Research | Link dated tickers and listing identifiers to stable securities. | Name changes retain holdings. Reused tickers remain distinct. Overlapping or unknown mappings block decisions. |
| P82.3 | Research | Rebuild membership and liquidity at each decision close. | Later evidence cannot change earlier selections. Missing observations and unknown membership are explicit. |
| P82.4 | Research + Data | Account for dividends, splits, mergers, delistings and bankruptcy proceeds. | Reconcile shares and cash by hand. Require evidence even for zero recovery. Block unknown settlement. |
| P82.5 | Research | Trade changing universes with lagged signals and fees. | Reconcile fills, cash, positions, turnover and net wealth against a separate ledger on entry, rename and exit scenarios. |

**P82 evidence.** The [stock inventory and simulation guide](STOCK_RESEARCH.md) documents a real directory audit and synthetic ledger tests. Among 33,458 delisted common-stock listings, 16,396 have an in-period price observation during 2021–2025 and only 126 pass the full-window preliminary screen. Prioritize dated identity and exit evidence over increasing full-window counts. The synthetic ledger now separates pending claims from spendable cash. Verify the timing of actual payments and the membership evidence described in the guide before a historical pilot. No historical stock portfolio is qualified.

**Release sequence.** Develop on synthetic examples while collecting dated evidence. Join by stable security ID and trading session. Before releasing historical stock results require dated identities and membership, complete actions and exit evidence, independent numerical checks and encrypted replay. Report blocked scopes. Keep BIL/IEF and prospective observation parked.

**Data in parallel.** Reconcile the installed collector and Mac verifier with source control before redeployment. Continue authorized EODHD acquisition within disk, quota and restore limits. Prioritize inactive US histories, delisting outcomes and dated fundamentals. Check the 15 ETFs missing April 6, 2023 against independent evidence. All had both adjacent sessions and 37,121 US instruments had data that day. Leave gaps intact pending review.

**Baseline on main · 0750594.** [Archive backtests](ARCHIVE_BACKTESTS.md) screened 9,045 ETFs at 304,038 responses. The 1 / 5 / 10 / 15 year counts were 2,357 / 1,163 / 611 / 329. The 329-fund intersection favors survivors. Of 1,163 five-year funds, 1,151 had warnings. Independent calculations matched 81,414 daily balances across 15 comparisons. Encrypted recovery restored 57 files including a deliberately failed liquidity screen.

### Longer-term sequence

| Phase | Product outcome | Dependency |
|---|---|---|
| P83 · ETF baseline delivered | Browser strategy builder with composable signals, filters and allocations | Reproduce existing ETF and stock examples from frozen specifications. Start with ETFs if stock evidence remains blocked. |
| P84 | Automated walk-forward tests and overfitting controls | Record all attempts, isolate chronological folds and compare net results with matched baselines. |
| P85 | Fundamental factors | Verify publication times and revision history before scoring. |
| P86 | Multi-strategy portfolios | Attribute risk, overlap, costs and drawdowns across sleeves. |
| P87 | International portfolios | Reconcile venue calendars, currencies, local actions and FX timestamps. |
| P88 | Prospective paper portfolios | Obtain separate owner approval and track realizable fills against locked rules. |

**P80.6 review.** Two frozen scans agreed on eligibility for all 9,045 listings. Of 7,882 exclusions, 4,862 had insufficient price rows including 1,005 with none and 44 short by one. Another 1,718 lacked a listing ISIN. Of the 1,163 eligible funds, 1,151 carried warnings. Use the [exclusion report](ARCHIVE_BACKTESTS.md#review-a-frozen-scan) to inspect the 44 near misses against session and listing evidence before proposing a correction. No gaps were filled or gates waived. Repeat the audit when the checkpoint changes.

**What you can use today.** The [interactive studio](P15_WORKSPACE.md#interactive-etf-backtesting) searches US ETFs and compares two portfolios across up to 12 funds, with configurable dates, fees, weights and rebalance schedules. It can reopen saved runs. The [study library](DEVELOPMENT_HISTORY.md#p16-through-p53) also covers momentum, volatility, stress, costs, delays and recovery. Those studies use specialized workflows. The studio can freeze a bounded grid on one qualified panel. Archive comparisons now support matched periods and frozen resumable trials.

## Next builds

Follow the [current handoff](#current-handoff) first. The delivery history below records the earlier product and operational decisions.

**Release baseline.** Main at `329df34` passed full integration. Independent checks matched 24 historical selections, the statistical corrections, private stress estimates and 257 calendar marks. Encrypted recovery reproduced the matched reviews. All 63 fee and fill-delay rows matched independent calculations. The restored reports matched the originals. Synthetic currency marks and private holdings drift passed independent checks. All 11 frontier portfolios matched independent constrained solutions. Restored trial receipts reproduced the frontier and stress reports. Encrypted recovery reproduced the three overlay reports and the walk-forward report. All ten annual selections matched the independent ledger. The studio supports 2011–2025 rotation, fixed sensitivity grids, three weighting methods and library replay. Top-three and all-six comparisons passed independent calculations and encrypted recovery. Removing selection improved growth and drawdowns across all three methods in this sample. Equal quarterly weights returned 6.65% annualized with a 24.05% maximum loss. Inverse volatility and risk parity reduced losses to 22.15% and 22.50% but grew at 5.42% and 5.48%. These overlapping histories are exploratory. Keep BIL/IEF parked.

### Earlier portfolio delivery plan

The comparison branch adds [custom benchmarks, rolling comparisons, combined costs and delays, and historical coverage by start year](PORTFOLIO_STUDIO.md). Before release, verify net resets against an independent ledger, reconcile month-end comparisons, reproduce the combined trading scenarios and check every eligible year against the pinned history. Keep XIU unscored until independent listing, calendar, FX and split evidence clears. Data owns acquisition. Research uses retained snapshots offline. Share source identity, versioned settings, dates and receipts. Preserve replay of earlier studies.

| Phase | Owner | Outcome and release test |
|---|---|---|
| P67 · Universe explorer | Joint | Filter US ETFs by history and readiness, explain exclusions and transfer selections. Check exact dates and warm-up on the pin before scoring. |
| P68 · Strategy studio | Research | Compose selection, sizing, cap, frequency and costs. Preview settings and compare against reset and hold. Extend to defensive overlays and custom controls. |
| P69 · Batch research | Research | Freeze bounded grids before scoring, retain trial counts, failures and receipts. Resume interruptions safely and profile before scaling to hundreds. |
| P70 · Optimization | Research | Verify long-only minimum variance and an efficient frontier independently. Require lagged estimates, costs and rolling comparisons before interpreting performance. |
| P71 · Portfolio intelligence | Research | Reconcile per-fund contributions and costs to wealth. Explain risk and drawdowns on desktop and mobile. |
| P72 · Robustness (P65) | Research | Extend walk-forward splits, execution delays, fee sensitivity and multiple-testing disclosures to saved studies. |
| P73 · Global and cross-asset (P64) | Joint | Validate calendars, FX, corporate actions, delistings and point-in-time membership. |
| P74 · Personal portfolios (P66) | Owner + Research | Compare read-only holdings, drift and risks against saved benchmarks privately. |
| P75 · Prospective validation (P58) | Owner + Research | Require frozen instructions, unseen observations and explicit approval. No live trading. |

**Integrated studio.** [Portfolio studio guide](PORTFOLIO_STUDIO.md) covers the first P67–P71 implementation. The six-case rehearsal on `1b5d1da` paused after one trial, resumed after reload and matched all six original result payloads. Recovery from encrypted snapshot `baf14ed4` reproduced the grid, progress records, all six trials and reports. P67–P71 passed full integration and encrypted replay on `debac67`.

**Release update.** `de711ad` passed full integration, independent calculations and encrypted replay. Main also includes the risk–return dashboard, equal-weight overlay study, quarterly five-year walk-forward simulation and [Toronto source qualification](INTERNATIONAL_PILOT.md). Historical folds are exploratory. Preserve a genuinely unseen period before prospective decisions. Larger sweeps retain the full planned denominator for statistical adjustment. Use [global coverage](GLOBAL_STUDIO.md) to prioritize listing identity, FX and venue calendar work. Continue to block non-US scoring until those checks and event reconciliation pass.

**Acceptance study.** Select AGG, EEM, EFA, GLD, SPY and TLT. Reserve BIL for residuals, cap EEM, EFA and SPY together at 70%, use 252 completed sessions, quarterly fills and 5 bp per traded dollar. Compare all six with the top three for 2011–2025. Reproduce earlier controls, reconcile attribution, retain blocked attempts, test mobile and desktop and restore saved results from encrypted storage before release.

**Effort during paid access.** Allocate 25% to acquisition and readiness, 25% to strategy tools and automation, 20% to portfolio construction, 15% to visualization and attribution, 10% to verification and 5% to individual studies. Reassess against restored histories, eligible panels, completion time and replay success.

### Earlier commitments and dependencies

Protect acquisition first. Measure progress by recoverable histories and reproducible comparisons. The numbering preserves P58 as the existing prospective decision. No observation, new subscription or Pi cutover follows automatically.

| Stage | Responsibility | Deliverable and acceptance |
|---|---|---|
| P59.1–2 · Inventory | Data publishes versioned snapshots. Research reads them offline. | Start with the complete US ETF screen at one, five and ten years. Show coverage, exclusions, unknowns and checkpoint for every listing. Reconcile unique counts without scoring returns. |
| P59.3–5 · Qualification | Joint | Connect candidate search to the exact P55 panel check and D5 pin. Verify dates, currency, identity, dividends and splits. Show the next remedy for a blocked case. Extend venue by venue with its own calendar. Track coverage changes and restored exports separately. |
| P60.1–2 · Strategy definition | Research | Use a versioned, validated specification for instrument, reserve, signal, lookback, rebalance, timing, costs and controls. Begin with the original monthly momentum comparison. Reject unsupported combinations before scoring. |
| P60.3–5 · Studio workflow | Research | In the existing studio, choose qualified inputs, freeze, run, compare and reopen. Reuse P54 batches and independent ledger checks. Demonstrate two configurations, one blocked panel, no lookahead, offline mobile review and recovery. |
| P61 · Multi-asset portfolios | Research | Freeze the eligible universe, allocation constraints, benchmark, signal dates and execution rules. Verify weights, drift, costs and no lookahead independently. |
| P62 · Portfolio decisions | Owner + Research | Define acceptable growth sacrifice and drawdown relief before scoring. Compare growth, losses, underwater time, recovery, exposure and costs. Record keep, reject or investigate. |
| P63 · Screening | Research | Run registered batches with explicit trial counts, failed cases and sensitivity views. Retain every result and replay a sample. |
| P64 · Global and factor research | Joint | Add venue calendars and currency conventions. Require point-in-time membership, delistings, exit proceeds and dated fundamentals before stock selection. |
| P65 · Robustness | Research | Extend existing chronological tests to saved strategies. Freeze training and test windows, costs, delays and controls before evaluating stability and multiple testing. |
| P66 · Personal portfolios | Owner + Research | Compare actual holdings with saved baselines in a private, read-only workflow. Track allocation drift and risk against agreed objectives. |
| P58 · Conditional observation | Owner + Research | Reuse the rehearsal only when the evidence and approval checks below pass. The QQQ result depends on 2022. Keep the simple control. |

### Earlier parallel research delivery

| Stream | First deliverable | Acceptance check |
|---|---|---|
| P59 extension · Archive explorer | Search listings and carry selection into the strategy editor. | Show coverage and reasons. Verify exact holdings and warm-up again on the pinned source. |
| P61.1 · Portfolio engine | Accept dated target weights and a reserve. | Reconcile the first fill, drift, later trades, costs and passive control on the same sessions. |
| P61.2 · Ranking and rotation | Rank trailing total returns at month or quarter end. | Resolve ties deterministically, enforce limits, use the next close and send residual weight to bills. |
| P62.1 · Comparisons | Compare wealth, drawdown and risk across saved accounts. | Require common dates, capital and cost assumptions. Show open recoveries and turnover on desktop and mobile. |

**Joint example.** Compare a quarterly top-three allocation with a passive portfolio on the same eligible universe. Limit combined equity exposure to 70% and put unused weight in BIL. Begin with a supported common window. Require verified coverage before extending to 15 years. Never shorten the requested window silently.

**Acquisition scorecard.** Data tracks newly complete and restored histories per day, coverage by country, venue, asset class and listing status, and the forecast through access expiry. Add 15- and 20-year eligibility to the existing one-, five- and ten-year counts as verified calendars permit. Report unsupported windows separately. Keep requests and retries for reconciliation.

**Research order.** Start with multi-asset and global diversification, then relative momentum, volatility management, factor exposures and tactical allocation. Consider stock selection after P64 and predictive models only against established simple baselines. Exploratory runs can screen broadly with automatic logging. Formal studies require frozen hypotheses, independent evidence, verified recovery and unseen evaluation periods. Keep P58 inactive until separately approved.

**First implementation.** P57 passed full integration and encrypted recovery at `874e1e9`. [Archive readiness and strategy configuration](P59_P60.md) cover the retained US ETF screen and the P56 pinned universe respectively. The browser now qualifies the requested ETF and BIL before running momentum, moving average or volatility targeting. The SPY baseline replayed from encrypted storage. P59 and P60 merged at `b9d7581`. The research branch connects single-ETF archive selection to the editor and supports a separate multi-ETF rotation form. The two-fund rehearsal reproduced from encrypted storage. The six-ETF follow-up showed material sensitivity to reset frequency. The primary quarterly case trailed both controls on growth and drawdown.

**Joint release test.** From a retained checkpoint, select a listing by readiness, pin the exact panel including warm-up, run a saved strategy against its controls and reproduce the result after the archive advances. An invalid panel must return reasons without a performance result. Record eligible panels, time to first comparison, failed attempts and exact replays alongside the acquisition scorecard.

## Research agent

**Decision from P51–P53.** Carry simple fixed allocations into every relevant test. In the 2011–2025 sample, fixed 50% and 60% BIL in bonds and 40% globally beat P52 scaled equal weights on both growth and maximum drawdown at all three delays. The global 40% case won on growth in only two of five three-year windows. P51 downside weights still beat that fixed global case on both full-period measures at the scheduled close. None of these retrospective results selects a portfolio. See [P51](P51_DOWNSIDE_WEIGHTS.md), [P52](P52_DOWNSIDE_MATCH.md) and [P53](P53_FIXED_RESERVES.md).

**Build once, use twice.** Keep [P17 configurations](src/quantlab/explore_variants.py), [P18 readiness](src/quantlab/explore_readiness.py), the [accounting engine](RESEARCH_ENGINE.md) and existing independent audits. A P53 run took about 623 seconds and its replay 621 seconds including earlier studies. Measure input validation, simulation, rendering and replay separately before optimizing. New runs should depend only on the frozen inputs and controls they use. Keep original research receipts and their full replay paths intact.

## Earlier milestones

### P54 · A reusable batch in the existing studio

**Local evidence.** P53 and the roadmap merged at `f650d65`. At `5b7a9a7`, [three P54 batches](P54_BATCHES.md) matched standalone runs and replayed from encrypted storage. P54 merged at `73e164f` after full integration and independent recovery audits. Use one named comparison, a list of variants and one pinned source per batch. Keep the first version within the existing US ETF and scheduling limits.

| Stream | Owner | Deliverable and acceptance check |
|---|---|---|
| P54.1 · Study definition | Research | Add a versioned list of existing comparison requests with a common benchmark, calendar, trading assumptions and named question. Freeze the full list before scoring. Reject duplicate cases, ambiguous weights and mismatched windows. |
| P54.2 · Eligibility | Data + Research | Data provides the [D5 handoff](#dataset-handoff). Research previews exact coverage, missing dates, event issues, exclusions and remedies for the requested window. Show coverage before returns. A blocked comparison gets a reason and no score. If the common benchmark fails, withhold every score in that batch. Never silently drop a fund or shorten the period. |
| P54.3 · Execution | Research | Run validated cases against the same pin. Reuse verified inputs and identical controls. Interrupt and resume a batch without losing failed cases or duplicating results. Compare each ledger with a standalone run. A changed pin, fee or calendar must invalidate reuse. |
| P54.4 · Comparison view | Research | Extend the studio with save, rerun and side-by-side review. Show growth, maximum loss, time underwater, recovery still open, turnover, costs, exposure and period differences. Keep exclusions, data date and trial count visible. Check desktop, mobile and offline reopening. |
| P54.5 · Reproducibility | Research + Data | Link trial family, settings, code, input hashes, warnings, ledger and report. Check cash, splits, dividends, trade timing and costs independently. Data verifies backup coverage. Research restores on a clean checkout after the live archive advances. Corrupt a fixture and confirm the replay fails. |

**Release test.** First reproduce the [QQQ/BIL comparison](#first-backtest) and a deliberately blocked input. Then change settings alone to run a second question on a different eligible panel selected by coverage before returns. Use the rebalancing question below, with each fee assumption in its own batch. Record hands-on minutes, compute time, replay time and how many cases required code changes. Require zero case-specific code changes, exact agreement with standalone ledgers and successful encrypted recovery. A saved page alone does not pass.

**First research use of P54.** Test whether rebalancing changes the trade-off at a fixed allocation. Use the same eligible funds, starting weights and common buy-and-hold control. Compare monthly and quarterly resets at 5 bp, repeat the whole set at 15 bp, and report annualized growth and drawdown differences in percentage points. If the ranking reverses with cost, retain the simpler control and investigate turnover before adding another rule.

**Scope limit.** The 19-fund global experiment exceeds the current studio limit. Retain P53 as a separate reference. Do not truncate that panel or require a port of every earlier report to ship P54. The existing [formal workflow](#from-evidence-to-the-first-result) stays available whenever its evidence clears.

### After P54 · Advance by evidence

**P55 merged at `26e49cc`.** The [coverage workflow](P55_COVERAGE.md) reconciled two retained screens and verified three exact windows on a separate SPY/GLD/BIL pin. The ten-year batch and exact eligibility check replayed from encrypted storage. Full integration passed. Keep reporting screen and panel denominators separately.

**P56 merged at `d0eb93f`.** The [frozen rule](P56_MOMENTUM.md) trailed both controls on growth at both fees in all four markets. QQQ showed smaller drawdowns and lower average exposure. GLD and EFA suffered larger drawdowns. Independent verification reproduced all 384 summary values from restored accounts.

**P57 evidence.** The [matched comparison](P57_EXPOSURE.md) found a QQQ growth and drawdown advantage across both costs and three delays. Removing 2022’s contribution erased the growth advantage in every case. Retain passive controls.

| Order | Decision | Parallel work and finish condition |
|---|---|---|
| P55 · Broaden usable coverage | Which new listings can the owner actually test? | Data can begin the coverage counts during P54. Research adds a filter by date, currency, calendar and exclusion reason. Reconcile one-, five- and ten-year coverage on two successive checkpoints, show additions and removals, and run a new eligible panel from settings. |
| P56 · Transfer one rule | Does a simple rule add value over comparable passive exposure? | Reuse [momentum](P19_STRATEGIES.md) first. Freeze the universe, benchmark, lookback, cost and fill timing before scoring. Reproduce the earlier control, then test another eligible basket without retuning. Check prior-close signals, next-session fills, exposure, turnover and cost sensitivity. Add a second rule only for a distinct decision. |
| P57 · Challenge the result | Is the improvement robust enough to justify prospective work? | Track every tried variant, including failures. Check chronological folds, matched risk and exposure, year contributions, higher costs, delays and uncertainty across related trials. Use the P53 fixed grid to test attribution if useful. Retain the simple control if improvement depends on one episode or fragile settings. |
| P58 · Observe only by decision | Is there a specific rule and an unseen period worth monitoring? | Reuse the [P21 rehearsal](P21_OBSERVATION.md). Require independent evidence, owner approval, a dated protocol, observation horizon, stale-data and missed-order behavior, stop criteria, and recovery rehearsal. Track hypothetical orders separately. No live trading authority. |

The 2011–2025 history has already been seen. Chronological tests on it are diagnostics. Define the required drawdown relief and acceptable growth cost with the owner before advancing a candidate. Defer wide parameter searches, another dashboard, optimization and new data purchases until a measured bottleneck or a named question warrants them. Broad historical stock selection also requires point-in-time listings, exits and proceeds.

## Data agent

**Data operations, 21 December UTC.** These dated operating notes incorporate the Data session’s separate deployment work. Its changes are pending integration with Research. Check the installed policy and ledger before dispatch. The limits in older source revisions can differ.

**Decision for 21 December UTC.** Prioritize complete, recoverable histories before paid access ends. The last day delivered 44,389 responses against a required pace of 44,103 per day. The two-day average was 32,994.5. Measure lost hours and storage headroom before increasing concurrency or adding providers. See the [scorecard](#scorecard) for the denominators.

### Prior Data workstreams

| Timing | Work | Evidence needed to finish |
|---|---|---|
| Now · D1–D2 | Verify the four-worker restart. | Match the first two resumed groups through receipt 121,138 to the Pi ledger, both encrypted restores and database replay. Verify ordered hashes, four-worker overlap, pacing and no overlap with held requests. Run D4 on the matching checkpoint before integrating the recovery changes. |
| Now · D7 | Prove the archive will fit. | Forecast peak storage through cutoff. Test bounded replay against the full reference on the same checkpoint. Require identical counts and hashes, measured peak bytes and a successful restore before adoption. If headroom runs out first, prioritize complete US histories and stage a verified second location before expanding. Preserve the disk floor. |
| In parallel · D3–D4 | Extend the [acquisition dashboard](HISTORIAN_DASHBOARD.md). | Show the last two closed windows, cumulative pace, projected shortfall and time lost by cause. Display intake, restore, replay, screen, cleaned export and P54 eligibility separately, with age, denominator and next action. Flag a stale maintenance checkpoint even when backup jobs pass. |
| Offline only · D6 | Rehearse [independent Pi operation](PI_ACQUISITION.md#removing-the-hourly-mac-dependency). | Disable Mac and provider connections for the drill. Restore the research base, queue, ledger, receipts and cursor from independent encrypted storage. Demonstrate hourly checks, stale-backup stops, single-writer takeover and rollback without duplicate sends. No cutover yet. |

**Restart evidence, 21 December at 01:12 UTC.** The collector archive was missing the active version. The missing copy now matches the running sender byte for byte. Require version evidence before each future activation and verify rollback on a mismatch. Both encrypted restores and a separate reconciliation covered 120,538 receipts. Database replay reached the same count. The scheduled maintenance report still showed an unverified backup stage, so its last fully verified checkpoint remained 114,257.

The stopped group saved 281 of 300. Keep all 300 units charged, the confirmed VRC1 refusal quarantined and the 18 uncertain requests excluded across windows. The isolated restart saved six full groups (1,800 receipts) with observed overlap of four and no pacing or exclusion violations. At that observation, post-restart restore and replay were pending. Receipt 120,539 is the first to check. A newer snapshot must contain the exact ordered prefix. A timestamp alone cannot prove coverage.

**Backup break at 01:28 UTC.** All 24 full groups after restart were saved, bringing the archive to 127,738 receipts. The raw prefix replay and restored-prefix comparison through 120,538 passed. Pending verification still starts at receipt 120,539. Retain the 19 unsaved positions and the full charge.

**Follow-up, 02:02 UTC.** The collector and research backup checks passed at 01:53 and 01:56 respectively. The writer resumed downloading and reported 15,281 history responses in the open window. The scheduled maintenance record still showed 114,257 verified receipts. Verify exactly which resumed receipts were restored and replayed before advancing the maintenance checkpoint. Retain the installed code and its hash-named archive copy together on every release.

**Offline work, 21 December.** The ten Pi synthetic tests passed, including interrupted journal recovery. A separate Mac importer check passed. These tests used disposable local repositories. An independent target, an always-on verifier and an offline recovery of the research base are still required. The [storage experiment](HISTORIAN_DASHBOARD.md) matched all 600 sampled receipts, 373,137 prices, 1,359 distributions and 106 splits. Smaller partitions reduced peak buffered source rows from 102,721 to 19,857. Temporary Parquet files reproduced all typed rows in 8,105,907 bytes. An APFS clone matched the 1,555,931,136-byte source exactly. These experimental changes remain outside the live schedule.

### Data assignments

| ID | Status | Deliverable | Acceptance check |
|---|---|---|---|
| P16.D1 | Active | Diagnose [lost collection time](HISTORIAN.md#diagnose-lost-collection-time). | Record last confirmed job, reservations, receipts, downtime and next safe action. Separate backup waits, Mac sleep, Pi DNS, transport, provider and disk stops. Keep unknown causes explicit. |
| P16.D2 | Verified | Recover interrupted groups under the [collector rules](HISTORIAN.md#recurring-acquisition). | Original restart tests passed for unissued, partial and completed writes. The new isolated continuation has a separate live check above. Preserve the stopped record and all charges. |
| P16.D3 | Active | Reconcile each UTC window and [forecast completion](#pace-decision). | Match local requests to shared reservations, unique receipts, imports, replay and both restores. Require two consecutive reconciled windows with new restored histories. Count zero-intake days. |
| P16.D4 | Active | Scale [batch review](WORLD_SCREEN.md#run-the-batch-review-automatically) beyond the control listing. | Separate new coverage from revisions by venue and listing status. Count missing, empty, rejected and quarantined rows. Replay corrections twice with identical hashes and zero unrelated changes. |
| P16.D5 | Verified | Preserve the [versioned dataset and quality snapshot](WORLD_SCREEN.md#group-the-findings-and-replay-a-cleaned-dataset). | The QQQ/BIL bundle rebuilt byte for byte after the database advanced. Apply the same check to each new handoff. |
| P16.D6 | Blocked | Move sole writer ownership to the Pi. | The 512 GB NVMe is live. Resume cutover only after independent off-device backup and the D6 rehearsal above pass. Keep the Mac scheduled and Cloudflare R2 inactive. |
| P16.D7 | Active | Bound database, staging and replay growth. | Use measured bytes per completed history and per venue. Include raw storage, database, temporary files, simultaneous restore and backup destination. Report the first constrained device and date. Preserve originals. |

**Operating baseline.** The Pi sends requests and the Mac remains the sole archive writer. The NVMe had about 407 GiB free at migration on 20 December. A drive failure could take out every copy on that device. The earlier synthetic Pi restore covered the queue, cursor, ledger and receipts only. Preserve [backup recovery](collector/backup/README.md), [readiness checks](HISTORIAN.md#readiness-wake-for-the-v3-daily-worker) and the [sleep guard](HISTORIAN_UPTIME.md) during rehearsal.

**Storage risk (D7).** Run this alongside restart verification. If the remaining 873,968 responses resemble the 20 December mix, the SQLite archive alone would grow by roughly 14.3 GiB (779,792,384 bytes per 44,389 responses). The Mac reported 5.8 GiB of additional archive capacity after reserves. This implies an 8.5 GiB gap before further database growth. Recheck by venue before relying on this one-day estimate. Test replay in smaller partitions and a verified second storage location in parallel. Smaller replay jobs can reduce temporary space but cannot close a persistent archive shortfall.

**Earlier evidence.** The 15 December stop cost 15 h 12 min with cause unknown. The 16 December restart matched the next 300 receipts and the 17 December [recovery audit](collector/backup/README.md#verify-an-interrupted-history-group-while-the-mac-keeps-collecting) matched 7,635 new receipts, preserving all 7,800 charged units. Keep these as regression cases.

**D5 handoff.** The first private QQQ/BIL v2 bundle uses the 21,133-receipt
checkpoint. After the live projection advanced, a fresh projection from the
encrypted source restored the same dataset, quality snapshot and manifest.
A separate [backup check](WORLD_SCREEN.md#pin-and-recover-an-exploratory-handoff)
restored all four bundle files, including source recovery evidence, byte for byte.
R1 accepts the original handoff directory and independent manifest hash offline.
R2 applies reviewed exclusions before checking a named window. R3 checks
daily and cumulative agreement with one consistent adjustment convention.
R5 owns recovery of the original run and comparison of both ledger hashes.

## Who works where

Data owns the D rows, acquisition, quota, Pi and Mac jobs, source records, quality rules and backup operations. Research owns the R rows, integration, backtests, analytics and study records. Research supplies failing examples with dates and impact. Data publishes a versioned correction or quarantine. Research reruns affected comparisons and retains the original results.

This file sets priorities. Work in separate branches. Update the relevant row when status changes, with a revision or dated check and next dependency. Use Planned, Active, Blocked, Verified or Merged. Record a retry condition for blocked work. Keep credentials, raw data and detailed receipts private. Track code integration and live delivery separately.

Update this single roadmap by owner section. Move older dated evidence to [development history](DEVELOPMENT_HISTORY.md#p16-through-p53). Use the [source conventions](DATA.md#research-findings) and [replay requirements](DATA.md#checks-by-research-use) for new uses.

The owner reviews usage rights, formal releases, priors and decisions to run. Budget three hours of weekly review plus up to two exception hours. Renewal, purchases, publication and use of capital are separate decisions. [Research agenda](RESEARCH_AGENDA.md) · [Development history](DEVELOPMENT_HISTORY.md)

## Acquisition priorities

Protect the scheduled core feed and dated active and delisted directories. If capacity falls short, finish US ETF and stock histories first, including inactive listings. Acquire FX and benchmarks when a comparison requires them.

**Deployment report from 21 December 2026 UTC.** The shared Pi ledger and worldwide writer each enforce 95,000 units per UTC day. All jobs share that ceiling. Keep 500 reservation slots, protected scheduled capacity and at least 5,000 of the provider’s 100,000 included calls unused. Count provider usage, reservation slots, charged units and saved responses separately. Use up to four workers for approved full groups, at most 300 requests per group and at least 150 ms between starts. Preserve cooldowns, hourly backup breaks and both encrypted restore checks.

Use the earlier of actual access expiry and **10 January 2027 at 00:00 UTC**. The last full policy day is 9 January. Historical reports retain their original limits. The [forecast](HISTORIAN_FORECAST.md#interpret-the-result) used a 182-slot scenario and the old 54,000 writer limit at the 20 December close. Refresh modeled capacity from the current policy before extrapolating. Record the model inputs separately from live usage.

### Pace decision

After each [closed window](HISTORIAN_FORECAST.md#daily-window-report), divide remaining known history endpoints by remaining full eligible UTC days and round up. With zero days left, report the outstanding queue. Compare with mean **saved history responses per elapsed window**, counting zero days. Show the last two windows alongside the cumulative rate. Pending directories can increase the workload.

| Signal | Data action |
|---|---|
| Below pace with quota available | Break down lost time and failed groups first. Measure active transfer speed separately from whole-day throughput. If Mac sleep repeatedly costs hours, test an always-on worker with the same quota ledger, backup checks and single-writer protection. |
| Below pace even at sustained capacity | Estimate the shortfall by cutoff. Prioritize complete usable panels per unit and per GiB. Reconsider a limit only if it demonstrably binds and recovery keeps up. |
| Imports or restores fall behind | Identify the oldest unverified receipt and its next scheduled check. Honor freshness stops, the Mac’s 50 GiB floor, device staging limits and restore and growth margins. Count restored histories only after replay. |
| A dispatch is uncertain | Stop the affected queue. Keep the full charge. Never retry uncertain requests. For a proven individual 404 followed by possible sends, seal the stop, exclude affected listings across windows and require exact saved-prefix reconciliation, retained delivery evidence, both restores and fresh Pi approval before using a disjoint queue. Otherwise remain stopped. |

### Coverage and cleaning priorities

1. Finish eligible price, dividend and split sets. Report unfinished sets, held listings and pending directories separately. Keep active and inactive US listings visible when ranking work by complete histories per unit and per GiB.
2. Run the review queue on each verified checkpoint. Keep raw receipts immutable. Leave all-zero bars missing in the cleaned view. Publish rule versions, exclusion counts, affected studies and reproducible bundles. Report unknown coverage when no matching quality snapshot exists.
3. Expand London, Toronto and Xetra after the pace and recovery checks pass and the sample identities, currencies and calendars reconcile. Preserve dated membership, delistings and proceeds for point-in-time studies.
4. Keep futures and options at [pilot scope](DATA.md#futures-and-options-pilots). Require a named study, usage rights, storage budget and incremental value before broad purchases of derivatives, fundamentals or macro vintages.

## Dataset handoff

**Use the existing [cleaned export](src/quantlab/world_clean_dataset.py) as the boundary.** R1 reads a fixed private file. D5 publishes it with its matching quality snapshot after replay. If the [live projection](WORLD_DATABASE.md) is busy or newer, use the previous verified bundle with its date visible. Never splice vintages or silently substitute a newer run input.

- **Data records** the schema, source vintage, receipt count and digest, projection identity, source rows, screening and correction versions, exclusions and output hash. Preserve raw and adjusted prices, separate same-day actions, split terms and rejects.
- **Research records** the requested symbols and dates, listing identity, venue, units, calendar, action assumptions, quality decisions, configuration, code revision and locked environment. Store the run receipt and ledger hashes with the input references. Verify that backup actually covers these objects.
- **Eligibility** requires a unique identity, compatible units and one usable close for every expected session. Flag uncertain trading dates, unexplained gaps, invalid quotes and ambiguous cash or split terms. Distinguish a missing endpoint from a received empty list. Treat absence of a reported event as a single-provider assumption in exploration. Preserve the export's `research_authorized=false`.

## First backtest

**Completed P16 regression case.** Specified before viewing returns. Use the 31 December 2015 close through 31 December 2025. Compare holding 80% QQQ / 20% BIL at entry with resetting the same weights quarterly. The fixed pair tests accounting on two surviving ETFs. It cannot establish historical universe performance.

**Local verification, 16 December.** R1 pinned a v2 export from the replayed 21,133-response checkpoint. R2 identified 510 ten-year candidates among 6,989 started US ETF histories. QQQ and BIL shared all 2,515 closes with 41 and 87 distributions respectively and one BIL split. The 21,733-response export had the same date and event counts. R3 ran both ledgers and an independent share calculation matched every close and 40 resets. D5 and R5 verified input and ledger recovery at the earlier checkpoint. The example remains exploratory.

1. **Fix the example.** The example uses $10,000, fractional holdings, 5 bp per dollar bought or sold, zero extra slippage and buy and hold as benchmark. Use the first close of each new quarter after earning the preceding interval. Expect 40 scheduled resets, including the first trading day of 2016. Use 252-session rolling windows and an empty stress list. Charge entry and both trade legs. Leave the final holdings invested.
2. **Build the economic return series.** Start the index at one with no opening distribution. For each later interval use [raw closes and ex-date terms](RESEARCH_ACTIONS.md). Confirm new shares per old share and cash per new share, including [BIL's 0.5 share ratio on 30 November 2017](SPLIT_HISTORY.md). Use vendor-adjusted returns as a diagnostic. Explain convention differences and stop on unresolved material conflicts. Never credit a distribution twice.
3. **Verify before interpreting.** Independently track fractional shares, reinvestment, costs and holdings from source events. Compare every close and scheduled trade using the [engine's accounting checks](RESEARCH_ENGINE.md#accounting). Reconcile ending wealth, maximum drawdown, recovery including an open drawdown, turnover and costs. A failed check gives a dated reason. Choose any replacement pair by coverage before viewing outcomes.
4. **Reproduce.** Restore to a private directory, rebuild from the recorded inputs and compare the full ledger and result hashes. Log overlapping trials before using the same period in a formal study.

| Use | Entry and permitted conclusion |
|---|---|
| **Explore** | Use a checked EODHD-only export for labeled retrospective tests without a Marilux download. Report limitations. Keep exploratory results ineligible for formal registration. |
| **Validate** | Follow the [existing qualification policy](RESEARCH_POLICY.md), independent evidence checks, owner approval, dated registration and study-specific replay. |
| **Observe** | After separate approval, freeze the paper protocol, signal times, risk limits, stale-data handling and review horizon. Rehearse recovery before starting. |

## Scorecard

Use the [current sprint metrics](#current-handoff) for broad historical backtesting. The figures below describe previous releases.

| Measure | Dated baseline | Update and decision |
|---|---|---|
| Acquisition | 20 December UTC closed with 47,100 locally requested units, 44,700 linked to archived reservations, 44,389 saved, imported, replayed and restored responses, and 14,795 completed histories. | Reconcile the gaps explicitly. The report identified 900 unreserved units. Check the full ledger for the other 1,500 before classifying them. Keep the 311 linked units without receipts charged. |
| Pace | At that close, 882,049 known endpoints remained over 20 full days, requiring 44,103 saves/day. The 19–20 December mean was 32,994.5/day. The 15–20 December mean was 15,553/day. | Recompute at every [close](#pace-decision). At the brief restart rate of 18,000/hour this would take 2.5 hours. The 20 December report measured only 2,722 per active hour. Include stalls, backup breaks and zero days in the calendar forecast. |
| Saved coverage | At 01:12 UTC on 21 December, 122,338 receipts included 141 directory responses and 122,197 of 996,165 known history endpoints (12.3%). There were 40,732 complete sets and one partial set. | 873,968 known endpoints remained. Two pending directories may raise the denominator. This measures the enumerated history queue only. Count useful histories separately from empty or rejected responses. |
| Quality | At 120,538 receipts the database replayed 6,281 additions. The 114,257-receipt batch review replayed the cleaned BNE control. | No archive-wide cleaned percentage is established. Report screened listings, reproducibly cleaned sets and study-eligible panels with explicit denominators at the same checkpoint. |
| Storage | The 01:02 UTC maintenance report showed about 64.8 GiB free on the Mac and 5.8 GiB of additional archive capacity after reserves. | Refresh before scaling. Track archive, database and restore growth separately. A free-space reading alone cannot establish that the remaining queue fits. |
| Coverage | The restored 21,133-response checkpoint held 9,046,032 price rows. The preliminary US ETF screen found 2,269 one-year, 1,032 five-year and 510 ten-year candidates through 2025. | R2 reports candidates and eligible panels separately. Reproduce the screen below, publish exclusion counts and track incremental coverage by venue and active or delisted status. |
| Research | P53 merged after encrypted recovery of 42 paths. P54 has three recovered batches from two pinned panels. No formal portfolio study has been approved and completed. | Count distinct questions separately from variants. Report blocks, successful runs, independent checks, encrypted recoveries, time spent and edits required per question. |
| Usable panels | The old candidate counts do not measure current eligibility. The archive-wide total eligible for a requested study is unknown. | At a common checkpoint publish counts from addressed listings through complete sets, nonempty prices, screened listings, clean exports and exact-window eligibility. Include distinct listing counts, panel counts and exclusion reasons. |

Count a history once when all three responses exist for the same market, code and vintage. A late backup can recover earlier receipts. Attribute acquisition to the original window and recovery to the verified restore. Report empty price responses, empty event lists and rejected records separately.

The preliminary screen used worldwide vintage `2026-12-13`, screen v2, one addressable US listing per code, an ISIN, USD, ETF classification and a mapped NYSE, NYSE Arca, Nasdaq or BATS venue. Each candidate had `SCREENED` status, exactly one row per expected XNYS session, positive raw and adjusted closes and no extra dates. The windows include the opening close on 31 December 2024, 2020 or 2015 and end on 31 December 2025. This retrospective coverage filter selects survivors. Historical universe tests also need dated membership, exits and delisting proceeds.

## From evidence to the first result

**Formal work only.** Exploratory gold, Nasdaq and international comparisons already ran under [P18](P18_PORTFOLIOS.md). Reopen the formal cases below on new evidence. Do not repeat downloads without an identified change in evidence or access. Keep quote acquisition contingent on usage and retention rights, and track RSP and sector issuer evidence separately.

Formal ETF work can proceed as soon as evidence clears. Choose by readiness before seeing returns. Use the [release paths](DATA.md#choose-the-correct-release-path), [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress) and [encrypted recovery audit](collector/backup/README.md#restore-and-replay-a-study). Keep the original dates and review decisions for each route.

| Study | State and condition to reopen |
|---|---|
| 2025 gold or Nasdaq | **Blocked.** The scoped SPY and BIL references cover all 251 closes. Check the archive before requesting a matched SPY/BIL/GLD/QQQ pair. Verify the transfer method, both settings and two completion records in the eligible window. Check source independence and qualify each three-fund scope separately. Use the first eligible study, gold on a tie. |
| 2025 international equity | **Blocked.** Resolve EFA dividend precision, receipt and split evidence before spending an export. |
| Original Q1 and Q2 | **Blocked.** Recheck the [long-window evidence](STUDY_REVIEW.md) on new receipts or action coverage. The [Treasury protocol](PORTFOLIO_STUDY.md) and [fixed allocation workflow](RESEARCH.md) have separate approvals, price conventions and replay checks. |
| BIL/IEF reserve | **Parked by owner direction.** Preserve the [original scope](RESEARCH_AGENDA.md#treasury-reserve-fallback). Reconsider only on owner direction with reviewed transfer and split evidence. |

## Live collection checks

Data owns delivery and Research verifies the consumer view. Keep private logs for the [scheduled ten-ETF feed](collector/README.md#daily-ten-etf-archive) and [worldwide runs](WORLD_MAINTENANCE.md#inspect-the-last-run) separately. All times below are New York local unless marked UTC.

| Check | Launch evidence | Continuing check |
|---|---|---|
| O1 · Capture | 14 December baseline passed. | Match [Pi service timestamps](P11_OPERATIONS.md), receipt and index to ten price series and four SPY/BIL action responses. Reconcile primary, rotating supplement and retries to the ledger. |
| O2 · Delivery | The first restore and publication passed. The second live publication and alert check needs fresh evidence. | Match the [restored receipt](collector/backup/README.md#daily-coverage-and-revisions) and warehouse manifest. Verify [as-of queries](market/README.md#query-one-version) immediately before and at capture, both pages and alerts. |
| O3 · Revisions | 15 December replay covered all 14 comparisons. Review 16 changed price fields across ten ETFs. | Preserve the previous cutoff. Compare consecutive complete receipts using [live verification](market/README.md#verify-delivery-from-the-pi) with `--previous-live`. Record a missed check even if a later pair passes. |

Treat an absent comparison as unknown. Record zero only after a completed check. Review all eight [rotating funds](collector/README.md#rotating-action-supplement) over two cycles. Track the two original SPY volume and eight cash discrepancies against the [original reference](market/README.md#open-the-pages) separately from weekly monitoring.

Allow catch-up after sleep. The Mac backs up at minute 35, checks alerts at 10 and 40 and refreshes pages at 45 while logged in. Preserve failed attempts and missing sessions. During the weekly review check access to both recovery passwords, export growth against the [512 MiB limit](collector/backup/README.md#operation), restore duration and space on both devices. Plan migration with replay and rollback before reaching a limit.

## Archived weekly experiment

Keep `trend-v1` archived. The [frozen protocol](PROTOCOL.md) and original private authority records govern replay. These historical links preserve the original design references.

### Weekend dependencies

See the [original sprint sequence and estimates](DEVELOPMENT_HISTORY.md#weekend-dependencies) and [original team assignments](DEVELOPMENT_HISTORY.md#who-works-where).

### One extension at most

See the [original conditional branches](DEVELOPMENT_HISTORY.md#one-extension-at-most), [day 42 review](DEVELOPMENT_HISTORY.md#day-42-review) and [paper observation rules](DEVELOPMENT_HISTORY.md#paper-observation). They do not start a new observation period.

## Verify the combined build offline

From a clean Git checkout with Python 3.13.5, uv and Node.js with `node --test`, run the following command.

```sh
python3.13 -I -B verify.py
```

On a new machine, run `python3.13 -I -B verify.py --prepare` once to allow uv to
fetch missing dependencies. Both modes use the research and market lockfiles
and separate temporary environments. The default mode needs the cached packages.
There is no need to activate an environment or point the command at a research
archive.

The [verifier](verify.py) checks the imported research source, reproduces the
collector calendar in temporary storage, checks installer syntax and runs the
research, collector, backup, market and dashboard JavaScript suites in separate processes. It rejects
a dirty checkout or a changed revision. The tests use synthetic inputs and
temporary archives. They leave the private evaluation and market quota untouched.

For interface changes use the [browser setup](tests/browser/README.md) and run
`python3.13 -I -B verify.py --browser` with Playwright on `NODE_PATH`. This adds
the desktop and touch-emulation checks in both themes to the same verification.

Check the named skips in the output before claiming full coverage. The encrypted
restore drill needs Restic. The Pi export drill needs Linux, GNU tar and flock.
On the Pi, run the following in a matching checkout to cover the Mac skip.

```sh
(cd collector/backup && python3 -B -m unittest -v test_pipeline.ExportUnitTests)
```
