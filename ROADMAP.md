# QuantLab roadmap

**16 December 2026 · P16**

1. **Grow the recoverable EODHD archive while paid access is available.** Data owns collection, recovery and quality. Measure how many complete histories survive a restore each day.
2. **Run backtests on the archive we already have.** Research owns the path from a saved dataset to a portfolio comparison that replays offline. Start on the last verified checkpoint while the next batch downloads.

[Assignments](#current-handoff) · [Dataset handoff](#dataset-handoff) · [Scorecard](#scorecard) · [Next milestones](#next-milestones) · [Study decisions](#from-evidence-to-the-first-result) · [Operations](#live-collection-checks) · [Verification](#verify-the-combined-build-offline)

## Current handoff

**Start D1, D3 and D4 alongside R1.** After R1 supplies examples, Data builds D5 while Research develops R2, R3 and R4 independently. R5 uses the first real export. Research can test the engine while collection recovers, and Data can add histories while a comparison replays.

### Data agent

| ID | Status | Work and dependency | Evidence to close |
|---|---|---|---|
| P16.D1 | Active | Identify why a download window stops. Check backup freshness, Mac availability, Pi connectivity, provider responses and storage. | Reconcile the interrupted group to the ledger and saved receipts. A simulated failure reports a specific reason and the next safe action. Preserve uncertainty for earlier incidents. |
| P16.D2 | Planned | Use D1 to recover from transient failures. Measure time lost to sleep before moving any work to the Pi. | Test interrupted writes, loss of connection, stale backups and process restart. Resume missing jobs once safe, charge uncertain attempts and prove a saved response cannot be requested twice for the same job. |
| P16.D3 | Active | Keep acquiring during D1–D2. Prioritize incomplete histories and the [coverage queue](#acquisition-priorities). | Verify net growth in restored complete histories across two consecutive closed windows. Report actual pace, the limiting factor and the coverage achievable by the cutoff. |
| P16.D4 | Active | Extend the existing [automated batch review](WORLD_SCREEN.md#run-the-batch-review-automatically) on each verified checkpoint. | Separate new coverage from changed findings. Account for partial, rejected and empty responses. Rebuild twice with identical results and zero unrelated changes. |
| P16.D5 | Planned | After R1, publish a read-only export using D4 evidence and the [existing cleaned dataset](WORLD_SCREEN.md#group-the-findings-and-replay-a-cleaned-dataset). | Research can load one real panel and explain one rejected panel. Restore the selected source records and regenerate identical rows after the live database advances. |

### Research agent

| ID | Status | Work and dependency | Evidence to close |
|---|---|---|---|
| P16.R1 | Planned | Specify the [dataset handoff](#dataset-handoff) with Data. Provide small valid and failing examples first. | Producer and reader agree on schema, dates, units, return method, exclusions and digest. Reject a changed input or incompatible version. |
| P16.R2 | Planned | After R1, turn the initial coverage query into an eligibility scanner. Develop alongside R3 and R4. | Search by instrument and dates. Show the common window, missing sessions, action flags and reasons for each exclusion. Reconcile counts against D5. |
| P16.R3 | Planned | After R1, adapt the [portfolio engine](RESEARCH_ENGINE.md) to exploratory EODHD inputs. | Run buy and hold and periodic resets on the same panel with explicit entry and trading costs. Reconcile holdings, cash, fees and returns for a dividend and a split. |
| P16.R4 | Planned | Prototype a comparison in the [workspace](P15_WORKSPACE.md) from R1 examples. Connect R2 and R3 when ready. | Choose funds, dates, weights, benchmark and schedule. Display coverage, costs, wealth, drawdown and limitations. Save and reopen the same run. |
| P16.R5 | Planned | With D5, R2 and R3, independently verify the [first comparison](#first-backtest). Finish before expanding the interface. | A second calculation agrees on trades and metrics. Restore inputs, configuration and receipt from encrypted backup and reproduce the ledger and output hashes offline. |

**P16 exit.** Data verifies interruption recovery, sustained collection and a recoverable export. Research reproduces the ten-year comparison from that export. The interface can advance to P17 after R5. If collection misses its forecast, publish the shortfall and prioritize the remaining queue while research continues on the verified subset.

## Who works where

This file sets priorities and assignments. Data maintains the D rows and operates the Pi, quotas, jobs, archive, database, backups and cleaning rules. Research maintains the R rows, coordinates shared interfaces and integration, and owns analytics, the dashboard and study records. Use [data conventions and sources](DATA.md#research-findings) for research assumptions. The [research agenda](RESEARCH_AGENDA.md) holds question designs. [Development history](DEVELOPMENT_HISTORY.md) records completed work.

Work in separate branches. Update the relevant row with status, evidence and the next dependency when it changes. Use **Planned → Active → Verified → Merged** for code. For an operational check, record the verified window. Mark blocked work with a retry condition. Verify deployed jobs against actual deliveries separately from code tests. Keep raw data, credentials, receipts and detailed logs private.

The owner reviews usage rights, formal study releases, prior exposure and decisions to run. Budget three hours of weekly review plus up to two exception hours. Purchases, renewal, publication and use of capital are separate decisions.

## Acquisition priorities

1. Protect the scheduled core feed and preserve dated active and delisted directories. Finish missing price, dividend and split responses for started histories. Prioritize US ETFs, then US stocks, including inactive listings in both groups.
2. Expand to international developed and emerging markets with dated venue, currency and identity checks. Use the London, Toronto and Xetra samples to choose the first additional calendar. Prioritize indices, FX and other available series when a named comparison needs them.
3. After each UTC window, rank remaining work by research coverage gained per reserved unit and storage cost. If projected throughput falls short, finish the most useful panels first. Preserve deferred jobs and reasons. Revisit capacity or renewal before the earlier of the actual access cutoff and **10 January 2027 UTC**, the exclusive local policy expiry.

The [paid ledger](collector/README.md#paid-subscription) allows 500 reservation slots and 80,000 reserved call units per UTC day across jobs. The [worldwide job](HISTORIAN.md#recurring-acquisition) allows 54,000 units, up to 300 endpoints per group. Count interrupted groups conservatively. Honor provider stops, scheduled allocations, backup checks, the 50 GiB free-space floor and restore and growth margins. Revisit a limit when measurements show it constrains recovered throughput.

## Dataset handoff

**Research defines the format and Data publishes the export.** Reuse the [SQLite receipts and DuckDB projection](WORLD_DATABASE.md). Pin one version per run. Read the last verified export while a writer is active. A new checkpoint gets a new manifest.

- **Provenance.** Record schema version, source vintage, receipt count and digest, projection identity, source receipt and row references, calendar, screening and correction versions, exclusions and output hash. Keep the originals available for replay.
- **Identity and dates.** Include instrument, dated symbol and venue mapping, currency, quote and share units, expected sessions, actual observations and listing bounds. Distinguish economic date, known publication time and receipt time. Mark unknowns.
- **Prices and actions.** Retain raw and vendor-adjusted prices, cash distributions, splits and quality findings. Declare the return convention. Apply each distribution and split once. Keep distinct same-day payments. Reject ambiguous identities, duplicate bars, invalid prices, unexplained required gaps and unresolved material actions for the affected use.
- **Feedback.** Research returns a failing example with affected dates and decision impact. Data tests a general rule against separate examples, publishes a versioned correction or quarantine and preserves the earlier release. Research reruns affected comparisons and records what changed.

## First backtest

**Proposed engineering check.** Compare an initial 80% QQQ / 20% BIL portfolio held throughout with the same starting weights reset quarterly, from the 31 December 2015 close through 31 December 2025. Both appear in the ten-year screen. Confirm the joint panel first. Freeze starting cash, fees, slippage, execution timing and the benchmark before inspecting returns. If a required observation fails, record the gap and select another complete pair by coverage before scoring.

Verify a small hand-calculated example before the full panel. Use vendor-adjusted close ratios for the initial exploratory path and check the implied returns against raw closes and events. Explain differences in adjustment convention before interpreting residuals. Compare ending wealth, maximum drawdown, recovery, turnover and total costs. Report open drawdowns. These two surviving funds provide a test of accounting and usability. Record overlapping exposure before any subsequent formal study.

| Use | Entry and permitted conclusion |
|---|---|
| **Explore · planned** | A versioned EODHD-only panel can support a labeled retrospective comparison after the use-specific checks pass. Expose remaining limitations and log trials. Keep exploratory artifacts ineligible for formal registration. Use the archive directly, without a Marilux download. |
| **Validate** | Use the [existing qualification policy](RESEARCH_POLICY.md), independent evidence, exact owner approval, dated registration, study-specific execution and replay. A structural screen alone provides no release approval. |
| **Observe** | After separate approval, freeze a prospective paper protocol, signal times, risk limits, stale-data handling and review horizon. Rehearse recovery before starting. |

## Scorecard

| Measure | Dated baseline | Update and decision |
|---|---|---|
| Acquisition | On 15 December UTC the collector reserved 327 units, saved 196 responses and completed 65 histories. All 196 replayed and restored. The provider or transport stop left 131 units without saved responses. | Data records attempted units, responses saved, completed price, dividend and split sets, imported and restored counts, elapsed time, downtime by cause, disk growth and backup lag per [closed window](HISTORIAN_FORECAST.md#daily-window-report). |
| Pace | After that window, 975,173 known history endpoints remained over 25 eligible days, requiring 39,007 saves per day. Two directories were pending. | Recalculate remaining endpoints divided by remaining eligible UTC days, rounded up. Compare with actual saved endpoints per elapsed day, including zero days. Track recovery separately. |
| Coverage | The restored 21,133-response checkpoint held 9,046,032 price rows. The preliminary US ETF screen found 2,269 one-year, 1,032 five-year and 510 ten-year candidates through 2025. | R2 reports candidates and eligible panels separately. Reproduce the screen below, publish exclusion counts and track incremental coverage by venue and active or delisted status. |
| Research | Two descriptive Treasury studies reproduced from backup. The first verified portfolio result remains open. | Research times first run and replay, counts distinct completed questions and tracks hands-on review separately from compute and waiting. After three completed studies, automate the most expensive repeated step. Review outcomes together after ten. |

A complete history has all three responses for the same market, code and vintage. Track empty responses and quality failures separately. Count a recovered history after replay from the verified backup.

The preliminary screen used worldwide vintage `2026-12-13`, screen v2, one addressable US listing per code, an ISIN, USD, ETF classification and a mapped NYSE, NYSE Arca, Nasdaq or BATS venue. Each candidate had `SCREENED` status, exactly one row per expected XNYS session, positive raw and adjusted closes and no extra dates. The windows include the opening close on 31 December 2024, 2020 or 2015 and end on 31 December 2025. This retrospective coverage filter selects survivors. Historical universe tests also need dated membership, exits and delisting proceeds.

## Next milestones

Use the [field and replay requirements](DATA.md#checks-by-research-use) when a new use needs additional evidence. Continue daily collection and recovery across phases.

| Phase | Data agent | Research agent | Evidence to advance |
|---|---|---|---|
| **P17 · Interactive backtesting** | Publish incremental coverage and affected-run reports. | Finish R4, saved variants, benchmark comparisons, attribution and desktop and mobile checks. | Reopen a saved comparison after an archive update and reproduce its original result. |
| **P18 · Portfolio studies** | Close evidence gaps for one exposure at a time. | Compare gold, Nasdaq concentration, international equity, duration or rebalancing with matched controls. Explain the drawdowns that drive each result. | Reproduce the first qualified comparison from backup, then reach three distinct questions. Negative results count. |
| **P19 · Systematic rules** | Supply dated eligibility, delistings, publication times and revisions. | Test one momentum or volatility rule against a reproduced passive control. | Freeze trials, costs and chronological folds. Fit on past observations and trade only at the next eligible fill. |
| **P20 · Robustness** | Audit sensitive observations and independent sources. | Test parameter stability, crises, execution delays, spreads, turnover and matched exposure. | Reconcile out-of-sample results by fold and investigate dependence on a single period or assumption. |
| **P21 · Paper observation** | Monitor timely inputs, outages and revisions. | Record scheduled signals, orders, observed fills, cash, drift and missed decisions. | Separate prospective approval, recovery rehearsal and review at the frozen horizon. |
| **P22 · Advanced research** | Assess dated fundamentals, macro vintages, alternative data and [contract samples](DATA.md#futures-and-options-pilots). | Evaluate factor models, forecasting, tax-aware optimization or machine learning for a named decision. | Demonstrate incremental value against a simple control and justify rights, storage and cost before wider acquisition. |

## From evidence to the first result

Formal ETF work can proceed as soon as evidence clears. Choose by readiness before seeing returns. Use the [release paths](DATA.md#choose-the-correct-release-path), [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress) and [encrypted recovery audit](collector/backup/README.md#restore-and-replay-a-study). Keep the original dates and review decisions for each route.

| Study | State and condition to reopen |
|---|---|
| 2025 gold or Nasdaq | **Blocked.** The scoped SPY and BIL references cover all 251 closes. Check the archive before requesting a matched SPY/BIL/GLD/QQQ pair. Verify the transfer method, both settings and two completion records in the eligible window. Check source independence and qualify each three-fund scope separately. Use the first eligible study, gold on a tie. |
| 2025 international equity | **Blocked.** Resolve EFA dividend precision, receipt and split evidence before spending an export. |
| Original Q1 and Q2 | **Blocked.** Recheck the [long-window evidence](STUDY_REVIEW.md) on new receipts or action coverage. The [Treasury protocol](PORTFOLIO_STUDY.md) and [fixed allocation workflow](RESEARCH.md) have separate approvals, price conventions and replay checks. |
| BIL/IEF reserve | **Parked by owner direction.** Preserve the [original scope](RESEARCH_AGENDA.md#treasury-reserve-fallback). Reconsider only on owner direction with reviewed transfer and split evidence. |

## Live collection checks

All times below are New York local unless marked UTC. Use existing receipts and [backup status](collector/backup/README.md#daily-coverage-and-revisions). Check the [daily plan](collector/README.md#daily-ten-etf-archive) offline with `python3 -I -B collector/daily.py --plan`. Keep receipt IDs, snapshot IDs, manifest hashes and timestamps in the private operations log.

| ID | When | Evidence required to close |
|---|---|---|
| **O1 · Capture** | First scheduled daily session, Monday 14 December 2026 from 18:15 | One completed receipt and index, ten distinct ETF bar series through the expected session and four additional action responses for SPY/BIL. Match the 14 planned primary calls, separate supplement and actual retries to the shared quota ledger for that UTC day. Empty action responses are valid. |
| **O2 · Recovery and delivery** | After O1, at the first successful Mac refresh | Match the restored receipt hash to the Pi evidence. Confirm the verified collector snapshot matches the warehouse manifest. Query [the same manifest](market/README.md#query-one-version) using `sources_at` and `bars_at` with daily cutoffs just before and at completion. Expect zero daily sources before the first receipt, then 14 from that single receipt and ten symbols on the session. Confirm status, alerts and both pages reflect the same coverage. |
| **O3 · Revisions** | After the second successful daily capture | Compare overlapping observations to the previous complete daily receipt, even across a gap. Confirm the earlier cutoff still returns the original values. Record revision counts including zero. Use a synthetic correction and a removed payment to prove detection if live data is unchanged. |

**Launch evidence.** The December 14 baseline passed. The December 15 encrypted replay covered 14 comparisons and flagged 16 price fields across ten ETFs. Review the differences and verify publication, alerts and live continuity separately. For the 19:55 Eastern checks on December 14 and 15, check the [timer and service timestamps](P11_OPERATIONS.md) and [compare the Pi export](market/README.md#verify-delivery-from-the-pi) to the Mac restore. Save each report separately. On the second check, use `--previous-live` with the first report to confirm receipt continuity.

- **December 14.** Expect the first daily baseline and the 18:20 [IEF supplement](collector/README.md#rotating-action-supplement). `WAITING` for revisions is normal. A null change count means no completed comparison. Zero means all checks ran without changes.
- **December 15.** Expect 14 primary comparisons and QQQ if IEF completed. Keep the two supplemental calls separate from warehouse sources. Require live scope, `VERIFIED` and a verified launch comparison to mark the launch successful. A later pair can demonstrate recovery while the original miss stays recorded.
- **Ongoing.** Review flagged observations even after successful delivery. Check all eight supplemental funds over the rotation, then two action comparisons on each fund’s next receipt. Track these separately from the two-day launch.

**Failure handling.** The Mac backs up at minute 35, checks alerts at 10 and 40 and refreshes pages at 45 while logged in. Allow catch-up on wake. A session missing at 18:35 may still arrive before 23:50 UTC. Distinguish a late Mac check from a missing Pi receipt. Preserve failed or interrupted attempts, never restart a started batch and never backfill a missed decision. A verified backup can contain a failed collection. Keep the incident open until the affected layer passes and retain any historical gaps.

**Open data review.** Track the initial two SPY volume and eight cash differences against the [original reference](market/README.md#open-the-pages). Record affected dates, units, size, revised observations, supporting evidence and impact on targets or liquidity. Rounding is a hypothesis. Loss of overlap leaves a finding unresolved. Keep the moving [weekly comparison](collector/backup/README.md#data-quality) separate. Refresh its primary reference only from eligible paper evidence. The eight additional ETFs have bars in the primary batch. Their action receipts rotate separately under P4.16b. Do not infer complete distribution histories or add them to the frozen rule.

**Recovery and capacity.** Verify separate access to both recovery passwords without putting them in project files. Both devices share a location. At the first weekly review measure export size against the [512 MiB limit](collector/backup/README.md#operation), growth per capture, available space and restore time. Recheck at day 42 and quarterly. If the limit could be reached before the next review, prioritize a tested migration with replay and rollback. Never prune protected history to pass a check.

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

For P0 integration use the [browser setup](tests/browser/README.md) and run
`python3.13 -I -B verify.py --browser` with Playwright on `NODE_PATH`. This adds
the desktop and touch-emulation checks in both themes to the same verification.

Check the named skips in the output before claiming full coverage. The encrypted
restore drill needs Restic. The Pi export drill needs Linux, GNU tar and flock.
On the Pi, run the following in a matching checkout to cover the Mac skip.

```sh
(cd collector/backup && python3 -B -m unittest -v test_pipeline.ExportUnitTests)
```
