# QuantLab development roadmap

**14 December 2026 · Next milestone — one approved, reproducible portfolio study**

Can replacing 20 percentage points of SPY with intermediate Treasuries cushion losses enough to justify any lost growth? Compare **60% SPY / 20% IEF / 20% BIL** with **80% SPY / 20% BIL**, starting with the [proposed Treasury study](PORTFOLIO_STUDY.md). A well-supported decision to keep the passive baseline counts as success.

[Next sprint](#p15-research-workflow) · [Research agenda](RESEARCH_AGENDA.md) · [Live checks](#live-collection-checks) · [Development history](DEVELOPMENT_HISTORY.md) · [Verification](#verify-the-combined-build-offline)

## Current handoff

| Track | Evidence | Next action |
|---|---|---|
| Study | The [December 13 snapshot](P14_OPERATIONS.md) contains all 4,917 expected closes per fund from May 30, 2007 through December 11, 2026. All three funds remain blocked. | Review retrieval times, corporate actions and share units. Report eligibility separately for each proposed study. |
| Engineering | Portfolio construction, comparison, stress tests and [independent replay](P13_STUDY.md) exist. The full Treasury rehearsal used invented prices. | Verify and integrate the P14 review at `cf8a9c4`. Verify the combined revision again when Data Wave 1 lands. Reuse the existing engines in P15. |
| Operations | Weekly recovery has been demonstrated. The first two scheduled daily deliveries still need live evidence. | Verify [O1–O3](#live-collection-checks) on December 14–15 and check backup protection for new research receipts. |
| Original experiment | `trend-v1` is archived. Its private journal, frozen checkout and protected records retain their original rules. | Preserve replay and recovery. The retrospective studies have separate approvals and cannot reopen the protected period. |

## Who works where

- **Data session — Wave 1 in progress.** Use `DATA_ROADMAP.md` to coordinate transfer evidence, split coverage, distribution reconciliation and study readiness. Return a dated report per scope with input IDs, checks, blockers, required evidence and retry conditions.
- **Research session — P15 proposed.** Own the workspace, experiment design, integration, results and live verification. Read the Data session’s reports. Keep qualification rules in the data tools and all portfolio arithmetic in the existing engines.
- **Owner.** Review data rights and the exact release, record the prior and previous trials, register the study and decide whether to run. No new spending, external publication or capital allocation is authorized.

Across both sessions, target **35%** of development effort for research and experiment execution, **25%** for data qualification, **15%** for risk and portfolio analytics, **15%** for the interface and **10%** for operations. Review the split after the first and third studies. Preserve the owner’s three-hour weekly budget, with at most two additional hours for exceptions. Drop optional work first.

## P15 research workflow

**Start in parallel on synthetic fixtures.** First agree on one example each for blocked, eligible for review, registered, failed replay and confirmed states. Carry the workflow, fund list, window, evidence IDs, software revision and status through every view. Give the integrator ownership of shared interfaces. Keep sensitive receipts, credentials and historical outputs outside Git.

| Priority | Work to build | Evidence required to finish |
|---|---|---|
| **P15.1 · Research workspace** | Connect the [registry](REGISTRY.md), [command center](P10_COMMAND_CENTER.md) and study pages in a private offline workspace. | Open a study from the index, trace it to the exact inputs and return without losing selection. Blocked studies show the next action. Test desktop and mobile offline. |
| **P15.2 · Experiment designer** | Draft a question, benchmark, costs, dates, weights and rebalance schedule using the [existing configuration](RESEARCH_ENGINE.md). Keep the Treasury protocol fixed. | Export a draft that round-trips through the existing validator. Reject invalid weights, dates and unsupported schedules. Editing a draft cannot change a registration or grant approval. |
| **P15.3 · Historical integration** | Route each verified release to its matching runner. Expose holdings, costs and returns to portfolio analytics. Keep [simulated stresses](STRESS.md) distinct from historical episodes. | Replay both workflows on fixtures. Reject incompatible release types, altered inputs, unregistered runs and double-counted distributions. Reconcile every ledger with independent calculations. |
| **P15.4 · Results and comparison** | Extend the [decision dashboard](STUDY_DASHBOARD.md) with comparable runs, contribution analysis and a one-page research report. | Trace growth, drawdown, recovery and fees to the saved ledger. Flag incompatible periods and assumptions. Withhold decisions until replay succeeds. Reproduce the registered decision from unrounded inputs. |
| **P15.5 · Operational reliability** | Verify Pi collection through Mac restore, warehouse, alerts and pages. Upgrade the installed backup helper from protection version 2 to 3 for general research receipts. | Preserve the prior checkpoint, rehearse rollback and prove a restored research receipt matches its original. Record [O1–O3](#live-collection-checks), including any missed launch dates, separately from offline tests. |

**Integration order.** P15.1, P15.2 and P15.4 can use the shared examples while P15.3 verifies both runners. Join the designer and workspace to P15.3, then verify P15.4 against the resulting ledgers. P15.5 follows the live schedule independently. Run the [combined suite](#verify-the-combined-build-offline) on a clean revision before integration.

**Two separate milestones.** Engineering is ready when the complete synthetic workflow passes and live operations have a documented status. Keep P15.5 open until live evidence and the restore drill pass. The research milestone requires an approved dataset, registered study, authorized run and matching offline replay. A demo or a blocked report leaves the research milestone open.

## From evidence to the first result

1. **Use the existing capture first.** Resolve the two unknown transfer completion times, explicit split coverage through the capture cutoff and [19 amount differences plus one missing IEF payment](P14_ACTIONS.md). Check share units again once split evidence is available. Prioritize the September 4, 2007 IEF omission separately from the disputed close. Keep all originals.
2. **Check both research paths.** Run [scoped qualification](HISTORY_QUALIFICATION.md#qualify-a-study-window) and [Treasury preflight](P13_STUDY.md#add-a-private-preflight) on the same inputs. Assess a separate [SPY/BIL allocation study](RESEARCH.md) using reconstructed returns and its own reference checks. Shared evidence gaps can block both. A diagnostic correction or [research grade](RESEARCH_GRADES.md) cannot authorize either study.
3. **If blocked, choose a specific remedy.** Record the exact gap, affected use and evidence that would justify retrying. Request a replacement pair only when it can address a documented failure and the acquisition planner permits it. Never splice deliveries. If the evidence is exhausted, park that study. Evaluate a targeted alternative source or a separately specified reconstructed-return study before spending more time on the same files.
4. **If eligible, seek owner review.** Follow the [Treasury workflow](MARKET_STUDY.md) or the [general workflow](RESEARCH.md#register-and-run) end to end. Verify the approved release, registration and authorization before execution. Confirm the Treasury decision and all eight ledgers offline, or replay the general study against its own registration. Preserve negative results and stop interpretation on a mismatch.

## P16–P20 priorities

| Phase | Development focus | When to proceed |
|---|---|---|
| **P16 · Foundational studies** | Work through the [ten questions](RESEARCH_AGENDA.md), starting with Treasury substitution and fixed equity exposure. | Deliver one confirmed study, then three, then ten. After each checkpoint review decisions changed, manual effort, cost and repeat blockers. Prioritize the next study’s scope. Advance later methods when their prerequisites are ready. |
| **P17 · Portfolio intelligence** | Explain results with attribution, factor exposures, stress correlations, drawdown decomposition, marginal risk and historical versus simulated outcomes. | Extend an existing report when an actual result raises an unanswered question. Require dated factor or macro vintages for time-sensitive analysis. |
| **P18 · Systematic strategies** | Test relative momentum, sector rotation, volatility targeting, carry, defensive rules and combinations against passive controls. | Require a registered benchmark, historical availability, an eligible universe, execution delays, costs, walk-forward tests and a plan for multiple trials. |
| **P19 · Prospective validation** | Track paper holdings, scheduled signals, orders, cash, slippage, drift and deterioration. | Require a separate prospective decision, frozen schedule, risk limits, replay and recovery drills. Keep historical and paper records separate. |
| **P20 · Advanced research** | Retain company forecasts and valuation, global equities, futures, options, tax-aware optimization, machine learning and alternative data as conditional projects. | Start only for a named decision with suitable data, rights and a baseline. Live execution requires its own risk review and explicit authorization. |

**Keep routine collection running.** Maintain the [worldwide archive](WORLD_MAINTENANCE.md), dated active and delisted directories, source files, receipts and revisions within existing quota and storage limits. Preserve the 50 GiB free-space floor plus restore and growth margins. Defer broad ETF qualification, new subscriptions and additional infrastructure until a specific study or recurring failure requires them.

## Live collection checks

All times below are New York local unless marked UTC. Use existing receipts and [backup status](collector/backup/README.md#daily-coverage-and-revisions). Check the [daily plan](collector/README.md#daily-ten-etf-archive) offline with `python3 -I -B collector/daily.py --plan`. Keep receipt IDs, snapshot IDs, manifest hashes and timestamps in the private operations log.

| ID | When | Evidence required to close |
|---|---|---|
| **O1 · Capture** | First scheduled daily session, Monday 14 December 2026 from 18:15 | One completed receipt and index, ten distinct ETF bar series through the expected session and four additional action responses for SPY/BIL. Reconcile the 14 primary calls, two supplemental calls and any retries to the shared ledger and local 18/day budget. Empty action responses are valid. |
| **O2 · Recovery and delivery** | After O1, at the first successful Mac refresh | Match the restored receipt hash to the Pi evidence. Confirm the verified collector snapshot matches the warehouse manifest. Query [the same manifest](market/README.md#query-one-version) using `sources_at` and `bars_at` with daily cutoffs just before and at completion. Expect zero daily sources before the first receipt, then 14 from that single receipt and ten symbols on the session. Confirm status, alerts and both pages reflect the same coverage. |
| **O3 · Revisions** | After the second successful daily capture | Compare overlapping observations to the previous complete daily receipt, even across a gap. Confirm the earlier cutoff still returns the original values. Record revision counts including zero. Use a synthetic correction and a removed payment to prove detection if live data is unchanged. |

**Check both services.** Follow the [launch checklist](P11_OPERATIONS.md) and [live export comparison](market/README.md#verify-delivery-from-the-pi) after the scheduled refreshes, targeting 19:55 Eastern on December 14 and 15. Check the 18:20 [action supplement](collector/README.md#rotating-action-supplement) separately. Expect IEF first, then QQQ if IEF completed. Match its primary receipt and separate charges. Keep supplements outside the 14 daily warehouse sources. Confirm all 14 primary comparisons on day two and record any missed launch separately. Verify the full rotation and first same-fund revision when due.

**Failure handling.** The Mac backs up at minute 35, checks alerts at 10 and 40 and refreshes pages at 45 while logged in. Allow catch-up on wake. A session missing at 18:35 may still arrive before 23:50 UTC. Distinguish a late Mac check from a missing Pi receipt. Preserve failed or interrupted attempts, never restart a started batch and never backfill a missed decision. A verified backup can contain a failed collection. Keep the incident open until the affected layer passes and retain any historical gaps.

**Open data review.** Track the initial two SPY volume and eight cash differences against the [original reference](market/README.md#open-the-pages). Record affected dates, units, size, revised observations, supporting evidence and impact on targets or liquidity. Rounding is a hypothesis. Loss of overlap leaves a finding unresolved. Keep the moving [weekly comparison](collector/backup/README.md#data-quality) separate. Refresh its primary reference only from eligible paper evidence. The eight additional ETFs have bars in the primary batch. Their action receipts rotate separately under P4.16b. Do not infer complete distribution histories or add them to the frozen rule.

**Recovery and capacity.** Verify separate access to both recovery passwords without putting them in project files. Both devices share a location. At the first weekly review measure export size against the [512 MiB limit](collector/backup/README.md#operation), growth per capture, available space and restore time. Recheck at day 42 and quarterly. If the limit could be reached before the next review, prioritize a tested migration with replay and rollback. Never prune protected history to pass a check.

## Archived weekly experiment

The [frozen protocol](PROTOCOL.md) and original private authority records govern replay. These historical links preserve the original design references.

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
