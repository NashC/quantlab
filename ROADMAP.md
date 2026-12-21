# QuantLab roadmap

**P53 Research · 20 December 2026**

[Data](#data-agent) · [Research](#research-agent) · [First backtest](#first-backtest) · [Scorecard](#scorecard) · [P17–P53](#next-milestones) · [Formal studies](#from-evidence-to-the-first-result) · [Operations](#live-collection-checks)

## Current handoff

| Priority | Owner | Start now | Finish when |
|---|---|---|---|
| **1. Make the most of paid EODHD access** | Data | Keep the collector running. Account for missed hours, interrupted groups and recovery lag after each UTC window. | Two consecutive windows each add restored histories and pass reconciliation. Quantify what will fit before expiry and prioritize any shortfall. |
| **2. Backtest the existing archive** | Research | Review [P53 fixed reserves](P53_FIXED_RESERVES.md). | Verify encrypted recovery and integration. Measure how much the fixed versus scaled growth gaps depend on particular years and trading costs across the entire grid. Keep SIP acquisition contingent on access and retention rights. Track RSP and sector issuer evidence separately. |

**Parallel work.** Data continues monitoring acquisition and has verified the D5 handoff. Research can build on the [offline comparison](README.md#inspect-the-exploratory-workspace) while Data measures the next closed acquisition window. Keep the fixed example as a regression test for P17.

### Data agent

| ID | Status | Deliverable | Acceptance check |
|---|---|---|---|
| P16.D1 | Active | Distinguish lost operating time, backup waits, Pi connectivity, provider errors and disk stops. | Each new stop records the last confirmed job, reserved units, saved receipts and next safe action. Preserve unknown causes on old incidents. |
| P16.D2 | Verified | Use D1 evidence to improve recovery under the [collector rules](HISTORIAN.md#recurring-acquisition). | Simulate a restart before dispatch, after a partial write and after the final write. Avoid duplicate downloads. Reconcile uncertain delivery before resuming and preserve the full reservation. |
| P16.D3 | Active | Track the [acquisition priorities](#acquisition-priorities) during D1–D2. | Close each window against the ledger, archive, projection and restore. Apply the [pace decision](#pace-decision) even on days with zero intake. |
| P16.D4 | Active | Run the [batch review](WORLD_SCREEN.md#run-the-batch-review-automatically) on verified checkpoints. | Separate new coverage from revised findings. Count missing, empty and rejected records. Rebuild corrections twice with identical results and zero unrelated changes. |
| P16.D5 | Verified | Preserve one versioned [export and quality snapshot](WORLD_SCREEN.md#group-the-findings-and-replay-a-cleaned-dataset) for R1. Confirm backup coverage with Research. | After the live database advances, restore the pinned receipts and quality evidence privately. Rebuild the same export, verify its hash and pass it to R5. |

**Data checks, December 16.** The [operating-time report](HISTORIAN.md#diagnose-lost-collection-time)
attributes 15 h 12 min of available time on December 15 UTC to the terminal
provider or transport stop. Its underlying cause is unknown. D1 and D2 passed
restart tests for unissued, partially written and fully written groups. Both
recovery workers were upgraded during the scheduled break. The Pi probe and
restored-ledger audit passed at 25,633 receipts. The 09:42 Eastern restart
saved the next 300 jobs in order. All 300 receipt hashes, row counts and intake
flags matched replay. The [pace report](HISTORIAN_FORECAST.md#compare-closed-recurring-windows)
reconciled 327 linked units, 196 receipts and 65 restored histories for December 15.
December 16 UTC delivered 16,800 endpoints and 5,600 complete histories.
All 56 Pi reservations matched. The last 300 locally requested units reached
the Pi during the backup break and had no reservation. Keep venue expansion
on hold. The first two windows averaged 8,498 saved endpoints against 39,933
needed per remaining window at that close. D4 published the 21,733-receipt review and
replayed the BNE control. Both published bundles passed the new consistency checks.

**Recovery, December 17 UTC.** The 30-second dispatch margin is installed
on the Mac. The prior 300 jobs arrived first in order. Collection resumed
after two backup breaks. A separate paid transport stop at 02:46 UTC left
135 of the last 300 responses saved. All 7,800 reserved units stay charged.
The [recovery audit](collector/backup/README.md#verify-an-interrupted-history-group-while-the-mac-keeps-collecting)
matched 7,635 new receipts, including 2,545 completed histories, to the ledger.
Replay and encrypted recovery covered 45,568 receipts. Leave the 165 unsaved
jobs for the next eligible day. Track backup delays when the scheduled study
check holds its research lock during database maintenance.

**Acquisition uptime, 16 December.** The collector and research checks
finished at 16:13 and 16:50 UTC on opposite sides of the 16:35 deadline.
A fresh backup passed both checks before the normal 17:00 restart.
The [backup catch-up](collector/backup/README.md), [readiness wake](HISTORIAN.md#readiness-wake-for-the-v3-daily-worker)
and [AC sleep guard](HISTORIAN_UPTIME.md) were installed afterward. Keep one
Mac writer. Pi storage and independent restore coverage are insufficient for
a full migration. Compare the next powered window with the previous windows
using the [acquisition dashboard](HISTORIAN_DASHBOARD.md). Check actual
power availability, wait durations, saved endpoints and restored sets before
attributing any gain. The current implementation keeps backup and intake
serialized. Overlapping unverified writes remain out of scope.

**Pi acquisition pilot, disabled.** The [pilot and independence plan](PI_ACQUISITION.md#removing-the-hourly-mac-dependency)
describes the ownership fence, encrypted transfer rehearsal and remaining
backup requirements. The Pi passed a synthetic encrypted recovery exercise
for the queue, cursor, ledger and receipts. Keep the Mac as sole live writer.
Test the [R2 pilot](PI_ACQUISITION.md#cloudflare-r2-standard-pilot) with
a separate reader, then prove independent hourly verification, recovery of
the research base and a complete offline rebuild before any switch.

**D5 handoff.** The first private QQQ/BIL v2 bundle uses the 21,133-receipt
checkpoint. After the live projection advanced, a fresh projection from the
encrypted source restored the same dataset, quality snapshot and manifest.
A separate [backup check](WORLD_SCREEN.md#pin-and-recover-an-exploratory-handoff)
restored all four bundle files, including source recovery evidence, byte for byte.
R1 accepts the original handoff directory and independent manifest hash offline.
R2 applies reviewed exclusions before checking a named window. R3 checks
daily and cumulative agreement with one consistent adjustment convention.
R5 owns recovery of the original run and comparison of both ledger hashes.

### Research agent

| ID | Status | Deliverable | Acceptance check |
|---|---|---|---|
| P16.R1 | Merged | Read the existing v2 export using the [dataset handoff](#dataset-handoff). Start with one valid example and deliberate failures. | Accept the real two-fund format. Reject changed bytes, a mismatched quality report, unsupported versions and mixed checkpoints. |
| P16.R2 | Merged | After R1, check the selected pair and dates first. Extend the same checks to search the archive. | Report exact common sessions, exclusions, unresolved events and reasons per instrument. A missing price or action response prevents scoring the affected comparison. |
| P16.R3 | Merged | After R1, convert raw prices and actions to the [engine's inputs](RESEARCH_ENGINE.md#accounting). | Pass hand-calculated dividend, split, drift and two-leg cost examples. Reconcile the proposed comparison without changing the formal study runner. |
| P16.R4 | Merged | Publish a [private comparison](P15_WORKSPACE.md#inspect-a-saved-etf-comparison) from the R1 fixture or verified local ledger. | Show the source, assumptions, warnings, wealth, drawdown, turnover and costs. Blocked inputs show a reason and no score. Expand controls in P17. |
| P16.R5 | Merged | Verify the [first backtest](#first-backtest) from the D5 handoff and both original run receipts. | Reconcile trades and metrics independently, then reproduce the recorded hashes offline from encrypted backup. Track local success and recovery separately. |

**Research checks, 16 December.** R1–R3 merged at `b70bc88`. At `f20b2aa`, the R4 page passed desktop and mobile checks for the comparison and blocked inputs. The [R5 verifier](P15_WORKSPACE.md#reproduce-the-first-exploratory-comparison) independently reconciled both local receipts. At 17:38 UTC it restored all ten protected files from the encrypted research vault and reproduced both ledger hashes and the complete result hash. At `2cacd58`, a vault-only replay reproduced both ledgers without reading the live packages. The private attempt log retains separate local and recovery proofs.

**P17 Research merged at `d0decef`, 16 December.** R4 and R5 merged at `98e45b4`. The [interactive studio](P15_WORKSPACE.md#interactive-etf-backtesting) supports US ETF search, independent benchmark and portfolio settings, date checks, fees and replay of saved comparisons. At `ab90427`, the original QQQ/BIL ledgers and every summary field matched on both the 21,133-response handoff and the 37,933-response local archive. The studio reopened the original pin while the later archive was active. The later checkpoint listed 9,045 searchable ETFs before date and eligibility checks. A synthetic update test also rejected a stale selection before scoring. Keep P17 Data’s incremental coverage and affected-run reporting separate from these Research checks.

**P18 exploratory comparisons, 16 December.** All three [fixed ten-year comparisons](P18_PORTFOLIOS.md) replayed from the encrypted backup. Review both peak-to-trough losses and matched 252-session returns. The hourly check separates collection health from historical eligibility and flags changes against each study's last successful run. All six windows include 2025, which is now seen. Independent corporate-action evidence, approval and registration are still required for the formal milestone. Keep BIL/IEF parked.

**P18 merged at `daddfea`, 17 December.** P19.1–P19.5 use the [strategy workflow](P19_STRATEGIES.md). Evaluate momentum first. Volatility targeting was deferred to a separate P20 trial. Measure changes in exposure and trading costs before attributing drawdown differences to timing. The P18 period is already seen. No formal release or prospective claim follows.

**P19 merged at `ef7bca2`, 17 December.** The momentum result, plan and P18 inputs replayed from a single verified encrypted snapshot. P20.1–P20.5 now freeze the separate volatility trial alongside exposure controls and fixed parameter and execution scenarios. Treat a full-period exposure match as a retrospective diagnostic. Preserve the negative findings and original settings. Only separately approved future observations can supply new evidence on unseen dates.

**P20 merged at `1ff6051`, 17 December.** One encrypted research snapshot reproduced both trials and all 22 comparison rows. Both original rules trailed their hindsight exposure controls in ending wealth. That comparison cannot prove a prospective timing benefit.

**P21.1–P21.5 · [Paper observation rehearsal](P21_OBSERVATION.md).** Freeze the synthetic monthly schedule, validate paired deliveries by receipt time, record decisions and misses, reconcile simulated fills against a passive account, then review and recover each exercise. Both rules reproduced all three delivery cases in disposable encrypted storage. Verify both original result digests together from a [retained research snapshot](P21_OBSERVATION.md#recover-both-exercises-from-the-retained-research-backup). The outage deliberately leaves an open order. No live series has been approved or started. Keep BIL/IEF parked.

**P21 merged at `6a5fcce`, 17 December.** The retained Pi research snapshot reproduced both synthetic exercises, all 36 decisions and six ledgers. The deliberately unresolved March fill stayed pending.

**P22.1–P22.5 · [Forecast comparison](P22_FORECAST.md).** Start with one fixed alternative to the existing volatility forecast. Freeze the methods and decision rule, reconstruct both estimators, compare errors over complete monthly holding periods, audit portfolio outcomes after costs and replay the offline report. Reuse the current private archive. Reconsider new data or more complex models only for a specific remaining decision.

**P22 merged at `bed7f1f`, 17 December.** The comparison passed the retrospective screen and reproduced from encrypted storage. Omitting 2020 materially reduced the ending wealth gap. This observation motivated P23.

**P23.1–P23.5 · [Forecast diagnostics](P23_DIAGNOSTICS.md).** Verify the original paths, separate average exposure from timing and costs, resample paired differences, measure concentration and compare matched declines, then replay the offline report. Use the [reviewed version](P23_DIAGNOSTICS.md#december-17-review) for monthly counts and [verify encrypted recovery](P23_DIAGNOSTICS.md#verify-encrypted-recovery). Treat these as follow-up checks on one historical sample. Keep BIL/IEF parked.

**P23 merged at `e9cbfbc`, 17 December.** Both diagnostic versions reproduced from the same encrypted snapshot. The revised counts exclude rounding ties. Omitting the three best months reduced the 5 bp advantage from 5.48% to 0.44%.

**P24.1–P24.5 · [Forecast transfer](P24_TRANSFER.md).** The original comparison reproduced from [encrypted storage](P24_TRANSFER.md#verify-encrypted-recovery) on 17 December. SPY replicated and only QQQ passed the screen against the slower forecast. Keep the passive comparison visible when weighing drawdown reduction against lost growth. Require independent balance checks and full integration verification before merge. Keep BIL/IEF parked.

**P24 merged at `73f3ee8`, 17 December.** Both dashboard revisions and all 24 ledger hashes reproduced from encrypted storage. The QQQ forecast gave up wealth versus passive holding while reducing maximum drawdown.

**P25.1–P25.5 · [Fixed allocations](P25_ALLOCATIONS.md).** The original result and 96 account hashes reproduced from [encrypted storage](P25_ALLOCATIONS.md#verify-encrypted-recovery) on 17 December. At both costs, 70% GLD and 50% EFA matched or beat the recent forecast on growth and drawdown. SPY had nine trade-offs at each cost. QQQ had seven. The revised dashboard also reproduced from a separate encrypted snapshot with identical inputs, all eight comparison digests and all 96 ledger hashes unchanged. P25 merged and pushed at `597cc41` after 1,630 Python tests across Mac and Pi, 29 JavaScript tests and 77 Chrome checks passed.

**P26.1–P26.5 · [Annual allocations](P26_ANNUAL.md).** At `e937b44`, the walk-forward test used the prior three years to select each January weight. At both costs, only GLD improved both growth and drawdown versus the forecast. Keeping the first weight produced greater wealth for all four ETFs and the same maximum drawdown for SPY, QQQ and EFA. GLD had a shallower loss with annual updates. The [encrypted restore](P26_ANNUAL.md#verify-encrypted-recovery) at `c643939` reproduced all 24 decisions, 32 accounts and the dashboard. These six years were previously seen. Keep all results exploratory and BIL/IEF parked.

**P26 merged and pushed at `c1ec0d6`, 18 December.** The revised calculation reproduced the original results and all decisions from encrypted storage. Annual SPY and EFA allocations reduced drawdowns in all five years after 2020 versus the first weight. Both full-period losses still date to March 2020. All 1,652 Python tests across Mac and Pi, 29 JavaScript tests and 83 Chrome checks passed.

**P27.1–P27.5 · [Diversified portfolios](P27_MULTI.md).** Screen twelve ETFs as one fixed group. Compare equal weighting, inverse volatility and risk parity using the same 20% BIL reserve. Separate the impact of changing holdings from the impact of changing weights. Preserve both cost scenarios, all stress periods and data warnings. BIL/IEF stays parked.

**P27 local verification, 18 December.** All twelve ETFs passed the exploratory screen with 28 warnings in total. At 5 bp the equal-weight account reduced maximum drawdown from 27.34% for monthly 80/20 to 17.47%, with lower ending wealth. Risk parity reduced it further to 15.91% and again gave up wealth. The same ordering held at 15 bp. The [encrypted replay](P27_MULTI.md#verify-encrypted-recovery) at `f26f679` reproduced the 72 decisions, all ten accounts and the offline report. These tests use previously seen data and the same surviving instruments across methods.

**P27 merged and pushed at `f8867da`, 18 December.** Independent checks of all monthly targets, variance shares and return windows reproduced the original results. Encrypted recovery also verified the revised dashboard. All 1,674 Python tests across Mac and Pi, 29 JavaScript tests and 89 Chrome checks passed.

**P28.1–P28.5 · [Equity allocations](P28_EQUITY.md).** Compare five equity levels from 40% to 80%, with SPY alone and a five-fund equity basket. Retain 20% in BIL and compare with P27 controls. Check monthly capture, wealth and drawdowns at both costs. Keep BIL/IEF parked.

**P28 integrated, 18 December.** In 2020–2025, the SPY equity sleeve had greater ending wealth and a smaller maximum drawdown than the five-fund equity basket at all five matched equity weights and both costs. At 5 bp, 60% SPY with 20% diversifiers and 20% BIL earned 10.60% annualized with a 21.80% maximum drawdown. Monthly 80% SPY and 20% BIL earned 12.57% with a 27.34% drawdown. These are descriptive comparisons on previously seen history. The [encrypted replay](P28_EQUITY.md#verify-encrypted-recovery) at `8c068ad` reproduced the 24 accounts, including six exact P27 controls, and the revised dashboard. Full integration passed on that revision. The Linux export check passed separately on the Pi.

**P29.1–P29.5 · [Longer history](P29_HISTORY.md).** The original 12 ETFs covered all 4,529 closes from 2 January 2008 through 31 December 2025. P29 keeps all holdings across calendar boundaries. The 2020–2025 interval includes the return on positions held at the end of 2019. P28 starts from cash in 2020.

**P29 integrated, 18 December.** At `079b17b`, local and encrypted replay reproduced all 24 accounts and the offline report from the same nine study files. SPY produced higher returns and smaller maximum drawdowns than Broad at all five weights and both costs across 2008–2019 and 2020–2025. SPY led in 14 of 18 calendar years for each pair. At 5 bp the 60% SPY allocation earned 7.97% annualized with a 35.50% drawdown over 18 years. Monthly 80/20 earned 9.27% with a 43.51% drawdown. The longer sample highlights how a six-year comparison can understate losses. Results remain exploratory given surviving funds, overlapping samples, single-provider action gaps and adjustment warnings. Keep BIL/IEF parked.

**P30.1–P30.5 · [Dynamic portfolios](P30_DYNAMIC.md).** Freeze three primary rules and one shorter lookback for each before scoring. Use 148 prior closes from the same archive to initialize the first 2008 decision. Compare all six variants and five fixed controls at both trading costs, with 216 month-end decisions and next-session fills. Keep trend-v1 archived and BIL/IEF parked.

**P30 integrated, 18 December.** Full verification passed at `87793a0`. On this revision the private run, replay and encrypted restore agreed on the decisions, 22 accounts and dashboard. Four P29 controls matched at each cost. No new provider requests were needed. The first collector export failed during backup. Both jobs passed on retry before recovery.

**What to investigate next.** At 5 bp, 126-session relative momentum and monthly 60% SPY with 40% BIL each earned 7.40% annualized after rounding. Their maximum drawdowns were 16.85% and 34.03%. Relative momentum fell to 6.88% annualized at 15 bp. At 5 bp, shortening the lookback to 63 sessions produced 5.33% annualized and a 27.94% drawdown. Volatility targeting at 63 sessions earned 7.47% with a 22.68% drawdown and averaged 64.58% in SPY. The SPY trend filter at 126 sessions earned 6.42% with a 27.34% drawdown. All results are retrospective.

**P31.1–P31.5 · [Robustness](P31_RESILIENCE.md).** Integrated at `473cc8b` after full verification. Encrypted recovery restored seven inputs and receipts and reproduced all 56 account histories, statistical results and HTML. Eight control and strategy histories repeated from P30 matched exactly. Across three nearby lookbacks at 5 bp, volatility targeting earned 7.07%–7.47% annualized with 20.38%–24.72% maximum losses. Relative momentum earned 4.93%–7.40% with 16.41%–25.51% losses. Quarterly execution increased the primary relative momentum drawdown from 16.85% to 28.23%. All nine pointwise intervals for annualized log return differences against the fixed controls included zero. No reliable growth advantage was established.

**P32.1–P32.5 · [Downside and recovery](P32_DOWNSIDE.md).** Merged at `5e6c864` after full integration. Encrypted recovery restored nine files and reproduced 21 histories. Direct compounding independently checked loss frequencies and quantiles. Relative momentum spent 911, 590 and 699 sessions below peak in the longest episode for 105, 126 and 147 sessions respectively. Losses of at least 30% occurred in 7.8%, 3.7% and 22.2% of the corresponding resamples. These historical frequencies depend on the lookback and resampling method.

**P33.1–P33.5 · [Loss sensitivity](P33_TAILS.md).** Integrated at `fcdebe2` after direct compounding checks, full verification and encrypted recovery of 11 files, 21 accounts and 54 paired comparisons. The 30% loss frequency ranged from 1.35% to 3.70% for 126-session relative momentum and 18.85% to 22.85% for 147 sessions. These results informed P34.

**P34.1–P34.5 · [Momentum blends](P34_BLEND.md).** Integrated at `6aa21d0` after full verification. Encrypted recovery restored 11 files and independent index-based accounting checked all 24 scenarios. The three-lookback blend earned 5.99% annualized with a 17.70% maximum loss. Removing one horizon changed maximum loss by up to 3.39 percentage points. P35 uses the same archive.

**P35.1–P35.5 · [Annual selection](P35_CHRONO.md).** Integrated at `4a84d29` after independent calculations, encrypted recovery of 13 files and full verification of 18 paths and 45 selections. Annual switching beat the blend on growth in three of five windows. Its 0.25 percentage point annualized edge over the 126-session rule disappeared with a one-close delay. These dates were previously inspected.

**P36.1–P36.5 · [Momentum across markets](P36_GENERAL.md).** Integrated at `3eb904e` after full verification and encrypted recovery of all three datasets and 12 eligible accounts. Switching lagged the country control and improved growth with a larger loss in real assets. US sectors remain blocked.

**P37.1–P37.5 · [Risk controls](P37_OVERLAYS.md).** Integrated at `8b7f3f0` after full verification and encrypted recovery of 13 files and 12 account histories. The BIL filter improved growth and maximum loss in real assets but reduced growth in country funds. The same groups feed P38.

**P38.1–P38.5 · [Portfolio mix](P38_MIX.md).** Integrated at `3616881` after independent checks of 27 paths, encrypted recovery of 15 files and full integration verification. The mix reduced maximum loss by 3.27 percentage points and lagged diversified growth by 0.62 points annually. BIL exposure rose from 19.99% to 28.22%. P39 tests the reserve effect.

**P39.1–P39.5 · [Matched benchmarks](P39_MATCHED.md).** Integrated at `c6d6bef` after full verification and independent replay of all 30 paths from 23 recovered files. Fixed 30% BIL beat the original mix on growth and maximum drawdown. Against the same monthly BIL targets, growth leads in the original and bond baskets disappeared at 15 bp. Equity styles remain blocked on RSP.

**P40.1–P40.5 · [Trading costs](P40_FRICTION.md).** Integrated at `0f75370` after full verification and independent replay of 36 paths from 25 restored files. Quarterly trading reduced costs but worsened mix growth and drawdowns in both baskets at 5, 15 and 30 bp. The simple 30% BIL control grew slightly faster quarterly.

**P41.1–P41.5 · [Selective rebalancing](P41_BANDS.md).** Integrated at `8104c93` after full verification and independent replay of 24 paths from 27 restored files. The 20% threshold improved full-period bond growth and drawdown at all three fees, but reduced drawdown in only two of five windows at 5 bp. Original basket growth fell at 5 bp.

**P42.1–P42.5 · [Bond sensitivity](P42_BOND_CHECK.md).** Integrated at `cc5910a` after full verification and independent replay of 60 paths from 29 restored files. At 5 bp removing AGG, LQD or TLT individually erased the 20% threshold’s growth edge. Excluding 2022 left a drawdown tie at every fee.

**P43.1–P43.5 · [Bond trading costs](P43_FEES.md).** Integrated at `fc6d9dc` after full verification and independent replay of 25 paths from 31 restored files. The threshold’s growth lead over monthly trading came from modeled savings. It beat the quarterly 80% equal control on growth at 5 bp and lagged at 15 bp. Actual execution costs remain unverified.

**P50.1–P50.5 · [Missed resets](P50_MISSED_RESETS.md).** Recalculating later decisions restored a small lead after missing the February 2022 bond reset at a one-session delay. At five sessions only two of 46 bond paths beat monthly resets. These are historical sensitivities.

**P51.1–P51.5 · [Downside weighting](P51_DOWNSIDE_WEIGHTS.md).** Missing one reset cost at most 3.62% of ending wealth in the tested histories. In a separate comparison, inverse downside weights reduced both drawdowns and growth in all six cases. Local replay passed.

**P52.1–P52.5 · [Matching downside risk](P52_DOWNSIDE_MATCH.md).** At all three delays scaled equal weights had higher growth and smaller drawdowns in bonds. Downside weights led on both measures globally. Local replay passed.

**P53.1–P53.5 · [Fixed reserves](P53_FIXED_RESERVES.md).** Fixed 50% and 60% BIL in bonds and 40% globally improved growth and maximum drawdown versus P52 scaled equal weights at all delays. The 40% global control won only two of five windows. Local replay passed.

**P49.1–P49.5 · [Reset influence](P49_RESET_INFLUENCE.md).** Encrypted recovery and integration at `4a667d6` verified three episodes and 351 single omissions. Reverting the autumn 2024 bond decisions left a small growth lead at one session. Skipping February 2022 reversed it. These overlapping comparisons measure historical sensitivity only.

**P48.1–P48.5 · [Threshold feedback](P48_THRESHOLD_FEEDBACK.md).** Encrypted recovery and integration passed at `52ef0ac`. Replaying the six revised accounts confirmed the five-session bond reversal. The one-session improvement over the frozen schedule came from a single shifted reset. The global rule trailed monthly growth at every delay.

**P47.1–P47.5 · [Delayed execution](P47_EXECUTION_DELAY.md).** Encrypted recovery and integration verified 21 account paths at `d0aa8b7`. With decisions held fixed, delaying orders by five sessions reversed the bond threshold’s annualized growth advantage. Global threshold growth trailed monthly resets at every tested delay. Retrospective only.

**P46.1–P46.5 · [Two-date pilot](P46_QUOTE_PILOT.md).** The two dates cover 160 orders and 1.74% to 5.54% of each portfolio’s gross trading. Encrypted recovery and integration passed at `18fb063`. Neither date was queried. Treat both as engineering checks only.

**P45.1–P45.5 · [Quote plan](P45_QUOTE_PLAN.md).** Encrypted recovery and full integration passed at `35c3278`. Local replay reproduced 4,860 ETF dates for 8,349 orders across seven portfolios. None has an observed quote. Check the [source review](P45_SOURCES.md) before acquisition. Preserve the 1,620 earlier gaps separately.

**P44.1–P44.5 · [Liquidity evidence](P44_LIQUIDITY.md).** Encrypted recovery and integration passed at `ddd28ac`. Local replay matched all 3,580 modeled orders to prior volume. The threshold rule fell behind the 80% equal portfolio between 13.68 and 13.69 bp of assumed cost. No observed quotes or fills were supplied. No prospective approval. Keep BIL/IEF parked and trend-v1 archived.

## Who works where

Data owns the D rows, acquisition, quota, Pi and Mac jobs, source records, quality rules and backup operations. Research owns the R rows, integration, backtests, analytics and study records. Research supplies failing examples with dates and impact. Data publishes a versioned correction or quarantine. Research reruns affected comparisons and retains the original results.

This file sets priorities. Work in separate branches. Update the relevant row when status changes, with a revision or dated check and next dependency. Use Planned, Active, Blocked, Verified or Merged. Record a retry condition for blocked work. Keep credentials, raw data and detailed receipts private. Track code integration and live delivery separately.

The owner reviews usage rights, formal releases, priors and decisions to run. Budget three hours of weekly review plus up to two exception hours. Renewal, purchases, publication and use of capital are separate decisions. [Research agenda](RESEARCH_AGENDA.md) · [Development history](DEVELOPMENT_HISTORY.md)

## Acquisition priorities

Protect the scheduled core feed and preserve dated active and delisted directories. Complete started price, dividend and split sets where eligible. Prioritize US ETFs and US stocks, including inactive listings. For international expansion, use the London, Toronto and Xetra samples to check identities, venue calendars and currency units. Prioritize FX and benchmark series when a specific comparison needs them.

The [paid ledger](collector/README.md#paid-subscription) allows 500 reservation slots and 80,000 reserved units across jobs per UTC day. The [worldwide worker](HISTORIAN.md#recurring-acquisition) allows 54,000 units in groups of up to 300. Its local policy expires **10 January 2027 at 00:00 UTC**. Use the earlier of that cutoff and actual access expiry. The [forecast](HISTORIAN_FORECAST.md#interpret-the-result) defaults to a 182-slot scenario. Record the modeled slots separately from the live ledger.

### Pace decision

After each [closed window](HISTORIAN_FORECAST.md#daily-window-report), divide remaining known history endpoints by remaining full eligible UTC days and round up. With zero days left, report the outstanding queue. Compare with mean **saved history responses per elapsed window**, counting zero days. Show the last two windows alongside the cumulative rate. Pending directories can increase the workload.

| Signal | Data action |
|---|---|
| Below pace with quota available | Break down lost time and failed groups first. Measure active transfer speed separately from whole-day throughput. If Mac sleep repeatedly costs hours, test an always-on worker with the same quota ledger, backup checks and single-writer protection. |
| Below pace even at sustained capacity | Estimate the shortfall by cutoff. Prioritize complete usable panels per unit and per GiB. Reconsider a limit only if it demonstrably binds and recovery keeps up. |
| Imports or restores fall behind | Identify the oldest unverified receipt and its next scheduled check. Honor freshness stops, the 50 GiB floor and restore and growth margins. Count restored histories only after replay. |
| A dispatch is uncertain | Keep the reservation charged. Follow the worker's same-day stop. Reconcile the exact saved prefix before requesting missing jobs in the next eligible window. |

## Dataset handoff

**Use the existing [cleaned export](src/quantlab/world_clean_dataset.py) as the boundary.** R1 reads a fixed private file. D5 publishes it with its matching quality snapshot after replay. If the [live projection](WORLD_DATABASE.md) is busy or newer, use the previous verified bundle with its date visible. Never splice vintages or silently substitute a newer run input.

- **Data records** the schema, source vintage, receipt count and digest, projection identity, source rows, screening and correction versions, exclusions and output hash. Preserve raw and adjusted prices, separate same-day actions, split terms and rejects.
- **Research records** the requested symbols and dates, listing identity, venue, units, calendar, action assumptions, quality decisions, configuration, code revision and locked environment. Store the run receipt and ledger hashes with the input references. Verify that backup actually covers these objects.
- **Eligibility** requires a unique identity, compatible units and one usable close for every expected session. Flag uncertain trading dates, unexplained gaps, invalid quotes and ambiguous cash or split terms. Distinguish a missing endpoint from a received empty list. Treat absence of a reported event as a single-provider assumption in exploration. Preserve the export's `research_authorized=false`.

## First backtest

**Engineering comparison specified before viewing returns.** Use the 31 December 2015 close through 31 December 2025. Compare holding 80% QQQ / 20% BIL at entry with resetting the same weights quarterly. The fixed pair tests accounting on two surviving ETFs. It cannot establish historical universe performance.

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

| Measure | Dated baseline | Update and decision |
|---|---|---|
| Acquisition | On 15 December UTC the collector reserved 327 units, saved 196 responses and completed 65 histories. All 196 replayed and restored. The provider or transport stop left 131 units without saved responses. | Report reserved units, unique responses saved, imports, replays and verified restores separately. Count complete histories newly restored per day. |
| Pace | After that window, 975,173 known history endpoints remained over 25 eligible days, requiring 39,007 saves per day. Two directories were pending. | Apply the [pace decision](#pace-decision). Record downtime by cause, storage growth per history and elapsed time to restore. Treat the daily target as a forecast, separate from the quota. |
| Coverage | The restored 21,133-response checkpoint held 9,046,032 price rows. The preliminary US ETF screen found 2,269 one-year, 1,032 five-year and 510 ten-year candidates through 2025. | R2 reports candidates and eligible panels separately. Reproduce the screen below, publish exclusion counts and track incremental coverage by venue and active or delisted status. |
| Research | Two descriptive Treasury studies and one exploratory QQQ/BIL comparison reproduced from backup. No formal portfolio study has been approved and completed. | Research times first run and replay, counts distinct completed questions and tracks hands-on review separately from compute and waiting. After three completed studies, automate the most expensive repeated step. Review outcomes together after ten. |

Count a history once when all three responses exist for the same market, code and vintage. A late backup can recover earlier receipts. Attribute acquisition to the original window and recovery to the verified restore. Report empty price responses, empty event lists and rejected records separately.

The preliminary screen used worldwide vintage `2026-12-13`, screen v2, one addressable US listing per code, an ISIN, USD, ETF classification and a mapped NYSE, NYSE Arca, Nasdaq or BATS venue. Each candidate had `SCREENED` status, exactly one row per expected XNYS session, positive raw and adjusted closes and no extra dates. The windows include the opening close on 31 December 2024, 2020 or 2015 and end on 31 December 2025. This retrospective coverage filter selects survivors. Historical universe tests also need dated membership, exits and delisting proceeds.

## Next milestones

Keep [source conventions](DATA.md#research-findings) explicit. Use the [field and replay requirements](DATA.md#checks-by-research-use) when a new use needs additional evidence. Continue daily collection and recovery across phases.

| Phase | Data agent | Research agent | Evidence to advance |
|---|---|---|---|
| **P17 · Interactive backtesting** | Publish incremental coverage and affected-run reports. | Extend R4 with instrument search, dates, portfolio weights, rebalance schedules, saved variants and benchmarks. Check desktop and mobile. | Reopen a saved comparison after an archive update and reproduce its original result. |
| **P18 · Portfolio studies** | Close evidence gaps for one exposure at a time. | Compare gold, Nasdaq concentration, international equity, duration or rebalancing with matched controls. Explain the drawdowns that drive each result. | Reproduce the first qualified comparison from backup, then reach three distinct questions. Negative results count. |
| **P19 · Systematic rules** | Supply dated eligibility, delistings, publication times and revisions. | Test one momentum or volatility rule against a reproduced passive control. | Freeze trials, costs and chronological folds. Fit on past observations and trade only at the next eligible fill. |
| **P20 · Robustness** | Audit sensitive observations and independent sources. | Test parameter stability, crises, execution delays, spreads, turnover and matched exposure. | Reconcile out-of-sample results by fold and investigate dependence on a single period or assumption. |
| **P21 · Paper observation** | Monitor timely inputs, outages and revisions. | Record scheduled signals, orders, observed fills, cash, drift and missed decisions. | Separate prospective approval, recovery rehearsal and review at the frozen horizon. |
| **P22 · Advanced research** | Assess dated fundamentals, macro vintages, alternative data and [contract samples](DATA.md#futures-and-options-pilots). | Evaluate factor models, forecasting, tax-aware optimization or machine learning for a named decision. | Demonstrate incremental value against a simple control and justify rights, storage and cost before wider acquisition. |
| **P23 · Forecast diagnostics** | Maintain the existing inputs and their recovery chain. | Explain the P22 result on its frozen trades and measure dependence on particular periods. | Verify the linked dollar contributions, uncertainty ranges and month omissions under both costs. |
| **P24 · Forecast transfer** | Maintain the archived P18 bundles and their recovery chain. | Check the same forecast and trading rule on three additional exposures. | Reproduce the six SPY ledgers, review all transfers and verify the full result after recovery. |
| **P25 · Fixed allocations** | Preserve P24 inputs and monitor the existing archive. | Compare forecast sizing with monthly ETF/BIL weights from 0% to 80%. | Verify 96 accounts, 73 rolling windows per case and recovery from encrypted storage. |
| **P26 · Annual allocations** | Preserve the historical P25 chain. | Choose exposure using only trailing drawdowns, then test 2020–2025 at both costs. | Independently verify 24 decisions, 32 accounts, calendar returns and encrypted recovery. |
| **P27 · Diversified portfolios** | Preserve the 12-ETF pin with its source quality snapshot. | Compare three monthly allocation rules and two SPY/BIL controls. | Verify the 72 decisions, 10 accounts, rolling returns, stress windows and recovery. |
| **P28 · Equity allocations** | Preserve the existing P27 pin. | Compare higher equity weights and the effect of broadening equity exposure. | Verify all six prior control histories, the 24 accounts, monthly capture and encrypted replay. |
| **P29 · Equity history** | Reuse the same frozen twelve-fund archive. | Compare continuous accounts since 2008 by era and year. | Check 216 months, four stress periods, linked annual returns, all 24 accounts and nine-file recovery. |
| **P30 · Dynamic portfolios** | Reuse the same archive from June 2007. | Compare monthly trend, volatility targeting and relative momentum with five fixed controls. | Verify prior-close timing, 216 decisions, 22 accounts, eight P29 control matches and seven-file recovery. |
| **P31 · Robustness** | Preserve the P30 pin and both screens. | Assess parameter, execution, exposure and period sensitivity with paired inference. | Check all 56 histories, matched holdings, nine comparisons and replay. |
| **P32 · Downside** | Reuse P30 and P31 receipts and the same pin. | Compare drawdowns, stress windows, recovery and loss differences. | Check 21 paths, synchronized samples, episode dates and replay. |
| **P33 · Loss sensitivity** | Retain P32 paths. | Compare 63, 126 and 252-session blocks and paired losses. | Reproduce P32 and check control-tail ties, sensitivity and replay. |
| **P34 · Momentum blends** | Keep the P32 scores and controls. | Average targets and omit each lookback in turn. | Reproduce four controls and check 24 cases. |
| **P35 · Annual selection** | Rebuild P34 and retain continuous accounts. | Select using three prior calendar years. | Check 15 annual decisions per scenario and five linked windows. |
| **P36 · Generalization** | Pin three predefined groups from one checkpoint. | Compare the same rule against matched controls. | Preserve blocked groups and review five windows. |
| **P37 · Attribution and risk controls** | Reuse eligible P36 groups. | Compare bill filters and volatility limits with the original rule. | Reconcile fund contributions, costs and regime returns. |
| **P38 · Portfolio mix** | Pool two P37 groups with one BIL holding. | Combine four strategies and omit each in turn. | Compare pooled costs, correlations, risk shares and window results. |
| **P39 · Matched benchmarks** | Screen bond and style baskets. | Compare fixed, reserve-matched and risk-targeted controls. | Check five portfolios under three execution assumptions per eligible basket. |
| **P40 · Trading costs** | Reuse the two eligible P39 baskets. | Compare monthly and quarterly resets at three fees. | Independently verify 36 paths and reconcile overlapping P39 accounts. |
| **P41 · Selective rebalancing** | Keep the monthly signals. | Test four thresholds at three fees. | Verify resets, compare simple controls and locate quarterly differences in time. |
| **P42 · Bond sensitivity** | Hold the 20% threshold fixed. | Rebuild nine smaller baskets, remove years and group months by relative TLT performance. | Verify 60 paths and reconcile the full basket to P41. |
| **P43 · Trading costs** | Retain P42 bond signals and add quarterly alternatives. | Compare five portfolios at five fees. | Reconcile ETF trades, growth differences and P42 overlaps. |
| **P44 · Liquidity evidence** | Reuse P43 bond accounts and archived volume. | Measure order size, import optional quotes and fills, and locate growth crossovers. | Verify volume coverage and the five-rate grid. |
| **P45 · Quote coverage** | Rebuild P41 and P43 orders through P44. | Export unique closing times and measure coverage by fund and portfolio. | Reproduce the receipt, CSV and dashboard and check sample rights before collection. |
| **P46 · Quote pilot** | Freeze January and July 2025 requests. | Check pagination, final event eligibility and portfolio dollar shares. | Replay the report and distinguish unqueried observations from missing data. |
| **P47 · Execution delay** | Replay seven P45 accounts. | Delay scheduled trades by one and five sessions at 5 bp. | Reproduce all baselines, audit delayed paths and compare five three-year windows. |
| **P48 · Threshold feedback** | Rebuild the P47 accounts. | Recompute decisions on prior-close holdings after delayed fills. | Verify ledger decisions, schedule changes and comparisons with both controls. |
| **P49 · Reset influence** | Rebuild all P48 paths. | Revert each episode and omit each scored reset separately. | Reconcile relative wealth and check both growth extremes with full ledgers. |
| **P50 · Missed resets** | Reuse all P49 omissions. | Resume monthly threshold decisions using actual simulated holdings. | Check schedule changes, growth and drawdown for each path and replay the report. |
| **P51 · Downside weighting** | Measure missed reset harm against uninterrupted trading. | Compare two monthly weighting rules at each lag with a common 20% bill target. | Independently check monthly targets and daily accounts, then replay. |
| **P52 · Matching downside risk** | Use the two P51 baskets. | Scale equal weights to match downside risk above bills. | Check each allocation independently, score three delays and replay. |
| **P53 · Fixed reserves** | Retain both prior controls. | Test 20–60% BIL in ten-point steps. | Independently verify allocations and realized downside, then replay 42 paths. |

## From evidence to the first result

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
