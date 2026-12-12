# QuantLab | Build roadmap

**Integration status as of 12 December 2026 · No spending or capital authorized by this roadmap**

The first product is a decision about whether one simple rule deserves another hour. The finished lab can repeat that process, preserve failed ideas, observe commitments made before outcomes and stop when the work stops helping. A working lab can end with zero active strategies.

[Research decision](DESIGN.md) · [Calculations and acceptance tests](PROTOCOL.md) · [Data purchases and collection](DATA.md)

## Current handoff

| Workstream | Verified so far | Next checkpoint |
|---|---|---|
| S0–S1 · Research contract and development | Registration, development report, replay and owner decision recorded | Retain each run and its original revision |
| S2 · Frozen evaluation | The rule and evaluation window are frozen at `3ad80b7`. No release claimed at this handoff | Validate the registered inputs, release once, replay and record the owner decision |
| S3 · Paper operation | Recovery and missed-week drills passed on synthetic data | Wait for H2 before starting H3. Follow the recorded disposition |
| [Pi collection](collector/README.md) | Weekly SPY/BIL collection verified. Daily ten-ETF timer, quota sharing and revision checks deployed | Verify the first live daily receipt after 18:15 New York time on 14 December |
| [Backups and alerts](collector/backup/README.md) | Both encrypted repositories restored. Timer, deployment and coverage checks active | Confirm the first daily receipt survives restore and reaches the Mac monitor |
| [Market data and dashboard](market/README.md) | Versioned Parquet, DuckDB queries and the offline health page verified. The integrated dashboard pins a development run while market health refreshes | Confirm all ten symbols appear in the same daily capture. Continue tracking the two SPY volume and eight cash differences |

The dashboard joins the ten feature branches integrated at `87d7b88`.
The CLI now renders archived runs and shares stress checks with the evaluator.
The specs, protocol and research lockfile remain unchanged from `3ad80b7`.
Use that original clean checkout and its environment for the frozen workflow. The private run journal
takes precedence over this dated summary. EODHD remains a secondary comparison.

### Verify the combined build offline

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

Check the named skips in the output before claiming full coverage. The encrypted
restore drill needs Restic. The Pi export drill needs Linux, GNU tar and flock.
On the Pi, run the following in a matching checkout to cover the Mac skip.

```sh
(cd collector/backup && python3 -B -m unittest -v test_pipeline.ExportUnitTests)
```

## Sprint map

| Sprint | Delivery window | Your total attention | Exit |
|---|---|---:|---|
| S0 · Contract | Start of weekend | 30 min | Dated question, locked interfaces and hand-calculated examples |
| S1 · First research result | Saturday | 120 min | Replayed development report with a decision to finish, fix or stop |
| S2 · Frozen evaluation | Sunday if ready | 90 min | One protected result, adverse cases, human verdict and intact replay |
| S3 · Prospective operation | Next eligible weekend through week 5 | ≤3 h/week | Timely commitment, later reconciliation, corrections and misses retained |
| S4 · Product review | Day 42 | ≤3 h that week | Continue, simplify, pivot or close, with costs and owner time |
| S5 · Conditional extension | Weeks 7–12 | ≤3 h/week | One justified improvement or one new research decision, with a stop condition |
| S6 · Long-run review | Quarter ends, then annual anniversaries | ≤3 h in a review week | Maintain the evidence, retire the idea or request a separate risk review |

All weekly limits include operations, research and review. Reserve up to two additional hours for exceptions. Never carry unfinished work into an over-budget week. The first report takes priority over completing S2 on Sunday.

## Research dashboard roadmap

