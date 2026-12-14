# QuantLab development roadmap

**14 December 2026 · Verify the growing archive and deliver the first reproducible study**

Can replacing 20 percentage points of SPY with intermediate Treasuries cushion losses enough to justify any lost growth? Compare **60% SPY / 20% IEF / 20% BIL** with **80% SPY / 20% BIL**, starting with the [proposed Treasury study](PORTFOLIO_STUDY.md). A well-supported decision to keep the passive baseline counts as success.

[Current priorities](#current-handoff) · [First decision](#from-evidence-to-the-first-result) · [P15](#p15-research-workflow) · [Research agenda](RESEARCH_AGENDA.md) · [Live checks](#live-collection-checks) · [Development history](DEVELOPMENT_HISTORY.md) · [Verification](#verify-the-combined-build-offline)

For retrospective ETF studies, follow the [historical data roadmap](DATA_ROADMAP.md). The weekly experiment below keeps its own schedule and decisions.

## Current handoff

**Lead with acquisition and data quality while the first study awaits evidence.** The December 14 batch report was built and reproduced on the saved archive. The baseline had 906 U.S. ETF addresses in review. Five warning types touched 844 of those addresses, including 430 with calendar or action-date warnings. Use the sample review to identify a supported correction. Q1, Q2 and the reserve study remain blocked. The reserve check reproduced its 1,241-session result, with the reviewed transfer receipt as its remaining automated blocker. [Data roadmap](DATA_ROADMAP.md) · [Study review](STUDY_REVIEW.md)

| Priority | Work that can start | Evidence to move forward |
|---|---|---|
| **1 · Scheduled delivery and recovery** | Verify the first two worldwide collection windows and the [December 14–15 core ETF deliveries](#live-collection-checks) in parallel. | Reconcile reservations, saved responses, complete histories, imported checkpoints and restored checkpoints. Compare saved responses per UTC day with the pace required for the remaining queue. Track restored complete histories, disk growth and backup lag. Preserve quota, disk and recovery limits when throughput falls short. |
| **2 · Batch evaluation and first correction** | Publish the batch report from a verified maintenance checkpoint and pin its vintage and digest. Start with session and action-date findings. Review 12 histories across active and delisted, screened and review strata, with the Data roadmap’s one-hour manual budget. | Save the sample seed and dispositions, including missed flags and unknown coverage. Rank rules by histories affected, economic impact and verification effort. Preview one evidence-backed change with changed, unchanged and quarantined counts. Rebuild twice from the same originals and require identical outputs and zero unrelated changes. If the sample is inconclusive, improve the diagnostic. |
| **3 · First study** | Recover the exact ZIP timestamps and seek eligible SPY split evidence independently. Use the reserve study as the shortest path when both original questions remain blocked. | A strict scoped pass and cleared review holds open owner review. After approval and registration, run, replay and recover the first completed study. Keep an explicit reopen condition for every parked route. |
| **4 · Engineering integration** | Verify the reviewed research branch against committed Data changes in an isolated checkout. Keep scheduled checks and research evidence reviews moving while integration runs. | Run the [combined suite](#verify-the-combined-build-offline), account for platform-specific tests and regenerate the private study workspace from the verified revision. Stage compatible Data improvements as they are ready. |

Keep the Data backlog’s **45% acquisition, 30% evaluation, 20% cleaning and 5% active study** split as a starting allocation for the next two worldwide windows. Reassess after both windows and their verified restores. Move the research workstream to the first study when its evidence clears. Keep optional interface and analytics work behind a measured need.

## Who works where

- **Data.** Own acquisition, batch checks, and versioned corrections in derived data. Hand off the vintage, receipt prefix and checkpoint digest, calendar and screen versions, affected scope and evidence for any proposed change. Preserve economic date, provider publication time where known and actual receipt time. Keep the originals and prior releases available. [Data roadmap](DATA_ROADMAP.md)
- **Research.** Recheck each affected study from those inputs and log the release status and next condition for retry. Own the approved run, exact replay, encrypted recovery and timing record. Feed repeated study findings back into the batch screen as test cases. [Research agenda](RESEARCH_AGENDA.md#what-counts-as-progress)
- **Owner.** Review data rights and the exact release, record the prior and previous trials, register the study and decide whether to run. Keep the three-hour weekly review budget with up to two additional hours for exceptions. Treat purchase, publication and capital allocation as separate decisions.

## From evidence to the first result

Refresh the combined review when the evidence, policy or checks change. Read `routes.treasury` and `routes.fixed_spy_bil` separately. An overall exit 2 can mean just one study is blocked. A missing or invalid report leaves readiness unknown. Inspect the underlying qualification **and** additional review holds before sending a study for owner review.

| Scope | Evidence to resolve | Route to a result |
|---|---|---|
| **Shared evidence** | Recover the two original ZIP completion times. The local Chrome check still needs access to the exact records. Independently seek dated SPY trust-unit split coverage for the 4,666 unsupported sessions. Include AMEX and NYSE Alternext before the February 24, 2009 transfer to NYSE Arca. The issuer NAV audit corroborates SPY continuity and confirms BIL’s 2017 reverse split. | Reuse the archived files for diagnosis. Five of six CSVs in the later export repeated data already on disk. Use a named gate and documented transfer plan before requesting another pair. [Acquisition inventory](HISTORY_ACQUISITION.md#check-the-shared-inventory) · [Data audit](DATA_ROADMAP.md#immediate-work) |
| **Q1 · Treasury substitution** | Reconcile the [September 4, 2007 IEF omission](P14_ACTIONS.md) separately from the disputed close. The other 19 amount differences fit printed precision. Supplementary split records help prioritize work. The primary evidence must cover all three funds through capture. | Match [scoped qualification](HISTORY_QUALIFICATION.md#qualify-a-study-window) to [preflight](P13_STUDY.md#add-a-private-preflight). Use one approved adjusted-price release, then [register, execute and confirm](P10_COMMAND_CENTER.md#decision-workflow) all eight ledgers and the decision. |
| **Q2 · Fixed SPY/BIL** | Recheck the EODHD reference after split verification, including 40 SPY and eight BIL dividend flags, the SPY price gaps and receipt flag. The older two-fund pair has identical price CSVs and needs its own transfer records. | Use the [general workflow](RESEARCH.md) and the [Q2 plan](RESEARCH_AGENDA.md#q2-draft-for-owner-review). Replay both paths with the same approved cash and action terms. |
| **Reserve · BIL/IEF** | The January 2022–December 2026 comparison of 80% BIL / 20% IEF with 100% BIL has only the original pair’s receipt blocker in its current automated check. It uses archived EODHD split evidence for BIL and IEF that still needs a lineage and rights review. | Confirm the same scope with the reviewed receipt, then use its own [fixed-allocation plan](RESEARCH_AGENDA.md#treasury-reserve-fallback), approval and registration. |

**Order among eligible studies.** Choose Q1 if both originals qualify. Q2 can proceed independently. If both originals stay blocked, proceed with the reserve study when it qualifies. Review rights and any use of `--reference-splits` on the general routes. Q1 keeps its own action requirements and adjusted-price release. For every route, verify the exact data approval, registration and owner decision before execution.

**Retry and acquisition.** Record the affected study, dates, blocker and evidence that would justify reopening it. Consider one free replacement after exhausting the original transfer evidence and showing which remaining gate it can close. Use the [replacement exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) and confirm that both transfers can be completed and recorded in the allowed window. Keep the study dates fixed and rerun the full check. Preserve the original files, failed checks and decisions. Any change to acceptable transfer evidence needs its own tested policy version and review.

## P15 research workflow

P15.1–P15.4 are implemented and reviewed on `codex/p15-workflow`. The combined baseline passed the full offline suite, with the Linux export test run separately on the Pi. Review commit `f52d1c1` passed 38 targeted Python tests and six Chrome configurations. The current private evidence replay still blocks both historical studies. [Workspace guide](P15_WORKSPACE.md)

| Workstream | What the review established | What carries forward |
|---|---|---|
| **P15.1 · Workspace** | A common review can support two different readiness states. Evidence links retain the selected question on desktop and mobile. | Use separate next actions and verify each link against the study’s source IDs. |
| **P15.2 · Designer** | Drafts round-trip through the registration validator. Equivalent decimal formats produce the same plan. The Treasury protocol and registered plans stay read-only. | Give any changed assumptions their own proposal and bind approved drafts to the exact qualification and release. |
| **P15.3 · Integration** | Shared fixtures let interface work progress in parallel after both runner handoffs were defined. Archive tests covered swapped releases, changed evidence, missing registrations, corrupted ledgers and single-credit dividend accounting. | Use the shared lifecycle cases for future runner changes. Retain independent qualification, approval and replay checks for each route. |
| **P15.4 · Results** | Q1 uses its unrounded 5 bp decision and a separate 15 bp sensitivity case. Q2 can replay exactly while the price paths disagree on the direction of drawdown relief or growth cost. A tie on only one path also warrants review. | Keep Q2 in `REVIEW` until the direction agrees on both paths and the runner clears review. Preserve the original receipt, and compare portfolios within the same return convention. |
| **P15.5 · Reliability** | Mac backup version 3 passed the upgrade, rollback rehearsal and encrypted restore. Both study runners passed isolated encrypted recovery tests, including Treasury issuer evidence and all eight ledgers. | Close [O1–O3](#live-collection-checks) using scheduled evidence. Use the [recovery audit](collector/backup/README.md#restore-and-replay-a-study) on the first completed study’s backed-up receipt and its original inputs. [Operations record](P15_OPERATIONS.md) |

Track engineering verification, operational delivery and completed research questions as distinct milestones. Count a historical question only when it meets the [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress). Use the same timing record across three distinct studies, including failed attempts. Review the first recurring burden after two studies and select the automation after three completions using hands-on time and frequency. Compare the result with the original evidence on replay.

## P16–P20 priorities

| Phase | Development focus | When to proceed |
|---|---|---|
| **P16 · Foundational studies** | Run and recover the first eligible study. Then compare TLT duration, GLD and international equity one exposure at a time using matched, preregistered controls. The next comparison’s exact paired inputs and actions must qualify. [Matched comparisons](RESEARCH_AGENDA.md#match-one-exposure-at-a-time) | Review value and effort after one, three and ten completed studies. Start P17 or P18 when the next question needs them. |
| **P17 · Portfolio intelligence** | Explain results with attribution, factor exposures, stress correlations, drawdown decomposition, marginal risk and historical versus simulated outcomes. | Extend an existing report when an actual result raises an unanswered question. Require dated factor or macro vintages for time-sensitive analysis. |
| **P18 · Systematic strategies** | Test relative momentum, sector rotation, volatility targeting, carry, defensive rules and combinations against passive controls. | Require a reproduced passive benchmark, dated availability and eligibility, training-only calibration, separated scoring windows, realistic fills and costs, stability checks and a prior-trial record. |
| **P19 · Prospective validation** | Track paper holdings, scheduled signals, orders, cash, slippage, drift and deterioration. | Require a separate prospective decision and freeze the schedule, risk limits, stale-data pause rule and review horizon. Rehearse replay and recovery before starting. Keep historical and paper records separate. |
| **P20 · Advanced research** | Retain forecasts and valuation, global equities, tax-aware optimization, machine learning and alternative data as conditional projects. Reuse the Data roadmap’s free futures sample and verify one roll, then test one expired option chain with a documented deliverable adjustment. | Use a named research decision, field requirements, retention rights and cost per usable history to decide on any larger pilot or purchase. Live execution requires its own risk review and explicit authorization. |

**Background collection.** Preserve dated directories, originals, receipts and revisions. The [recurring worldwide job](HISTORIAN.md#recurring-acquisition) opens December 14 at 19:00 Eastern. Check its December 15 UTC checkpoint and [restore coverage](WORLD_MAINTENANCE.md) separately from the ten-ETF feed. Preserve scheduled quota and 50 GiB free plus restore and growth margins. Review remaining coverage and costs before the earlier of policy expiry and January 10, 2027 UTC. Treat subscription renewal as a separate decision.

## Live collection checks

All times below are New York local unless marked UTC. Use existing receipts and [backup status](collector/backup/README.md#daily-coverage-and-revisions). Check the [daily plan](collector/README.md#daily-ten-etf-archive) offline with `python3 -I -B collector/daily.py --plan`. Keep receipt IDs, snapshot IDs, manifest hashes and timestamps in the private operations log.

| ID | When | Evidence required to close |
|---|---|---|
| **O1 · Capture** | First scheduled daily session, Monday 14 December 2026 from 18:15 | One completed receipt and index, ten distinct ETF bar series through the expected session and four additional action responses for SPY/BIL. Match the 14 planned primary calls, separate supplement and actual retries to the shared quota ledger for that UTC day. Empty action responses are valid. |
| **O2 · Recovery and delivery** | After O1, at the first successful Mac refresh | Match the restored receipt hash to the Pi evidence. Confirm the verified collector snapshot matches the warehouse manifest. Query [the same manifest](market/README.md#query-one-version) using `sources_at` and `bars_at` with daily cutoffs just before and at completion. Expect zero daily sources before the first receipt, then 14 from that single receipt and ten symbols on the session. Confirm status, alerts and both pages reflect the same coverage. |
| **O3 · Revisions** | After the second successful daily capture | Compare overlapping observations to the previous complete daily receipt, even across a gap. Confirm the earlier cutoff still returns the original values. Record revision counts including zero. Use a synthetic correction and a removed payment to prove detection if live data is unchanged. |

**Live verification.** At 19:55 Eastern on December 14 and 15, check the [timer and service timestamps](P11_OPERATIONS.md) and [compare the Pi export](market/README.md#verify-delivery-from-the-pi) to the Mac restore. Save each report separately. On the second check, use `--previous-live` with the first report to confirm receipt continuity.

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
