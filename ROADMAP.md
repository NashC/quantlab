# QuantLab development roadmap

**14 December 2026 · Next milestone — one approved, reproducible portfolio study**

Can replacing 20 percentage points of SPY with intermediate Treasuries cushion losses enough to justify any lost growth? Compare **60% SPY / 20% IEF / 20% BIL** with **80% SPY / 20% BIL**, starting with the [proposed Treasury study](PORTFOLIO_STUDY.md). A well-supported decision to keep the passive baseline counts as success.

[First decision](#from-evidence-to-the-first-result) · [P15](#p15-research-workflow) · [Research agenda](RESEARCH_AGENDA.md) · [Live checks](#live-collection-checks) · [Development history](DEVELOPMENT_HISTORY.md) · [Verification](#verify-the-combined-build-offline)

For retrospective ETF studies, follow the [historical data roadmap](DATA_ROADMAP.md). The weekly experiment below keeps its own schedule and decisions.

## Current handoff

**Prioritize the first reproducible study.** The December 14 Wave 1 review reproduced all 4,917 expected closes per fund. Both Q1 and Q2 still need original transfer evidence, eligible split coverage and route-specific reconciliation. The strict check for the narrower BIL/IEF reserve study covered 1,241 sessions and found only the shared receipt blocker. The reserve study can advance independently after a strict recheck and review of its data rights and split-source lineage. P15.1–P15.4 have passed offline verification and are available on `codex/p15-workflow`. [Study review](STUDY_REVIEW.md) · [P15 workspace](P15_WORKSPACE.md)

| Priority | Next action | Finish when |
|---|---|---|
| 1 · Research inputs and first run | Pursue ZIP completion records and eligible SPY split coverage in parallel. Reuse the price histories already in the archive. Work the [route-specific findings](#from-evidence-to-the-first-result) concurrently. | Send the first eligible route to the owner. Verify the approved release, registration, result and replay. Record the evidence needed to reopen any blocked route. |
| 2 · Engineering integration | Integrate the reviewed P15 branch with the latest committed Data changes. Check the combined checkout, including the boundary between evidence, registration and decision reporting. | The [offline suite](#verify-the-combined-build-offline) passes, the Pi-only export test is accounted for and the private workspace reproduces the current evidence. |
| 3 · Scheduled operations | Verify the [December 14–15 deliveries](#live-collection-checks) independently of study qualification. Keep the first verified recovery of an actual general study as a separate follow-up once its receipt enters backup. | Dated evidence covers capture, recovery, publication and revisions. The first completed study replays from the encrypted restore on the runner that produced it. |

The existing runner commands can deliver the first study once its inputs and owner decisions are ready. Defer optional dashboard and strategy work until a real run identifies a recurring bottleneck. Keep scheduled operations and worldwide archival collection moving in parallel.

## Who works where

- **Data.** Maintain independent evidence and regenerate both scoped reports when inputs or rules change. Focus on the missing records, economic impact and retry conditions for each route. [Data roadmap](DATA_ROADMAP.md#immediate-work)
- **Research.** Integrate P15 and prepare the first eligible protocol for the owner. Keep qualification in the data tools and portfolio calculations in the existing engines. Record how much time the first study takes at each step.
- **Owner.** Review data rights and the exact release, record the prior and previous trials, register the study and decide whether to run. Keep spending, external publication and capital allocation as separate decisions.

Use the existing three-hour weekly owner budget, with at most two additional hours for exceptions. Put near-term development time into qualification, study execution and recovery. Revisit the development allocation after the first and third completed studies using observed review time and repeated blockers.

## From evidence to the first result

Refresh the combined review when the evidence, policy or checks change. Read `routes.treasury` and `routes.fixed_spy_bil` separately. An overall exit 2 can mean just one study is blocked. A missing or invalid report leaves readiness unknown. Inspect the underlying qualification **and** additional review holds before sending a study for owner review.

| Scope | Evidence to resolve | Route to a result |
|---|---|---|
| **Shared first** | Recover the two original ZIP completion times and seek eligible independent SPY split coverage. The six-record review leaves 4,666 SPY sessions supported only by flagged records. The issuer NAV audit corroborated SPY share-unit continuity and confirmed BIL’s 2017 reverse split. | Reuse the archived pair for diagnosis. Inventory the selected scope and request a replacement only when a documented transfer would advance qualification. [Acquisition inventory](HISTORY_ACQUISITION.md#check-the-shared-inventory) · [Data audit](DATA_ROADMAP.md#immediate-work) |
| **Q1 · Treasury substitution** | Reconcile the [September 4, 2007 IEF omission](P14_ACTIONS.md) separately from the disputed close. The other 19 amount differences fit printed precision. Supplementary split records help prioritize work. The primary evidence must cover all three funds through capture. | Match [scoped qualification](HISTORY_QUALIFICATION.md#qualify-a-study-window) to [preflight](P13_STUDY.md#add-a-private-preflight). Use one approved adjusted-price release, then [register, execute and confirm](P10_COMMAND_CENTER.md#decision-workflow) all eight ledgers and the decision. |
| **Q2 · Fixed SPY/BIL** | Recheck the distinct EODHD reference findings after split verification, including 40 SPY and eight BIL dividend flags. Review SPY price discrepancies and the receipt flag. IEF is outside this scope. | Use the [general workflow](RESEARCH.md) with reconstructed returns. Qualify, approve and verify a separate buy-and-hold release, register the [Q2 plan](RESEARCH_AGENDA.md#q2-draft-for-owner-review), run and replay both price paths. Only this route can use `--reference-splits`. |

**Decision rules.** If both qualify, start with Q1. If only Q2 qualifies, proceed with Q2 independently. For either study, `OWNER_REVIEW` invites review only. Verify the exact data approval, registration and owner decision to run. An action correction, synthetic result or [research grade](RESEARCH_GRADES.md) cannot grant approval.

If evidence is exhausted, log the affected study, date, missing record and retry condition. Reopen on new evidence or a relevant verified fix. A different provider or return convention requires a separately specified study when it changes the protocol. Preserve the original question and failed checks.

The [Treasury-reserve fallback](RESEARCH_AGENDA.md#treasury-reserve-fallback) is the first alternative if both original questions remain blocked. Recover the shared receipt first. If the original times are unavailable, a fresh free capture has a defined purpose for the reserve study. Use the [replacement exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) only after confirming that both ZIPs can be captured with verified completion times. Keep the study dates fixed and rerun the whole check against the new pair.

## P15 research workflow

P15.1–P15.4 are implemented and reviewed on `codex/p15-workflow`. The combined baseline passed the full offline suite, with the Linux export test run separately on the Pi. Review commit `f52d1c1` passed 38 targeted Python tests and six Chrome configurations. The current private evidence replay still blocks both historical studies. [Workspace guide](P15_WORKSPACE.md)

| Workstream | What the review established | What carries forward |
|---|---|---|
| **P15.1 · Workspace** | A common review can support two different readiness states. Evidence links retain the selected question on desktop and mobile. | Use separate next actions and verify each link against the study’s source IDs. |
| **P15.2 · Designer** | Drafts round-trip through the registration validator. Equivalent decimal formats produce the same plan. The Treasury protocol and registered plans stay read-only. | Give any changed assumptions their own proposal and bind approved drafts to the exact qualification and release. |
| **P15.3 · Integration** | Shared fixtures let interface work progress in parallel after both runner handoffs were defined. Archive tests covered swapped releases, changed evidence, missing registrations, corrupted ledgers and single-credit dividend accounting. | Use the shared lifecycle cases for future runner changes. Retain independent qualification, approval and replay checks for each route. |
| **P15.4 · Results** | Q1 uses its unrounded 5 bp decision and a separate 15 bp sensitivity case. Q2 can replay exactly while the price paths disagree on the direction of drawdown relief or growth cost. A tie on only one path also warrants review. | Keep Q2 in `REVIEW` until the direction agrees on both paths and the runner clears review. Preserve the original receipt, and compare portfolios within the same return convention. |
| **P15.5 · Reliability** | Mac backup version 3 passed the upgrade, rollback rehearsal and encrypted restore. The synthetic study replay verifies the selected snapshot even when the live archive has grown. | Close [O1–O3](#live-collection-checks) using scheduled evidence. Verify the restored receipt and objects from the first actual general study after backup. [Operations record](P15_OPERATIONS.md) |

Track engineering verification, operational delivery and completed research questions as distinct milestones. Count a historical question only when it meets the [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress). Measure the first real study, then use the same timing record for two more distinct questions. Automate the largest hands-on cost that recurs.

## P16–P20 priorities

| Phase | Development focus | When to proceed |
|---|---|---|
| **P16 · Foundational studies** | Run the first eligible original study or the Treasury-reserve fallback and recover its archived inputs for replay. Then qualify one additional exposure at a time. The [ten questions](RESEARCH_AGENDA.md) span P16–P18. | Review value and effort after one, three and ten completed studies. Start P17 or P18 when the next question needs them. |
| **P17 · Portfolio intelligence** | Explain results with attribution, factor exposures, stress correlations, drawdown decomposition, marginal risk and historical versus simulated outcomes. | Extend an existing report when an actual result raises an unanswered question. Require dated factor or macro vintages for time-sensitive analysis. |
| **P18 · Systematic strategies** | Test relative momentum, sector rotation, volatility targeting, carry, defensive rules and combinations against passive controls. | Require a registered benchmark, historical availability, an eligible universe, execution delays, costs, walk-forward tests and a plan for multiple trials. |
| **P19 · Prospective validation** | Track paper holdings, scheduled signals, orders, cash, slippage, drift and deterioration. | Require a separate prospective decision, frozen schedule, risk limits, replay and recovery drills. Keep historical and paper records separate. |
| **P20 · Advanced research** | Retain company forecasts and valuation, global equities, futures, options, tax-aware optimization, machine learning and alternative data as conditional projects. | Start only for a named decision with suitable data, rights and a baseline. Live execution requires its own risk review and explicit authorization. |

**Background collection.** Preserve dated directories, originals, receipts and revisions. The [recurring worldwide job](HISTORIAN.md#recurring-acquisition) opens December 14 at 19:00 Eastern. Check its December 15 UTC checkpoint and [restore coverage](WORLD_MAINTENANCE.md) separately from the ten-ETF feed. Preserve scheduled quota and 50 GiB free plus restore and growth margins. Review remaining coverage and costs before the earlier of policy expiry and January 10, 2027 UTC. The acquisition cutoff says nothing about billing or renewal.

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