**Integrated into `main`** · The [offline dashboard](README.md#open-the-research-dashboard) includes a research summary, synchronized charts, a shared date range, trade markers, rolling performance, relative wealth, return distributions and drawdown recovery.

The priorities below guide dashboard work within the S0–S6 schedule and weekly time budget. Keep exploratory views separate from the frozen verdict. Use synthetic inputs for development and verification. Preserve the original revision for replay, and leave the registered rule, scoring window and thresholds unchanged.

### P0 · Integration and reliability

- [x] **Integrate the dashboard with the application.** The CLI and market health adapter share a regression test. It refreshes health twice with the synthetic archive offline and checks the selected run, archived figures and replay status.
- [ ] **Make data quality visible.** Show the source, capture time, missing sessions, stale prices, revisions and unresolved differences. Distinguish current feed health from the snapshot used for the displayed result.
- [ ] **Automate browser regression tests.** Cover desktop and mobile layouts, both themes, keyboard and touch controls, linked dates, trade details and exports. Compare displayed values with synthetic fixtures and verify that the page works offline.

### Next dashboard sprint

After P0, prioritize these five items in order. The sprint brings metric drill-downs forward from P2 so researchers can trace the new charts to their source observations.

| Order | Feature | Acceptance check |
|---|---|---|
| 1 | Market regime analysis | Define rising, falling, volatile and quiet conditions before reviewing outcomes. Use only information available at the start of each interval. Show sample sizes, unclassified intervals and benchmark differences. |
| 2 | Interactive attribution waterfall | Reconcile SPY exposure, timing and trading costs to the saved net log growth difference versus SPY. Show the corresponding relative wealth separately. |
| 3 | Rolling excess-return heatmap | Show annualized strategy minus benchmark returns in percentage points by ending month and 1Y, 3Y or 5Y horizon. Select a cell to inspect the exact window in Timeline. Distinguish incomplete history from zero. |
| 4 | Robustness and uncertainty | Compare the four saved stresses with the original thresholds. Show the 5th–95th percentile ranges for both block lengths and explain why they cannot establish odds of success. |
| 5 | Metric drill-downs | Open each headline metric to see its definition, scoring dates and underlying observations. Returning restores the benchmark, chart dates and pinned session. |

### P1 · Complete the quantitative research views

- [ ] Deliver sprint items 1–4 against the [calculation protocol](PROTOCOL.md). Label overlapping windows and show unavailable results explicitly.
- [ ] **Drawdown anatomy.** Compare loss avoided, missed rebound and the compounded difference on common SPY episode dates. Link each episode to its trades. Keep open declines separate from completed recoveries.

### P2 · Navigation and presentation

- [ ] Deliver sprint item 5 and add a keyboard command palette for views, metrics and dates.
- [ ] Save chart layouts, benchmark, dates and density locally per run. Offer compact, standard and expanded layouts with a reset option.
- [ ] Add presentation mode and chart exports that retain the run ID, evidence stage, benchmark, date range and units.

### P3 · Forward monitoring and review

Use the paper workflow only when H2 permits it. Keep historical results and prospective observations in separate series.

- [ ] Compare paper outcomes with frozen assumptions. Show elapsed opportunities, timely commitments, missed decisions, unresolved marks and drift in exposure, costs and drawdowns.
- [ ] Link each signal to its recorded commitment, later reconciliation and any corrections. Reconstruct what was known at a selected cutoff without applying later revisions.
- [ ] Build a searchable journal of hypotheses, evidence, owner decisions and closed ideas. Use it for the day 42 review of decision value, owner time and spend.

## Who works where

These are short coding assignments. A single local CLI runs the finished lab. No agents stay running. Agent agreement cannot validate an investment idea.

| Role | Exclusive write area under the proposed checkout | Handoff |
|---|---|---|
| **I · Integration** | Packaging, lockfile, spec, README, `__main__`, `contracts`, `cli`, `records`, `paper`, `report` and integration tests | One runnable revision and one short exceptions list |
| **D · Data** | `ingest`, `calendar`, `validate` and their unit tests | Validated daily rows, provenance and explicit rejection reasons |
| **Q · Quant** | `signal`, `evaluate`, `diagnostics` and their unit tests | Deterministic ledgers, paired metrics and disposition |
| **V · Verification** | `tests/fixtures/` and `tests/acceptance/` | Expected values written from the protocol, failure evidence and coverage gaps |
| **H · Human owner** | Private originals, approval receipts, decisions and protected outcomes | Authorizes the spec, data access, freeze and each business decision |

**Dispatch rule.** Give each agent the task ID, shared base commit, predecessor artifacts, allowed paths and acceptance condition below. Each returns a small diff, command run, observed result, remaining risk and any research choice it influenced. The integration agent alone merges. Use isolated branches or disjoint file ownership. Never let concurrent workers write a common registry, fixture bundle or lockfile. V publishes expected behavior before reading Q's output. A disagreement pauses the affected merge.

Each assignment gets one draft and at most two repair passes. Up to four concurrent coding roles during the build, usually zero in operation. With two slots, run D with Q, then I with V. With one, preserve the same order of evidence and reuse the roles sequentially. Only synthetic inputs go to agents. No secrets, paid calls, external messages, real-data execution, discretionary research loops or protected access.

## Weekend dependencies

A task can start as soon as its listed inputs exist. A later sprint can prepare work before the previous review. Only the owner can advance the evidence stage.

```mermaid
flowchart TD
  A["H0 + I0 · Question and interfaces"] --> D["D1 · Import"]
  A --> Q["Q1 · Ledger"]
  A --> V["V1 · Independent examples"]
  A --> I["I1 · CLI and journal"]
  D & Q & V & I --> J["I2 · Integration"]
  J --> H1["H1 · Development report"]
  D --> D2["D2 · Revisions"]
  Q --> Q2["Q2 · Stress tests"]
  V --> V2["V2 · Failure tests"]
  J --> I3["I3 · Release and paper records"]
  I3 & D2 & Q2 & V2 & H1 --> R["I4 · Integrated restore rehearsal"]
  R --> H["H2 · Freeze → acquire → release once"]
  H --> P["S3 · Observe and reconcile"]
```

### S0 and S1 · Shortest path to a real report

| ID | Needs | Assignment and acceptance | Estimated agent minutes |
|---|---|---|---:|
| H0 | — | Write the dated prior, candidate, rival, thresholds, source limits and action this could change. Approve personal access and identify private storage. | — |
| I0 | H0 | Initialize local Git if absent. Lock the package, CLI, spec and interfaces. Give all lanes one synthetic schema example and schema version. | 30–60 |
| D1 | I0 | Parse two grouped exports. Verify units and a distribution. Mock early close, later inception, stale endpoint, failed write and duplicated session. Publish only verified rows. | 45–90 |
| Q1 | I0 | Evaluate one rule and two passive choices. Test strict tie, overnight gap, fees on both legs and drift of the passive mix. | 45–90 |
| V1 | I0 | Derive independent expected outputs from the [hand cases](PROTOCOL.md#acceptance-checks). Include deliberately wrong answers for same-close fills and double-counted payouts. | 25–50 |
| I1 | I0 | Make registration, fixture, development, record listing and replay work with stub inputs. A forced exception must leave a discoverable run. | 45–90 |
| I2 | D1, Q1, V1, I1 | Merge and run V's cases from a clean checkout. Prove the development route rejects data after 2015. Produce a synthetic report, with no promotion possible. | 20–40 |
| H1 | H0, I2 | Bind the prior, obtain only the development pair, import privately, trace one switch and distribution, replay and record the decision. Stop here if necessary. | — |

**Interface agreement at I0.** D emits a typed session table and manifest. Q consumes only a bounded table, a calendar and immutable settings, returning an ordered ledger and metrics. I stamps time and lineage externally and renders those values unchanged. V tests the CLI with synthetic files and an injected test clock. A schema change requires a new version and rechecking all consumers. Only the fixture route accepts a test clock.

### S2 · Work in parallel, release in sequence

| ID | Needs | Assignment and acceptance | Estimated agent minutes |
|---|---|---|---:|
| D2 | D1 | Add overlap, factor and unit checks. Identical content reuses storage. Corrections create a separate vintage. | 30–60 |
| Q2 | Q1 | Add episode accounting, timing attribution, four stresses, paired uncertainty and ordered decision tests. Show every variant in one release. | 45–90 |
| V2 | V1 | Write black-box cases for duplicate claims, interruption, a stale restore, late data and a missed exit. Closing a series must issue no new target. I4 runs the cases on merged code. | 30–60 |
| I3 | I2 | Implement freeze, exclusive release, ordered paper receipts, missed weeks, reconciliation and closure. Separate current time from replay. | 45–90 |
| I4 | D2, Q2, V2, I3, H1 | Proceed only on H1 approval. Integrate once, rerun V's suite and deliver one candidate revision. Verify synthetic restore, failed-run lookup and replay hashes. | 20–40 |
| H2 | I4 | Privately compare the candidate with Saturday's run as specified below. Freeze, then obtain the evaluation pair. Validate, bind, claim, release, replay and append a verdict. No retuning. | — |

D2, Q2 and V2 may use spare capacity as their predecessors finish. I3 may start while H1 reviews. Pause follow-on work if H1 stops. A failing merge sends only the affected interface back for repair. The evaluation files stay unopened until freeze.

**H2 handoff.** Restore and replay H1 on its recorded commit. Run I4 on the same development snapshot under a new ID. Compare the original targets, fills, costs, passive paths and wealth row by row. New diagnostics may add columns. Block on unexplained changes. Replay the I4 run on its own commit before freeze. Never substitute a new run for the original receipt.

**Capacity.** The agent estimates total 380–760 minutes of work. With four slots and immediate handoffs the longest coding chain is about 160–320 minutes, excluding owner steps, installation delays, quotas and rework. Your weekend plan is 240 minutes plus a 60-minute buffer. At the limit keep the last verified deliverable. If a claim already exists, resume that exact run. Never buy time by opening the period early.

**If the feed fails before H1**, keep the fixture report and bring forward only the free qualification work from S5B. If long history still requires payment, record the precise gap and price before requesting approval. A replacement source requires its own registered data contract. Never fill holes from another vendor.

## S3 and S4 · Operate and challenge the lab

| ID | Needs | Assignment and acceptance |
|---|---|---|
| H3 | H2 | On valid data follow the [weekly cycle](PROTOCOL.md#weekly-paper-cycle). Commit even when unchanged. Record a miss when due. An invalid result permits fixtures only. |
| H4 | H3 | Next weekend reconcile prior marks first. On rejection or inconclusive evidence, finish one operational rehearsal and close. On extension, keep every eligible week and every missed return. |
| V3 | I4 | In parallel with the first operating cycle, verify a fresh synthetic restore reproduces two vintages and a missed week. Escalate only defects. |
| D3 | H4 | Only on a reported data exception, write a synthetic regression and review the source contract. Never repair yesterday's decision with today's file. |
| I5 | V3, H4 | The owner verifies private recovery. Integration uses synthetic regressions from D3 if triggered. Archive the original revision and require a new freeze for material changes. |
| H5 | H0 | At day 42 review the ledger even if the build stalled. Include H4 and I5 if available. Name the actual decision, hours used, missing evidence, remaining cost and next action. |

Use one short operating record per week. Track scheduled weeks elapsed, timely decisions, unresolved marks, revisions, provider minutes, maintenance minutes, review time and spend. Record the unaltered passive alternative and whether the report changed your choice or confidence. No score for activity volume.

**Day 42 decision.** Continue only if a replayable result changed a concrete decision or ruled out a costly action. For an active series target at least five timely commitments per six elapsed opportunities and median maintenance ≤15 minutes. Show numerator and denominator even before six. Simplify after two maintenance weeks over 30 minutes, any week above five total hours, or a repeated missed cutoff. A useful rejection permits a new question. Without a decision, stop infrastructure work and cancel unnecessary renewals.

## One extension at most

For S5 choose one branch at H5. Keep ongoing observations within the same attention budget. Most weeks should require no code changes. Plan at most one integration review per week.

| ID | Trigger and parallel assignments | Join and stopping rule |
|---|---|---|
| S5A · Maintain | Rule merits paper observation and operations work. H keeps the frozen log. V can audit the synthetic clock and costs after an environment change. | At week 12 review eligible weeks, drift, missed exits and cash costs. Leave functioning code alone. |
| S5B · Repair data friction | The [data decision](DATA.md#when-to-change-feeds) is triggered. D prototypes the free alternative against its documented schema. V creates independent unit and action tests. I prepares a separate receipt namespace. | H alone compares overlap. Use the free tier first. Reject failed parity. If accepted, start a new frozen series and retain both histories. No cross-feed stitching. |
| S5C · Change question | A closed ETF study left a specific company forecast worth testing. H chooses one issuer and writes a reason to expect an advantage over last year's same-quarter margin. D maps source fields, Q defines the error and V fabricates an amended filing independently. | I reuses the existing journal. H freezes a single forecast with a dated source passage and baseline before public results. At release score both against the first reported value. Keep later revisions separate. Stop at a memo if provenance or the decision is weak. |
| S5D · Close | No justified work. H records the reason. I provides archive and restore instructions if needed. | Cancel recurring spend, verify recovery and stop scheduling active research. A negative result remains searchable. |

S5C requires a new specification before implementation. Separate forecast accuracy from valuation, investment thesis and realized returns. Do not turn one forecast into a performance claim. No broad equities database is required for this branch.

## S6 · Review by evidence, not elapsed time

- **Quarterly.** H reviews observed costs, drawdowns, missed decisions and discrepancies against the frozen assumptions. D and V work only on documented exceptions using synthetic data. I checks restore and dependency changes in isolation. Archive every change with its reason. Preserve the original series.
- **At each paper anniversary.** Apply the rejection and opportunity checks to paper results alone. Close on economic rejection. Require at least a year, more than one distinct adverse episode, a recovery and no unresolved process failures before even opening a risk review. Sparse evidence stays inconclusive. Continue only with a written reason and another review date.
- **Possible later handoff.** If economic and operational evidence justifies it, Q drafts capacity, tax sensitivity, concentration, loss limits and stop scenarios. V challenges failure modes independently. H must separately authorize any capital, risk plan and execution project. Outside capital also needs a separate professional, licensing and operational review. None is part of this build.

**Completion test.** From a clean checkout the owner can reproduce an accepted result, find a failed idea, reconstruct a week as it was known, explain what changed and shut down without losing the record. Do not fill the backlog after that point.

**First dispatch.** H0 writes the prior. I0 inspects the checkout and prepares the shared contract. D1, Q1, V1 and I1 wait for the same versioned example. No provider subscription, hardware purchase or brokerage account is required to start.
