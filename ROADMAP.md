# QuantLab development roadmap

**14 December 2026 · Next milestone — one approved, reproducible portfolio study**

Can replacing 20 percentage points of SPY with intermediate Treasuries cushion losses enough to justify any lost growth? Compare **60% SPY / 20% IEF / 20% BIL** with **80% SPY / 20% BIL**, starting with the [proposed Treasury study](PORTFOLIO_STUDY.md). A well-supported decision to keep the passive baseline counts as success.

[First decision](#from-evidence-to-the-first-result) · [P15](#p15-research-workflow) · [Research agenda](RESEARCH_AGENDA.md) · [Live checks](#live-collection-checks) · [Development history](DEVELOPMENT_HISTORY.md) · [Verification](#verify-the-combined-build-offline)

For retrospective ETF studies, follow the [historical data roadmap](DATA_ROADMAP.md). The weekly experiment below keeps its own schedule and decisions.

## Current handoff

**Both studies are blocked as of December 14.** The [December 13 snapshot](P14_OPERATIONS.md) has all 4,917 expected closes per fund. The Data session’s local Wave 1 review identified missing transfer records, incomplete split evidence and unresolved distributions. Neither the Treasury comparison (Q1) nor the fixed SPY/BIL comparison (Q2) has an approved release. Keep the existing files.

| Priority | Next action | Finish when |
|---|---|---|
| 1 · Research inputs | Follow the [two study paths](#from-evidence-to-the-first-result). Address evidence shared by both first. | Each question has a reviewable report or a specific reason to wait for new evidence. |
| 2 · Engineering | Verify and integrate the P14 review at `cf8a9c4` and Data Wave 1 on a clean combined revision. Start P15 fixtures separately. | The [offline suite](#verify-the-combined-build-offline) passes, platform skips are accounted for and both study paths retain their own checks. |
| 3 · Scheduled operations | In parallel, check the [December 14–15 deliveries](#live-collection-checks) and version 3 backup protection. | Collection, recovery, publication and revisions each have dated evidence. Preserve missed or failed checks. |

**The first study can use the existing commands after approval and registration.** The new interface, worldwide archive and live Pi checks can progress independently. If both studies stay blocked after the evidence review, pause repeated downloads and optional interface work. Record what would change that decision.

## Who works where

- **Data session.** Maintain the checks in `DATA_ROADMAP.md`. Wave 1 has a local combined review in `STUDY_REVIEW.md`. Publish dated results for each scope, with evidence IDs, outstanding issues and the conditions for a retry.
- **Research session — P15 proposed.** Own the workspace, experiment design, integration, results and live verification. Read the Data session’s reports. Keep qualification rules in the data tools and all portfolio arithmetic in the existing engines.
- **Owner.** Review data rights and the exact release, record the prior and previous trials, register the study and decide whether to run. No new spending, external publication or capital allocation is authorized.

Across both sessions, target **35%** of development effort for research and experiment execution, **25%** for data qualification, **15%** for risk and portfolio analytics, **15%** for the interface and **10%** for operations. Review the split after the first and third studies. Preserve the owner’s three-hour weekly budget, with at most two additional hours for exceptions. Drop optional work first.

## From evidence to the first result

Refresh the combined review when the evidence, policy or checks change. Read `routes.treasury` and `routes.fixed_spy_bil` separately. An overall exit 2 can mean just one study is blocked. A missing or invalid report leaves readiness unknown. Inspect the underlying qualification **and** additional review holds before sending a study for owner review.

| Scope | Evidence to resolve | Route to a result |
|---|---|---|
| **Shared first** | Seek both original ZIP completion times and independent SPY split coverage. The six-record review still leaves 4,666 SPY sessions unsupported. Verify BIL’s reverse split and share units. | Use the [shared inventory](HISTORY_ACQUISITION.md) before a replacement. Record which gaps a new pair could fix. Never infer completion from file dates or combine deliveries. |
| **Q1 · Treasury substitution** | Reconcile the [September 4, 2007 IEF omission](P14_ACTIONS.md) separately from the disputed close. The other 19 amount differences fit printed precision. Supplementary split records help prioritize work. The primary evidence must cover all three funds through capture. | Match [scoped qualification](HISTORY_QUALIFICATION.md#qualify-a-study-window) to [preflight](P13_STUDY.md#add-a-private-preflight). Use one approved adjusted-price release, then [register, execute and confirm](P10_COMMAND_CENTER.md#decision-workflow) all eight ledgers and the decision. |
| **Q2 · Fixed SPY/BIL** | Recheck the distinct EODHD reference findings after split verification, including 40 SPY and eight BIL dividend flags. Review SPY price discrepancies and the receipt flag. IEF is outside this scope. | Use the [general workflow](RESEARCH.md) with reconstructed returns. Qualify, approve and verify a separate buy-and-hold release, register the [Q2 plan](RESEARCH_AGENDA.md#q2-draft-for-owner-review), run and replay both price paths. Only this route can use `--reference-splits`. |

**Decision rules.** If both qualify, start with Q1. If only Q2 qualifies, proceed with Q2 independently. For either study, `OWNER_REVIEW` invites review only. Verify the exact data approval, registration and owner decision to run. An action correction, synthetic result or [research grade](RESEARCH_GRADES.md) cannot grant approval.

If evidence is exhausted, log the affected study, date, missing record and retry condition. Reopen on new evidence or a relevant verified fix. A different provider or return convention requires a separately specified study when it changes the protocol. Preserve the original question and failed checks.

## P15 research workflow

The [offline workspace](P15_WORKSPACE.md) connects P15.1–P15.4 through shared examples and verified Wave 1 reports. The first demonstration follows a blocked study to its evidence and checks both synthetic workflows through replay. The [version 3 backup and restore rehearsal](P15_OPERATIONS.md) is complete. Live delivery and the first real general-study restore remain open. Defer extra charts and cross-study ranking.

| Priority | First deliverable | Acceptance test |
|---|---|---|
| **P15.1 · Workspace** | Link the [registry](REGISTRY.md), combined review and [command center](P10_COMMAND_CENTER.md) in one offline index. | With Q1 blocked and Q2 eligible for review, show different next actions. Open the right evidence and return to the same selection on desktop and mobile. |
| **P15.2 · Designer** | Export the [Q2 example](RESEARCH_AGENDA.md#q2-draft-for-owner-review) as an editable draft. Keep Q1 fixed. | Round-trip through the [configuration validator](RESEARCH_ENGINE.md). Check scope, dates and schedules against the release. Reject invalid weights and attempts to edit an existing registration. |
| **P15.3 · Integration** | Connect both runners to the workspace. Supply examples for missing evidence, blocked, owner review, registered, replay failed, review pending and completed studies. | Reject a swapped release, wrong window, changed input or unregistered execution. Reconcile each ledger independently. Test that dividends are credited exactly once. |
| **P15.4 · Results** | Produce a one-page [decision report](STUDY_DASHBOARD.md) from verified ledgers, showing growth, drawdown, recovery, costs and limitations. | Reproduce Q1’s decision at full precision. Show both Q2 paths. Suppress conclusions after replay failure or unresolved `REVIEW`. Prevent direct ranking across incompatible return conventions. |
| **P15.5 · Reliability** | Verify [O1–O3](#live-collection-checks) and upgrade the Mac backup helper from protection version 2 to 3 for [general research receipts](RESEARCH.md#register-and-run). | Preserve the prior checkpoint, rehearse rollback and match a restored receipt and its referenced objects to the originals. Record live evidence separately from fixture results. |

**Integration check.** The integrator joins the workspace and designer to P15.3, then checks P15.4 against the resulting ledgers. Every handoff identifies the workflow, scope, evidence digest, revision and status. Reject stale or mismatched inputs. Run the combined suite on a clean checkout. Keep receipts, credentials and outputs private.

Track three outcomes independently. The interface passes when both synthetic workflows pass. P15.5 remains open until the live and restore checks are resolved. A research question counts only under the [study completion rules](RESEARCH_AGENDA.md#what-counts-as-progress).

## P16–P20 priorities

| Phase | Development focus | When to proceed |
|---|---|---|
| **P16 · Foundational studies** | Start with Q1–Q2, then qualify one additional exposure at a time. The [ten questions](RESEARCH_AGENDA.md) span P16–P18. | Review value and effort after one, three and ten completed studies. Start P17 or P18 when the next question needs them. |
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
