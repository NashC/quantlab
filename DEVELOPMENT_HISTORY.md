# QuantLab development history

[Current priorities](ROADMAP.md) · [Study sequence](RESEARCH_AGENDA.md) · [Operations](ROADMAP.md#live-collection-checks) · [Verification](ROADMAP.md#verify-the-combined-build-offline)

**Historical record through P15.** The sections below preserve the original sprint assignments, conditional decisions and evidence at each checkpoint. Earlier reports describe different captures and software revisions. Their pending items are historical context. Use the current roadmap for work assignments and the private journal for actual research decisions. The original weekly experiment is archived.

[Original handoff](#original-handoff) · [Dashboard](#research-dashboard-roadmap) · [Research tools](#p4-research-tools) · [Weekly experiment](#paper-observation) · [Original dependencies](#weekend-dependencies)

## Original handoff

| Track | Evidence in hand | Next action and dependency |
|---|---|---|
| S0–S1 · Complete | Prior registered, development report replayed and owner decision recorded | Preserve the original IDs, input hashes and checkouts. |
| S2 · Frozen | Candidate and schedule sealed at `3ad80b7`. This roadmap assumes no release outcome. | **H2** follows the private journal. Only a valid release, matching replay and owner decision can enable paper observation. |
| S3 · Rehearsed | [Synthetic recovery drills](README.md#sprint-3-recovery-drills) cover missed weeks, two vintages, a quarantined revision and restored replay. | **H3–H4** follow H2 and the sealed schedule. Start the time and cost log now, even if observation never begins. |
| Secondary data · Deployed | Weekly SPY/BIL capture verified. Daily ten-ETF collection, shared quota, revision checks and monitoring installed. Both encrypted repositories have passed restores. | **O1–O3** verify the first two live daily captures and investigate discrepancies. |
| Dashboard · Integrated | Offline research views, versioned Parquet, DuckDB and a separately refreshed health panel work together. A synthetic test preserves the selected run across two refreshes. | **P0.5** passed the scheduled installation check. **P1.1–3** trace results using the same archived inputs. |

**P0.5 · Verified.** The scheduled December 12 refresh regenerated both pages, preserved the development pin and original research fields, and displayed matching ten-fund tables. Future presentation upgrades can [require an unchanged payload](market/README.md#include-the-research-dashboard). This check is separate from live O1–O3 collection evidence.

## Sprint map

| Window | Priority | Exit |
|---|---|---|
| Now, independently of engineering | [H2 · Historical decision](#historical-decision) | Recorded disposition and recovery evidence, or a documented reason to remain blocked |
| Next engineering sprint | [P0 · Reliability](#research-dashboard-roadmap) alongside [O1–O3 · Operations](ROADMAP.md#live-collection-checks) | Reproducible offline checks, verified installed page and separate evidence for each live checkpoint |
| Eligible weekends through week 5 | [S3 · Paper and review log](#paper-observation) | Follow the applicable branch, record every due opportunity and reconcile outstanding marks |
| Alongside the Mac refresh | P1 · Trace results | Check the metric inputs, SPY attribution and rolling gaps. Defer optional views if the decision is settled. |
| Day 42 from H0 | [S4 · Product review](#day-42-review) | Choose one course even if H2 or live collection stalled |
| Weeks 7–12 | [S5 · One extension](#one-extension-at-most) | Maintain, qualify a replacement, change the question or close |
| Quarterly, before schedule expiry and annually | S6 · Reassess | Preserve replay and make an explicit continuation or retirement decision |

Budget **three owner hours a week** including operations, research and review. Allow at most two extra hours for exceptions. Aim for 15 minutes of maintenance, 30 for reconciliation, 45 for decisions and up to 90 for discretionary research. Drop optional work first. Keep the last verified version when time runs out and record any missed cutoff.

## Historical decision

**H2 · Owner only.** Follow the [protected workflow](README.md#sprint-2-candidate-and-protected-evaluation) using the original clean `3ad80b7` checkout and recorded environment. Use each earlier run’s own commit for replay. The authoritative archive and sibling claim directory determine the next action. A leak or claim consumes the period. Stop if authority is missing, contradictory or uncertain after restore.

| Private state | Action |
|---|---|
| Frozen, unclaimed and no prior exposure | Check rights and the fresh post-freeze Marilux pair, 2015 overlap, distribution samples, BIL split and unresolved warnings. Score 2016–25 once with all registered stresses. Preserve any pre-claim failure and investigate before retrying. |
| Claim interrupted | Resume only the claimed run with its sealed inputs. Never fetch replacements to resume. |
| Completed | Verify hashes and matching replay. Preserve the computed verdict and append the owner’s decision if absent. Verify the encrypted backup includes both directories, the recovery bundle and lockfile. |
| Invalid, replay failed or owner has not recorded `finish` | Keep paper observation disabled. Investigate privately or stop. Use fixtures for engineering. |

Keep `main` for software work. Preserve the frozen spec, thresholds, dates and both passive controls. Never pool historical and prospective outcomes or replace a missing primary file with EODHD.

## Research dashboard roadmap

### Already delivered

The [dashboard](README.md#open-the-research-dashboard) already links dates, benchmarks, trades, exposure and costs. It includes return distributions, rolling windows and CSV export, relative wealth, individual recoveries and common SPY episodes with loss relief, rebound gaps and fills. Diagnostics show log attribution, the strongest year removed, four stresses and paired 126/252-session ranges. The [verifier](verify.py) runs JavaScript and Python tests by default. Add `--browser` for offline desktop and mobile Chrome checks.

### P0 · Reliability

| ID and lead | Depends on | Acceptance check |
|---|---|---|
| **P0.1 · D · Coverage by ETF** | Current verified manifest and checkpoint schema | Extend [Data health](market/health.py) with expected session, latest available bar per symbol, capture time, missing sessions, revision flags and endpoint scope. Show the archived provider, snapshot and scoring dates apart from EODHD capture, backup and page timestamps. Mark unavailable metadata explicitly. Distinguish waiting, stale, unavailable, failed and under review. Test a missed day followed by recovery, stale backup, lagging warehouse and absent action coverage. |
| **P0.2 · V · Browser suite** | Existing demo and synthetic archives | Run a repeatable, network-disabled browser test at desktop and phone widths in both themes. Exercise keyboard and touch, linked dates, benchmark changes, trade details, recovery links and CSV downloads. Fail on script errors, unintended network requests, inaccessible controls or clipped content. Cover a missing manifest and a synthetic archive simulating a frozen result pending replay. |
| **P0.3 · Q · Numerical checks** | [Hand cases](PROTOCOL.md#acceptance-checks) and saved output schema | Supply independent expected values for both benchmarks, entry fees, a switch, open declines, tied windows and insufficient history. Check units, full-run metrics under zoom, original peak drawdowns and exported precision. V compares visible values and CSV rows to these cases. |
| **P0.4 · I · Integrate** | P0.1–3 | Run the [combined verifier](ROADMAP.md#verify-the-combined-build-offline) and a documented browser command from a clean checkout. Exercise both standalone and embedded health pages. Refresh twice with the synthetic archive offline. The selected run, snapshot, replay status, ledger and diagnostics must stay identical. Keep browser tooling outside the research lockfile. |
| **P0.5 · H · Confirm installed version** | P0.4 and the existing development pin | Record the previous page digest. Refresh the installed market tools if changed and [re-pin the same development run](market/README.md#include-the-research-dashboard). Check Return distribution, Drawdown recovery, Zoom to window and the new health panel. Confirm unchanged research values after the next scheduled refresh. Restore the prior pin and tools if verification fails. |

**P0.1–4 · Integrated offline.** The automated tests cover the dashboard and both health pages with invented inputs. The Mac’s hourly job reuses a hashed research page, so a fresh health timestamp cannot establish which dashboard version is installed. Keep the live O1–O3 evidence separate from the software test result.

### P1 · Trace results before adding more charts

**P1.1–3 · Integrated.** The three views share the [offline browser checks](tests/browser/README.md) and use the saved run. The trace reconciles calendar-day growth and drawdown dates with the ledger. The waterfall checks the saved sum against the ending balances. The selected development run lacks saved diagnostics, so its page shows the ending comparison alone. The synthetic demo exercises the waterfall. The heatmap and rolling CSV exclude windows across gaps in the exchange calendar. Metric dates open Timeline and preserve the previous view for restoration. These views cannot change the recorded disposition. Consider P1.4 only for an unanswered question within the weekly budget.

| Order | Question and scope | Acceptance check |
|---|---|---|
| P1.1 · Metric drill-downs | Which observations produced the headline number? | Show definition, units, benchmark, scoring dates and source rows. Begin with maximum drawdown and CAGR. Return to the same range and pinned close. Handle initial cash and unrecovered declines. |
| P1.2 · Attribution waterfall | How much of the difference came from lower exposure, timing and trading costs? | Reconcile the three saved contributions to the [net log difference versus SPY](PROTOCOL.md#decision-calculations). Show the ending wealth ratio separately. Label hindsight and keep the mix concentration check distinct. |
| P1.3 · Rolling heatmap | How sensitive is the comparison to the ending month? | Reuse the existing 252, 756 and 1,260-return windows at each month’s final saved close. Show annualized strategy minus benchmark in percentage points. Link to exact Timeline bounds, flag partial months, label overlap and leave unavailable cells blank. |
| P1.4 · Regimes, exploratory only | Is there a specific exposure question the first three views cannot answer? | Write the rising/falling and volatile/quiet definitions, lookbacks and tie rules before inspecting results. Use only information available at interval start. Mutating later prices must leave earlier labels unchanged. Report counts, unclassified intervals and both benchmark gaps. Skip if the available history cannot support the question. |

### P2 and P3 · Conditional work

- **P2 · Presentation.** Add a command palette, per-run layouts with reset, presentation mode or chart exports only when repeated use identifies friction. Keep exports private and include run, stage, benchmark, dates and units. Test keyboard access and offline use.
- **P3 · Prospective review.** Start with the operating log below. If an extended series makes manual review unreliable, build a read-only paper view. Link commitments to later fills, corrections and misses. Reconstruct any cutoff without later revisions, reconcile exposure, costs and drawdowns to paper replay and keep historical series separate. Add journal search only when finding a decision or failed idea becomes difficult.

## P4 research tools

This software track runs independently of the S4 day-42 review. It grants no new data access, evaluation window or paper authority. The [private registry](REGISTRY.md) shows current decisions. Keep dated outcomes and provider observations outside Git.

| Workstream | Delivered | Verification and remaining work |
|---|---|---|
| P4.1 · Registry | Offline summary and optional linked run dashboards with distinct screen, replay and owner status | Verify frozen seals and cited replays. Withhold pending results from discovery. Keep the installed development pin separate. |
| P4.2 · [Portfolio construction](PORTFOLIO.md) | Synthetic long-only buy-and-hold and monthly, quarterly and annual resets | Match both passive ledgers, reconcile each leg and cost, test calendar boundaries and future-data changes. |
| P4.3 · [Diversification](DIVERSIFICATION.md) | Synthetic full, rolling and prior-close drawdown samples, correlations, volatility and variance shares | Use identical session panels. Distinguish frictionless constant weights from the simulator's drifting holdings. |
| P4.4 · [Discrepancy investigation](market/README.md#reproduce-a-discrepancy-review) | Reproducible cash precision and isolated volume sensitivity checks on a pinned manifest | Preserve the ten initial flags. Compare the next overlapping capture during O1–O3. Provider attribution remains open. |
| P4.5a · [Builder](PORTFOLIO.md#interactive-comparison) | Two editable mixes, four schedules and shared costs in a standalone synthetic page | Require 100% per mix and block invalid exports. Keep archive and provider inputs separate. |
| P4.5b · Performance | Interactive wealth, drawdown, turnover and fee comparisons, full-period summary and daily CSV | Include entry costs and show signed A minus B differences using unrounded values. |
| P4.5c · Diversification | Correlation heatmap, daily risk, diversification ratios and signed variance shares | Label full, stress, ordinary and trailing counts. Separate fixed-weight risk from scheduled trades. |
| P4.5d · [Independent checks](tests/dashboard-portfolio.test.cjs) | Hand examples, Decimal comparisons for every close, direct return calculations and offline [browser tests](tests/browser/README.md) | Reconstruct both exported paths. Exercise keyboard and touch controls in both themes. |
| P4.6 · Integration | Verified portfolio dashboard integrated into local main at `7ee7de9` | Keep the installed research page separate. |
| P4.7a · [Coverage](HISTORY_COVERAGE.md) | Ten per-fund XNYS targets, shared consecutive returns, gaps by fund and longest complete stretch | Run separately per capture. Investigate early starts and ticker changes. |
| P4.7b · [Providers](HISTORICAL_PROVIDERS.md) | Price, licensing, retention and API budget comparison | No purchase authorized. Confirm actual entitlement and expected coverage before committing funds. |
| P4.7c · [Action checks](HISTORY.md#reading-the-checks) | Cash and split reconstruction, separate backward-factor and price-only checks, and issuer cadence flags | Review each discrepancy. Missing evidence leaves action checks unverified. |
| P4.7d · [Snapshots](HISTORY.md) | Offline grouped Marilux and EODHD receipt imports, content-addressed originals, normalized panels and exact replay | Preserve separate vintages and replay after restore. Use `verify --current` for a read-only reassessment. No feed substitution. |
| P4.8a · Acquisition in progress | [Preserve and replay partial deliveries](HISTORY.md#incomplete-deliveries) separately | Verify each delivery independently with `history verify --staged`. Obtain paired daily exports and supporting evidence. Keep distinct retrievals separate. Secure one consistent ten-fund capture for qualification. |
| P4.8b · [Independent actions](HISTORY_EVENTS.md) | Reconcile dividends, splits and adjusted series across the ten-fund universe | Reconcile supported issuer workbooks with reviewed cash. Confirm independent coverage for every interval. Single-event notices cover only the named date. |
| P4.8c · [Quality dashboard](HISTORY_DASHBOARD.md) | Offline desktop and mobile view with per-fund gaps, dated discrepancies, volume and evidence IDs | Inspect verified coverage and staged files separately. Preserve dated reports privately. |
| P4.8d · [Automated qualification](HISTORY_QUALIFICATION.md) | Replay and check one snapshot, using the common window and verified evidence | Require PASS and a complete machine report. Keep unresolved exceptions blocked. |
| P4.8e · Pending qualification | Decide on a bounded comparison using real data | Resolve action evidence, dates, volume units and return differences in the intended window. Require independent reconciliation and a separate research decision before enabling any market study. |
| P4.9a · [Treasury](TREASURY.md) | On-demand annual curve and bill XML with replay | Review quote conventions, missing tenors and revisions before any use. |
| P4.9b · [Volatility](REFERENCE.md#inspect-a-volatility-file) | In-memory VIX and related CSV reader, tested with synthetic data | Confirm rights and validate an authorized sample before archiving or automating. |
| P4.9c · [ETF flows](FUND_FLOWS.md) | NAV, shares and conditional issuance estimates for five iShares funds | Investigate IWM and split units. Obtain evidence for the other five funds. |
| P4.9d · [Factors](FACTORS.md) | Daily US FF3 and FF5 import, verified replay and descriptive exposure estimates | Require matching dated returns and preserve vintage limitations. |
| P4.9e · [Alpaca](ALPACA.md) | Evaluated and deferred | Reopen only with a recent discrepancy and explicit rights for the intended processing and archive. |
| P4.9f · [Reference operations](REFERENCE.md#scheduled-checks-and-encrypted-recovery) | Mac Treasury collection, encrypted research restore replay, alerts and both health pages | Check the first weekday retrieval and subsequent vintage comparison. Monitor permitted manual imports separately. |

### P4.10 · Historical data readiness

| Workstream | Status | Follow-up |
|---|---|---|
| P4.10a · Integration | P4.9f merged and pushed at `cef67c9` | Keep the installed research pin separate. |
| P4.10b · [Coverage audit](HISTORY_COVERAGE.md#audit-a-snapshot-alongside-a-partial-delivery) | Replayed the snapshot and staged files, cross-checked original prices and gaps | Obtain one consistent ten-fund capture with retrieval records. Preserve incomplete deliveries separately. |
| P4.10c · [Withheld flows](FUND_FLOWS.md#investigate-withheld-intervals) | Reconciled individual dates and consecutive intervals to issuer receipts | Confirm share units and unusual jumps independently. These estimates stay outside price qualification. |
| P4.10d · [Independent actions](HISTORY_EVENTS.md#several-issuer-reports-for-one-dividend-history) | Partial. Added annual QQQ checks and provisional VNQ cash comparisons | Confirm actual VNQ ex-dates, missing cash periods, GLD distribution history and complete split ledgers for all ten funds. |
| P4.10e · [Qualification by ETF](HISTORY_DASHBOARD.md#qualification-by-etf) | Offline progress table with linked blockers, date spans, comparisons and staged price inventory | Refresh from pinned inputs after each delivery. |
| P4.10f · Live operations | Pending weekday evidence | Check both Treasury captures, comparisons to prior vintages and the encrypted restore. Inspect retry only if publication lags. |
| P4.10g · Final qualification | Blocked | Re-run [qualification](HISTORY_QUALIFICATION.md) when evidence is complete. Require a separate research decision before using any market inputs. |

### P4.11 · Acquisition and reconciliation

| Workstream | Delivered | Remaining evidence |
|---|---|---|
| P4.11a · Independent dividends | Added a [Vanguard distribution CSV check](HISTORY_EVENTS.md#source-workbook-checks) and distinguished scheduled ex-dates from confirmed cash matches on the dashboard | Confirm remaining VNQ dates and GLD distribution coverage through the requested close. |
| P4.11b · Split history | Reviewed all ten funds. Corrected the historical IWM source in [fund flows](FUND_FLOWS.md) | Require explicit coverage for intervals without events. Isolated notices and price ratios cannot certify a complete history. |
| P4.11c · Discrepancies | Reproduced the 34 differing amounts, two omissions and five SPY return flags from original files | Test the August 31 to September 4, 2007 price adjustments for IEF and TLT using independent cash. Retain the original flags. |
| P4.11d · [Batch review](HISTORY.md#review-several-deliveries-together) | Added separate staging, pinned replay, paired diagnostics and JSON or Markdown reporting | Reconcile new files after each delivery and retain the inventory IDs. |
| P4.11e · Prices | EODHD covers all ten funds from the later of September 10, 2003 and each fund’s target start through December 11, 2026. | Reuse archived data first. Consider a targeted TLT cash comparison only if existing evidence cannot answer it. |
| P4.11f · Operations | Pending first weekday | Verify the ten-fund daily receipt, Treasury observations and encrypted recovery under P4.10f. |

Keep P4.10g blocked until a consistent snapshot and independent action records meet the qualification requirements.

### P4.12 · First portfolio study readiness

| Workstream | Build or evidence | Handoff |
|---|---|---|
| P4.12a · Dataset release | Create and replay an approval receipt for a passing historical qualification report. Pin the capture, coverage, original evidence and reviewed report hash. | A full release ID can be checked against its exact snapshot and evidence. The release authorizes the dataset for consideration within its approved window. |
| P4.12b · Historical evidence | Confirm the remaining VNQ ex-dates and search for complete split intervals; reconcile each new paired delivery against the pinned snapshot. | The evidence report identifies positive events, supported date spans and unresolved gaps. Update qualification using a new consistent capture once the required files and issuer evidence are complete. |
| P4.12c · Portfolio runner | Save and replay a deterministic portfolio experiment on the synthetic fixture with fixed mandate, dates and costs. | Match the ledger hashes and summary metrics. A separate market adapter will need to verify the release and registered mandate before loading prices. |
| P4.12d · [Study protocol](PORTFOLIO_STUDY.md) | Compare one fixed allocation with SPY and an 80/20 SPY/BIL mix. Set dates, accounting and decision thresholds before scoring. | The owner records the protocol and prior exposure. Run the market comparison after the approved dataset and the market adapter are available. |

### P4.13 · Registered portfolio comparison

| Track | Implemented | Next check |
|---|---|---|
| P4.13a · [Scoped release](HISTORY_QUALIFICATION.md#qualify-a-study-window) | Pin a specific set of ETFs and two XNYS endpoints in the reviewed release. | Obtain one consistent SPY, IEF and BIL capture, with verified retrieval times and complete independent events. |
| P4.13b · [Action review](ACTION_REVIEW.md) | Reconstruct return conventions on each action date and replay linked reviews across deliveries. | Resolve the IEF September 2007 omission, SPY return flags and BIL share basis. |
| P4.13c · [Registration](MARKET_STUDY.md) | Bind the dated owner statements, protocol and approved release. | Owner reviews the draft and registers it when the data are eligible. |
| P4.13d · Market runner | Apply both entry costs to all four portfolios and independently reconcile every close. | Require exact replay from the registered inputs and original revision. |
| P4.13e · [Decision dashboard](STUDY_DASHBOARD.md) | Compare stress periods, recovery, rolling paths and full-precision decision inputs. | Interpret the replayed historical outcome before deciding on prospective observation. |

The separate ten-fund acquisition and operations checks continue. The [study](PORTFOLIO_STUDY.md) uses a fixed retrospective window. A synthetic rehearsal supplies engineering evidence only.

### P4.14 · Study readiness and robustness

| Track | Implemented | Next check |
|---|---|---|
| P4.14a · [Acquisition](HISTORY_ACQUISITION.md) | Scan paired Marilux downloads, check settings and retain actual receipt times. | Prepare one reviewed SPY, IEF and BIL delivery from a single New York day. |
| P4.14b · [Independent actions](EVIDENCE.md) | Audit gaps and conflicts before price acquisition. Check consecutive issuer reports. | Complete split evidence through the capture cutoff and validate cash against the selected prices. |
| P4.14c · [Discrepancies](ACTION_RESOLUTION.md) | Compare adjustment conventions, measure signed gaps and track each investigation across deliveries. | Follow up every open finding. A plausible convention leaves the qualification threshold unchanged. |
| P4.14d · [Readiness](READINESS.md) | Replay the selected evidence, approval or registration. Check the trend journal separately. | Resolve blockers before approval. Verify the exact registration before running. |
| P4.14e · [Robustness](STUDY_DASHBOARD.md#robustness-diagnostics) | Report rolling comparisons, daily capture and recovery using the same holdings and costs. | Read these descriptive metrics alongside the fixed decision after replay. |

### P4.15 · Historical evidence and live delivery

| Track | Checked December 13, 2026 | Remaining evidence |
|---|---|---|
| P4.15a · [Price acquisition](HISTORY_ACQUISITION.md) | The staged SPY, IEF and BIL pair covers 4,917 study sessions per fund. | Review the existing capture's provenance and settings. Preserve the December 11 study cutoff. |
| P4.15b · [Split history](SPLIT_HISTORY.md) | The verified weekly and supplemental receipts support 250 sessions without reported splits per fund. The issuer confirms one BIL reverse split. | Obtain explicit coverage for the remaining intervals and through any later capture date. |
| P4.15c · [Reconstruction](RETURN_RECONSTRUCTION.md) | Compared 250 recent adjacent returns per fund. The older September 2007 IEF adjustment fits price only. | Resolve source disagreements and missing split intervals before full compounding. |
| P4.15d · [Providers](PROVIDER_OPTIONS.md) | Free cross-checks corroborate the 14 payment dates. Historical action coverage and long-term retention remain the selection criteria. | Confirm coverage, lineage and treatment of empty responses before considering a purchase. |
| P4.15e · [Delivery verification](market/README.md#verify-delivery-from-the-pi) | Matched the live Pi export to a fresh encrypted restore, weekly warehouse rows, both pages and the monitor. Tested corrections and removed payments on synthetic captures. | Complete O1 and O2 on the first scheduled daily receipt and O3 on the second successful receipt. |

Keep all reports private. None of the five tracks authorizes portfolio scoring.

### P4.16 and P5 · Evidence and portfolio research

| Track | Available implementation | Next evidence |
|---|---|---|
| P4.16a · [Multi-source reconciliation](EVIDENCE_BATCH.md) | Check one price snapshot against each independent record and report unresolved intervals, conflicts, prices and return drift. | Repeat on the fresh three-fund delivery. Full history remains incomplete. |
| P4.16b · [Action rotation](collector/README.md#rotating-action-supplement) | Separate two-call supplement, shared quota, versioned receipts, restored replay and alerts. | Installed and restored December 13. Verify the first live IEF receipt, the full rotation and the following same-fund revision comparison. |
| P5.1 · [Allocation](ALLOCATION.md) | Constrained minimum variance, risk parity and equal-weight control. | Test sensitivity to bounds and estimation dates before proposing a study. |
| P5.2 · [Risk simulation](RISK_SIMULATION.md) | Joint block bootstrap and Gaussian log returns with separate recovery and unresolved-loss summaries. | Compare model sensitivity to horizons and calibration windows. |
| P5.3 · [Macro vintages](MACRO.md) | Import ALFRED period files and reconstruct inflation, unemployment and commercial paper spreads. | Acquire authorized files and validate vintage coverage before connecting any signals. |
| P5.4 · [Statistical checks](STATISTICAL_VALIDATION.md) | Paired block intervals, one-sided tests, Holm adjustment and parameter sensitivity. | Specify each family, benchmark and sample before evaluation. |

The December 13 P4.16a replay compared 250 raw closes each for SPY and BIL without a difference. Both retrieval times remain unknown. The pinned paired snapshot has no IEF series. The action records have 25 exact dividend conflicts and incomplete split coverage. Recheck these against the next delivery and preserve the current blockers.

The Pi's action timer follows the 18:15 primary job at 18:20 New York time. The initial restore, Pi export comparison, installed pages and action monitor passed with zero scheduled days due. The checks on December 14 and 15 must distinguish primary capture, the supplemental pair, backup, warehouse and alert outcomes.

The [integrated walk-forward example](RESEARCH_DEMO.md) uses only invented prices. These tracks leave trend-v1 archived and the proposed four-portfolio comparison unscored.

### P5.5 · [Offline research lab](RESEARCH_LAB.md)

| Track | Implemented | Remaining boundary |
|---|---|---|
| P5.5a · Optimizer | Compare 54 combinations of constraints, shrinkage and method. Compare fitted and sample risk shares at the same weights. | One synthetic training window. |
| P5.5b · Risk | Carry the selected weights into two scenario models. Count return and drawdown trade-offs against equal weight on matched paths. | One fixed horizon and calibration window. |
| P5.5c · Macro | Replay three decision dates with input vintages, revisions and missing values. | Invented releases only. |
| P5.5d · Statistics | Inspect sensitivity, intervals and Holm tests. Load each fixed portfolio in the optimizer. | One synthetic out-of-sample period. |
| P5.5e · Verification | Reconstruct block paths and paired intervals independently. Check 756 combinations and test desktop and mobile Chrome offline. | Mobile coverage uses emulation. |

Keep the research lab independent of historical qualification. A future historical version needs qualified inputs, a registered comparison and explicit approval for any reserved evaluation.

### P6 · [Portfolio stress tests](STRESS.md)

| Track | Implemented | Scope |
|---|---|---|
| P6.1 · Crisis scenarios | Equity crash, inflation shock and joint decline with gradual and front-loaded moves to the same asset endpoints. | Invented nominal shocks over 252 sessions. |
| P6.2 · Walk-forward testing | Refit using earlier closes and attribute net returns to eight actual holding periods. | 499 synthetic returns with next-close execution. |
| P6.3 · Allocation stability | Compare 18 settings per method for risk parity and minimum variance, including weight ranges and cap hits. | Sensitivity only. No parameter selection. |
| P6.4 · Trading costs | Inspect traded amounts and charges by fill, including commissions, spreads, slippage and delayed rebalances. | Illustrative rates and full fills. |
| P6.5 · Stress dashboard | Inspect recovery, time underwater and costs. Verify 456 paths with an independent ledger before export. | Offline Chrome with mobile emulation. |

Before using market observations, qualify the input period, document execution assumptions and register the comparison. The simulation leaves archived and reserved evaluations untouched.

### P7 · Portfolio evidence

| Track | Implemented | Remaining evidence |
|---|---|---|
| P7.1 · [Historical qualification](P7_QUALIFICATION.md) | Group conflicts by fund and session, then compare action terms on the same adjacent closes. | Repeat on the timestamped three-fund delivery. A small numerical difference cannot establish correct source terms. |
| P7.2 · [Performance attribution](P7_ATTRIBUTION.md) | Reconcile net gains to ETF moves, costs and benchmark differences on each execution path. | Dollar effects describe actual holdings. No inference about investment skill. |
| P7.3 · [Walk-forward confidence](P7_CONFIDENCE.md) | Count period wins, omit individual periods and resample paired daily gaps for both methods. | Inference conditions on the realized fits and each selected benchmark, cost and delay. |
| P7.4 · [Crisis replay](MARKET_STUDY.md#crisis-replay) | Preserve drift and trace contributions, local drawdowns and subsequent recovery over the three fixed study windows. | Historical replay requires the registered study. The demo uses invented positions. |
| P7.5 · [Portfolio dashboard](STRESS.md) | Compare allocations, shocks, contributions and uncertainty with the same selected assumptions. | Synthetic only. Historical receipts stay separate from exploratory comparisons. |

The December 13 review reproduced the earlier batch and grouped 30 fund-date incidents. There were 25 dividend conflicts and five additional SPY return dates. No incident had both adjacent prices and two usable action records. Obtain the missing IEF prices and dated SPY and BIL receipts, verify split history and investigate the unresolved amounts before seeking approval. Keep all original records.

On review, the 14 SPY and BIL cash discrepancies each changed daily returns by less than 0.001 bp under an explicit no-split assumption. The five older SPY gaps were within 0.007 bp of the backward adjustment under the same assumption. The other 11 cash comparisons lacked paired IEF prices. These are conditional diagnostics only. The study remains blocked.

### P8 · Portfolio sensitivity

| Track | First implementation | Limits and next evidence |
|---|---|---|
| P8.1 · [Historical pilot](HISTORICAL_PILOT.md) | Replay pinned deliveries and issuer records with field-level discrepancies. | Exercise with a complete three-fund delivery. EODHD remains a comparator. |
| P8.2 · [Price sensitivity](P8_SENSITIVITY.md) | Bound changes to wealth, maximum drawdown and the return gap between two long-only buy-and-hold mixes. | Keep evidence flags separate from conservative bounds. |
| P8.3 · [Refit dispersion](P8_REFIT.md) | Refit on paired histories and count joint return and drawdown improvements. | Vary block length and seed before interpreting sensitivity. |
| P8.4 · [Tax lots](P8_TAX_LOTS.md) | Trace distributions, trading charges, sales and hypothetical liquidation. | Invented rates and fixed share orders only. |
| P8.5 · [Matched comparison](STRESS.md#matched-portfolios) | Compare all four portfolios and inspect refitted versus frozen outcomes under six settings. | Synthetic pretax paths only. The tax demo remains separate. |

### P9 · Historical evidence and operations

| Track | Implemented | Remaining evidence |
|---|---|---|
| P9.1 · [Dataset qualification](P9_AUDIT.md) | Replayed the three-fund pilot and three separate receipts covering ten ETFs. | Obtain timestamped paired SPY, IEF and BIL histories and independent action coverage. The study is blocked. |
| P9.2 · [Price reconciliation](P9_PRICE_EVIDENCE.md) | Checked both endpoints of opposite daily moves and separated printed prices from inferences. | Authenticate official closes, corrections and share units before resolving disputes. |
| P9.3 · [Action accounting](P9_ACCOUNTING.md) | Compared ex-date and payment-date reinvestment and tracked unpaid amounts. | Resolve two BIL payment dates and verify split and no-split periods before relying on the paths. |
| P9.4 · [Audit dashboard](P9_DASHBOARD.md) | Compared ten ETFs, three receipts and pilot blockers in an offline view. | Obtain second-source comparisons for TLT, VNQ and two GLD dates. Regenerate from pinned evidence. |
| P9.5 · [Operations](market/README.md#verify-delivery-from-the-pi) | Matched the live export, encrypted restore, weekly warehouse, pages and monitor. | Verify O1–O3 on the first two live daily receipts. Inspect action supplements and review flags separately. |

The December 13 common-window replay found all 49,170 expected price rows. Of 39,334 comparable closes, 1,012 differed by more than one basis point. All 33 opposite moves remain open. The 81 economic return flags were consistent with a backward adjustment convention. This evidence provides no study approval. Preserve the three original captures and the separate longer histories.

### P10 · Research command center and study verification

| Track | Implemented | Remaining evidence |
|---|---|---|
| P10.1 · [Pilot refresh](P10_REFRESH.md) | Compare timestamped pairs with a fixed EODHD pilot, separating capture cutoff from study end. | Review original completion records and settings for the existing SPY, IEF and BIL pair. |
| P10.2 · [Payment and split evidence](P10_ACTIONS.md) | Check issuer workbook context, secondary dates and explicit split coverage. | Two BIL dates remain disputed. Issuer records support only one of 14,748 fund-sessions for splits. |
| P10.3 · [Discrepancy impact](P10_IMPACT.md) | Measure per-fund return, drawdown and volatility gaps, with distinct price and adjusted comparisons. | Seven complete price comparisons and two adjusted pairs. Retain incomplete histories and disputed prices for investigation. |
| P10.4 · [Study execution](P10_COMMAND_CENTER.md#decision-workflow) | Check a selected input, verify eight ledgers before publication, then replay and confirm the decision. | Rehearsed on synthetic data. Real execution awaits qualification, owner approval and registration. |
| P10.5 · [Command center](P10_COMMAND_CENTER.md) | Combine historical evidence, a fresh preflight and the dated operational report in a private offline page. | Regenerate after the next paired delivery and first two scheduled daily sessions. |

### P11 · Treasury study evidence and daily delivery

| Track | December 13 findings | Next evidence |
|---|---|---|
| P11.1 · [Historical qualification](P11_EVIDENCE.md) | Replayed the legacy pairs and separately checked all 4,917 raw IEF closes. The staged Marilux CSV omits one IEF distribution. A raw price gap nearly offsets the modeled cash effect. | Investigate the paired IEF finding against original market evidence. |
| P11.2 · [Issuer evidence](P11_ISSUER.md) | Combined records cover 10,082 of 14,748 split checks for Marilux. Only one has two publishers. Both BIL payments remain under review. | Seek earlier SPY split history and BIL event notices. Keep issuer-only coverage separate. |
| P11.3 · [Price episodes](P11_PRICES.md) | Of 394 episodes across 1,474 daily price gaps, 73 ended more than 1 bp apart. | Verify the disputed EEM and SPY closes and seek dated IEF price evidence. |
| P11.4 · [Daily operations](P11_OPERATIONS.md) | Matched the Pi export, restore and warehouse, including 13 tracked observations after updating the Mac checker. | Verify the first two scheduled sessions on December 14 and 15. |
| P11.5 · [Decision brief](P11_EVIDENCE.md) | Rebuild per-fund checks and review the selected qualification, approval and registration. Current study blocked. | Replay after the new paired delivery. A reviewed dataset and owner registration are required before execution. |

### P12 · Three-fund evidence and independent research verification

| Track | December 13 findings | Next evidence |
|---|---|---|
| P12.1 · [Paired price capture](HISTORY_ACQUISITION.md#check-the-shared-inventory) | Verified a staged three-fund pair through December 11. Five of six CSVs repeat earlier content. The December 14 download was canceled. | Use EODHD for routine collection. Check existing deliveries and outstanding requests before targeted verification. |
| P12.2 · [Corporate actions](P12_ISSUER.md) | SPY unit movements reconcile in all 20 fiscal years, including five net changes checked against comparative tables. Identified BIL’s historical CUSIP. | Obtain explicit coverage for 4,666 SPY split intervals and original evidence for both 2008 BIL payments. |
| P12.3 · [IEF prices](P12_PRICES.md) | A public archive agreed with EODHD within half a cent at all 45 disputed closes. The September 4, 2007 Marilux adjustment differs from cash reinvestment by −39.6422 bp. | Seek original market records. No corrections applied. |
| P12.4 · [Live delivery](market/README.md#verify-delivery-from-the-pi) | Two live checks matched the weekly export, encrypted recovery, warehouse, monitor and both pages. The offline backup audit matched 141 reservations across 40 historical batches. Checked receipt continuity against an earlier live report. The installed Mac helper still uses protection version 2. | December 14 and 15 at 19:55 New York time, check service times, receipts, IEF then QQQ, and all 14 second-session comparisons. Upgrade the Mac helper to protect future research receipts. |
| P12.5 · [Independent study arithmetic](P12_NUMERICAL.md) | Matched 792 synthetic portfolio closes. Checked prices, indices, timestamps, zero allocations and all rolling comparison fields. | Repeat the study replay on a qualified, approved and registered dataset when available. |

The [retrospective engine](RESEARCH.md) and [Treasury protocol](MARKET_STUDY.md) retain their own eligibility rules. Operational checks and public corroboration do not qualify a price history.

### P13 · Warehouse references and first study readiness

| Track | December 13 findings | Next evidence |
|---|---|---|
| P13.1 · [Reference screen](P13_WAREHOUSE.md) | 47 captures across 38 ETFs reconciled. BIL, GLD and IEF are reference candidates. | Review seven flagged core receipts. Keep 28 sector and industry histories diagnostic. |
| P13.2 · [Adjustment reconciliation](P13_ACTIONS.md) | Restoring provider cash to ex-date units reproduced 14,751 pilot adjustments within half a quoted step. | Obtain explicit SPY split coverage and two BIL payment notices. Check the IEF paired return independently. |
| P13.3 · [Warehouse integration](P13_WAREHOUSE.md#pin-a-fixed-window) | Pinned three complete 4,917-session references. Replayed the original objects and retained the SPY receipt blocker. | Repeat qualification after the paired primary arrives and review the scoped findings. |
| P13.4 · [ETF explorer](P13_EXPLORER.md) | The offline page shows 562 missing fund sessions, 905 flags and nine comparisons across overlapping deliveries. | Refresh on a new verified warehouse vintage. |
| P13.5 · [Treasury readiness](P13_STUDY.md) | Eight synthetic ledgers and 24 crisis attribution and recovery cases checked independently. Private preflight remains blocked. | Recheck the paired release, then seek owner review only if qualification passes. |

### P14 · Research data integrity and study operations

| Track | December 13 findings | Next evidence |
|---|---|---|
| P14.1 · [Paired snapshot](P14_OPERATIONS.md) | Imported and replayed the three-fund pair. All 4,917 sessions present. All funds blocked. | Recover original completion evidence and resolve action gaps. |
| P14.2 · [Disputed closes](P14_PRICES.md) | Two IEF closes favor EODHD at published precision. Three SPY closes remain ambiguous. | Seek authenticated venue records for IEF first. |
| P14.3 · [Corporate actions](P14_ACTIONS.md) | Only the September 2007 IEF distribution permits an unchanged adjustment factor. | Resolve SPY split coverage and both 2008 BIL payment notices. |
| P14.4 · [Rebalancing uncertainty](P14_UNCERTAINTY.md) | Isolated two IEF resets that account for most of the monthly terminal spread ceiling. | Repeat with any verified quote or action changes. |
| P14.5 · [Operations dashboard](P14_OPERATIONS.md) | Matched the live Pi export to encrypted recovery, warehouse and both pages. Checked the original capture notes. | Check December 14–15 scheduled receipts and revision comparisons. |

## Who works where

| Role | Write area for this sprint | Handoff |
|---|---|---|
| D · Data | `market/health.py`, `market/health.css`, `market/test_health.py` | Coverage states and offline examples. Agree on missing source fields with the integrator before changing a shared schema. |
| V · Verification | New `tests/browser/` suite and its test-only dependencies | Reproducible command, independent assertions and failure evidence |
| Q · Quant | New examples under `tests/fixtures/` and a separate `tests/dashboard*.test.cjs` file | Hand calculations, units and rounding tolerances before reviewing rendered values |
| I · Integration | Shared dashboard assets, CLI, verifier, acceptance tests, documentation and merge | One clean revision, test results, skips, deployment and rollback instructions |
| H · Owner | Private records, installed copies and decision log | Access, recovery, research decisions and sign-off |

Use one base commit and isolated branches or disjoint paths. The integrator owns shared interfaces and merges. The verifier defines expected behavior from the protocol before comparing the quant’s values. Resolve disagreements before merging. Each assignment returns its diff, command, result, residual risk and any influence on a research choice. Allow one draft and two repair passes. With two workers, run D and V first, then Q alongside integration preparation. With one, write the expected cases first. Only synthetic inputs enter development. No credentials, protected data, paid calls or standing agents.

## Paper observation

**S3** follows the recorded outcome.

| H2 outcome | H3 · First eligible opportunity | H4 · Reconciliation and exit |
|---|---|---|
| Blocked, invalid or no owner `finish` | No paper target. Keep fixtures separate. | Preserve failure evidence. If later authorized, account for elapsed scheduled misses. |
| Valid `archive` or `inconclusive` with `finish` | One operational rehearsal only | Reconcile the first timely target and close. If the first two scheduled opportunities both lapse, record both misses and close without a replacement. |
| Valid `extend_paper` with `finish` | Use the sealed schedule and actual carried holding | Reconcile before each new commitment. Include unchanged targets, missed decisions and held returns. Close only after covering elapsed weeks and pending fills. |

Follow the [weekly cycle](PROTOCOL.md#weekly-paper-cycle) and [paper commands](README.md#paper-observation) on the frozen checkout. Use the primary grouped pair. Commit Saturday 08:00 through Sunday 18:00 New York time. Reconcile late evidence without inventing a trade. Preserve corrections separately. Record overdue misses after the deadline. A Pi receipt does not commit a target.

- **V3 · Rehearsal passed.** Repeat the synthetic restore and missed-week drills after relevant changes.
- **D3 · On exception.** Reproduce the issue with invented rows and review the source contract. Preserve the original decision. Material changes need a separate freeze.
- **I5 · Recovery.** After the first paper cycle, verify the encrypted snapshot and restore privately into an empty directory. Replay the ordered chain, locate a failed run and confirm the copy cannot issue commitments. If no series starts, use the last valid research run for recovery.

## Day 42 review

Keep a private weekly record starting with H0. Use one row per week even during a delay. Record elapsed opportunities, timely decisions, misses, unresolved marks, revisions, provider and maintenance minutes, total time, spend, backup status and any change in the choice versus the passive alternative. Link the evidence or record why it is absent.

**H5 · Review even if blocked.** Continue only if a replayable result changed a concrete decision or ruled out a costly action. A useful rejection counts. For an active series target at least five timely commitments per six elapsed opportunities and median maintenance ≤15 minutes. Show the actual numerator and denominator. With no opportunities, report that explicitly. Simplify after two maintenance weeks over 30 minutes, any week over five total hours or a repeated missed cutoff. Without decision value, stop infrastructure work and cancel unnecessary renewals.

## One extension at most

For S5 choose one branch at H5. Keep ongoing observations within the same attention budget. Most weeks should require no code changes. Plan at most one integration review per week.

| ID | Trigger and parallel assignments | Join and stopping rule |
|---|---|---|
| S5A · Maintain | Rule merits paper observation and operations work. The owner keeps the frozen log. Verification checks the clock and costs after environment changes. | At week 12 review eligible weeks, drift, missed exits and cash costs. Leave functioning code alone. |
| S5B · Repair data friction | Coverage or rights fail, handling exceeds 15 minutes three times or two avoidable misses occur in six eligible weeks. Fix the cause first. Data and verification test units, returns, events, liquidity and targets on synthetic cases. | The owner checks existing EODHD overlap and unresolved differences. Apply the [purchase criteria](DATA.md#when-to-change-feeds) before requesting any spend. Reject failed parity. If accepted, start a new frozen series and retain both histories. No cross-feed stitching. |
| S5C · Change question | A closed ETF study left a specific company forecast worth testing. The owner explains why a forecast might beat last year’s same-quarter margin. Independently map source fields, define the error and test an invented amended filing. | Reuse the existing journal. The owner freezes a single forecast with a dated source passage and baseline before public results. At release score both against the first reported value. Keep later revisions separate. Stop at a memo if provenance or the decision is weak. |
| S5D · Close | No justified work. The owner records the reason. The integrator documents recovery if needed. | Settle pending marks, verify recovery and cancel unused renewals. Record which Pi and Mac jobs still serve a separate purpose. Retire unneeded jobs and their alerts together, retaining negative findings. |

S5C requires a new specification before implementation. Separate forecast accuracy from valuation, investment thesis and realized returns. Do not turn one forecast into a performance claim. No broad equities database is required for this branch.

## S6 · Long-run review

- **Quarterly.** The owner reviews observed costs, drawdowns, missed decisions and discrepancies against the frozen assumptions. Reproduce exceptions with synthetic data. Restore to an empty directory and replay a run. Check dependency changes in isolation. Archive every change with its reason. Preserve the original series.
- **Before the last scheduled weekend.** [Freeze creates 52 opportunities](src/quantlab/release.py). At the preceding quarterly review, decide whether to close or design and verify a prospective continuation. The current CLI has no schedule extension command. Preserve the original schedule and test the boundary for duplicate or skipped weeks. Without an approved continuation, reconcile and stop at the boundary. Separately, extend and test the [collector calendar](collector/generate_calendar.py) and date guards before 2029 if still operating.
- **At each paper anniversary.** Apply the rejection and opportunity checks to paper results alone. Close on economic rejection. Require at least a year, more than one distinct adverse episode, a recovery and no unresolved process failures before even opening a risk review. Sparse evidence stays inconclusive. Continue only with a written reason and another review date.
- **Possible later handoff.** If the evidence warrants review, the quant documents capacity, tax sensitivity, concentration, loss limits and stop scenarios. An independent reviewer challenges failure modes. The owner must separately authorize any capital, risk plan and execution project. Outside capital also needs a separate professional, licensing and operational review. None is part of this build.

**Completion test.** From a clean checkout and a private restore, the owner can reproduce the last verified result, locate a failure, reconstruct a week as it was known and shut down without losing evidence. Use a synthetic week if paper observation never began.

## Weekend dependencies

These were the original build dependencies. The initial estimate was 380–760 agent minutes with a 160–320 minute longest chain. See `git show ba7f8d5:ROADMAP.md` for the detailed historical plan.

| Milestone | Dependency and recorded handoff |
|---|---|
| S0 · H0, I0 | Dated prior, rule, rival, thresholds, access, private storage and shared interfaces |
| S1 · D1, Q1, V1, I1 → I2 → H1 | Parallel import, ledger, independent examples and CLI. Integrated synthetic checks, bounded development, replay and owner decision. |
| S2 · D2, Q2, V2, I3 → I4 | Revision checks, stresses, failure tests and paper records. Compare the replayed candidate to H1 on the identical snapshot, including decisions, fills, costs and passive paths. |
| S2 · H2 | Freeze completed at `3ad80b7`. Follow the [private state](#historical-decision) for any remaining steps. |

## P15 research workflow

P15.1–P15.4 are implemented and reviewed on `codex/p15-workflow`. The combined baseline passed the full offline suite, with the Linux export test run separately on the Pi. Review commit `f52d1c1` passed 38 targeted Python tests and six Chrome configurations. The December 14 evidence replay blocked both historical studies. [Workspace guide](P15_WORKSPACE.md)

| Workstream | What the review established | What carries forward |
|---|---|---|
| **P15.1 · Workspace** | A common review can support two different readiness states. Evidence links retain the selected question on desktop and mobile. | Use separate next actions and verify each link against the study’s source IDs. |
| **P15.2 · Designer** | Drafts round-trip through the registration validator. Equivalent decimal formats produce the same plan. The Treasury protocol and registered plans stay read-only. | Give any changed assumptions their own proposal and bind approved drafts to the exact qualification and release. |
| **P15.3 · Integration** | Shared fixtures let interface work progress in parallel after both runner handoffs were defined. Archive tests covered swapped releases, changed evidence, missing registrations, corrupted ledgers and single-credit dividend accounting. | Use the shared lifecycle cases for future runner changes. Retain independent qualification, approval and replay checks for each route. |
| **P15.4 · Results** | Q1 uses its unrounded 5 bp decision and a separate 15 bp sensitivity case. Q2 can replay exactly while the price paths disagree on the direction of drawdown relief or growth cost. A tie on only one path also warrants review. | Keep Q2 in `REVIEW` until the direction agrees on both paths and the runner clears review. Preserve the original receipt, and compare portfolios within the same return convention. |
| **P15.5 · Reliability** | Mac backup version 3 passed the upgrade, rollback rehearsal and encrypted restore. Both study runners passed isolated encrypted recovery tests, including Treasury issuer evidence and all eight ledgers. | Close [O1–O3](ROADMAP.md#live-collection-checks) using scheduled evidence. Use the [recovery audit](collector/backup/README.md#restore-and-replay-a-study) on the first completed study’s backed-up receipt and its original inputs. [Operations record](P15_OPERATIONS.md) |

Track engineering verification, operational delivery and completed research questions as distinct milestones. Count a historical question only when it meets the [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress). Use the same timing record across three distinct studies, including failed attempts. Review the first recurring burden after two studies and select the automation after three completions using hands-on time and frequency. Compare the result with the original evidence on replay.

## Wave 1 completed

Commit `09de3e8` passed 278 targeted tests in a clean checkout. The [combined study review](STUDY_REVIEW.md) reproduced the archived qualification and preflight. The private bundle contains checksummed reports for Q1 (SPY/IEF/BIL) and Q2 (SPY/BIL).

| Workstream | Available now |
|---|---|
| [Provenance](HISTORY_ACQUISITION.md#recover-transfer-evidence) | Validate reviewed receipts and check recovered completion times against each ZIP’s earliest observed copy. Recheck a replacement plan against the archive before spending free quota. |
| [Split verification](SPLIT_HISTORY.md) | Report unsupported dates, flagged receipts and conflicting events. Reject extracted price files reused as issuer evidence. |
| [Corporate actions](P14_ACTIONS.md) | Rank cash differences by economic impact and check the full adjustment path even where amounts agree. |
| [Study readiness](STUDY_REVIEW.md) | Replay both qualification paths, generate scoped follow-ups and rehearse the decision rule on invented prices. |

## Lessons from the first audit

| Observation | Lesson for future checks |
|---|---|
| The December 13 Marilux delivery repeated five of six price CSVs. Only adjusted IEF added new data. Both original three-fund ZIPs still lack exact transfer times. | Check the exact study scope in the archive before any export. For a new request, record the missing evidence, how the proposed delivery would supply it and how to capture a verifiable receipt. [Acquisition guide](HISTORY_ACQUISITION.md#check-the-shared-inventory) |
| The 4,666 SPY sessions share one coverage gap. Issuer NAV and both price series support continuity, and the five return flags on the long EODHD receipts fit dividend adjustment. A complete eligible independent action record is still missing. The same NAV audit reproduced BIL’s known reverse split. | Seek one dated, eligible SPY trust-unit action history spanning the gap. Preserve the NAV and price cross-checks as corroboration. Use BIL’s known split as a positive control for candidate action feeds. [Split review](SPLIT_HISTORY.md#closing-the-gaps) |
| IEF’s missing payment changes the reconstructed one-day fund return by 39.65 bp. The other 19 amount differences fit quoted precision and each changes a single-day return by at most 0.0043 bp. Five of 268 raw close differences affect ex-date reinvestment under common issuer cash. | Prioritize cash, opening and ending prices, trade or reinvestment dates, and observations that could move drawdown across the study threshold. Preserve the other findings and apply the study’s policy to the remaining path. [Cash reconciliation](P14_ACTIONS.md) · [Price review](P14_PRICES.md) |
