# QuantLab | Evaluation protocol for trend-v1

Companion to the [design](DESIGN.md), [sprint roadmap](ROADMAP.md) and [data plan](DATA.md). The [local workflow](README.md) covers registration, historical evaluation, paper observation and replay. External documentation checked 12 December 2026.

## Owner workflow and replay

Package `src/quantlab` with build metadata and `__main__.py`. Print identifiers and the expanded replay command in each report. In a clean checkout of the recorded commit, set `QL_HOME` to a private, restored archive and `UV_PROJECT_ENVIRONMENT` to a local, nonsynced virtual environment. Use the recorded interpreter and uv version. Allow package installation once, then run with networking disabled.

```sh
uv sync --locked
uv run --locked --offline python -m quantlab fixture
uv run --locked --offline python -m quantlab replay --run "$RUN_ID" --snapshot "$SNAPSHOT_SHA256"
```

The fixture command uses committed, invented rows and marks the run and its result artifacts as synthetic. For development replay, use the two IDs from the original receipt. Verify input, calendar, spec, lock and code hashes. Rebuild the canonical ledger and metrics, then render the report again using its original run ID. Keep run IDs and receipt times outside the canonical ledger and metrics hashes. Decisions bind the verified report hash and replay ID.

For a paper replay, `SNAPSHOT_SHA256` identifies a **manifest of the entire recorded sequence**. Pin the frozen code, spec, schedule, ordered snapshot hashes, cutoffs, commitments, misses, fills, marks, corrections and terminal state. Reject any missing parent or changed order. Replay uses recorded clocks, never wall time. Restore copies are read-only for release purposes.

### Separate the research freeze from the data receipt

| Proposed action | Required transition |
|---|---|
| `register specs/trend-v1.toml --prior PATH` | Bind the dated prior from H0. Record hypothesis, rival, calendar, costs, benchmarks, variants, metrics, thresholds, access rules, review dates and prior knowledge before opening prices. |
| `prepare-development --registration ID --source PATH` | If the owner already has full-history downloads, create validated bounded copies after registering. Preserve the originals privately and record original and selected hashes and a CSV row map for tracebacks. Record any prior look in the owner prior. |
| `develop --registration ID --bundle PATH` or `--prepared ID` | Pass only bounded inputs to the development evaluator and its replay. Run the [input checks](#records-and-input-checks), produce an exploratory report and replay it from a clean checkout. No model selection planned. Log any change of mind. |
| `freeze --spec trend-v1 --dev DEV_ID --candidate CANDIDATE_ID` | Owner seals a clean commit, locked environment, development snapshot, expected source and date ranges, decision criteria and all comparisons. Pin the first paper weekend and schedule. Refuse dirty or untracked source. No protected prices needed. |
| `evaluate --freeze ID --bundle PATH --release-once` | Owner obtains the new files after freeze. Validate and seal the exact snapshot ID in a second receipt. Atomically claim the family's single release before computing outcomes or revealing outcome-bearing diagnostics. Run all registered comparisons together. |
| `decide --run ID --disposition finish --note NOTE` | After development replay, append the owner's decision. Keep the computed disposition visible even in disagreement. |
| `observe --freeze ID --bundle PATH --through SESSION` | Reconcile outstanding paper marks independently of whether a new commitment is eligible. Append a timely target or a due miss. |
| `observe --freeze ID --bundle PATH --through SESSION --reconcile-only --close` | Reconcile remaining marks without generating a target. Close the series only when nothing remains pending. Later submissions cannot reopen it. |

The owner runs real commands in a separate personal account or with private storage unmounted from the assistant's environment. No command flag or Git ignore rule enforces read isolation. Keep evaluation files, screenshots and reports out of routine development. Give the assistant code and synthetic examples.

**One release across related work.** Maintain one private trial index by question, market and evaluation window. Record proposals, discarded variants, prior looks and overlaps with other studies. Changing a ticker alias, threshold, agent, vendor or freeze ID cannot create fresh evidence. The owner reviews similar families before registration.

Before a claim, expose only structural validation status and fixed data-quality checks. A structural failure permits a logged replacement if outcomes stayed hidden. Use an exclusive atomic claim in the authoritative archive keyed by family and window. A leak or claim consumes the period. After interruption recover only the identical run. Fail closed if an older backup leaves consumption uncertain. Preserve all attempts. Revisions informed by results are exploratory. Replays add no evidence. These conventions provide no independent audit.

## Records and input checks

| Persist privately | Minimum fields |
|---|---|
| Snapshot manifest | Provider, URLs without tokens, terms reference and date, ticker/identity, settings, timezone, currency, expected span, file hashes, row counts, parser and calendar versions, normalized hash, prior vintage ID and diff. SHA-256 of canonical settings plus ordered file hashes identifies content. Separate retrieval receipts preserve repeated fetches. |
| Session row | Unique instrument, session date and vintage. Store raw OHLC, as-traded volume and original unit basis, adjusted close, session close UTC, vendor publication UTC if supplied, first seen UTC, retrieval UTC and availability basis. Preserve original bytes. Track action type, effective date, ratio or amount and source where observed. |
| Experiment and event | UUID, family, parent, revision, status, UTC, actor, stage, hypothesis, full spec, code SHA, tracked diff and untracked source hashes if dirty, Python/OS/package versions, seed, data IDs, AI model/version if known, prompt or private archived text and hash, influence and objections. |
| Outputs | `ledger.csv` with source row keys, signal, prior/target weights, modeled cutoff, actual paper commitment when applicable and simulated fill times, gross return, turnover, fees, net wealth and drawdown by series. `metrics.json`, uncertainty, warnings, errors, report, artifact hashes, conclusion and separate owner decision. |

Create a durable `started` event before parsing or running. Append numbered, exclusive-create events for completion, failure, abandonment, supersession, replay and decisions. On startup flag orphaned starts as interrupted. List all attempts by family including failures before metrics. Every output carries separate data-kind and stage fields. Permit exploration, selection, frozen historical and prospective paper. Reserve live as disabled. Forbid pooled scores across stages.

**Time and revisions.** Distinguish exchange close, vendor publication if known, retrieval and first local observation. Use the system's receipt time as a conservative availability bound if manual download time is unknown. Historical Sunday availability is assumed. A model or human may know the period. Weekly observations use actual committed inputs. Never use a historic timestamp as proof of prospective availability.

**Limit hindsight.** Even date-limited exports can incorporate later payouts. For each development series, multiply adjusted closes by the last development raw close divided by its adjusted close before exposing them. Keep the originals private. Evaluate signals on prefixes ending at the eligible session. Later arrivals may score a paper decision but cannot change its target. Rebasing cannot remove corrections or recreate historical vintages.

**Validate before publication.** Require identical unadjusted and adjusted keys per symbol, exactly one row per expected core session, finite positive prices and volume in verified units, internally consistent OHLC and the expected final session. Reject the wrong session setting, wrong currency, out-of-span or missing observations. Only the documented pre-start BIL exclusion is allowed. Require 220 SPY rows and 20 liquidity rows per fund before the first signal. No forward fills. Halt on disappearance pending documented delisting proceeds.

**Action checks.** For adjusted close `A` and raw close `P`, compare neighboring `A/P` ratios. [Marilux's SPY convention](https://marilux.dev/en/data/SPY/) implies a prior-to-current factor ratio of `1 − distribution / prior_raw_close` on a simple ex-date. [BIL's 2017-11-30 reverse split](https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf) implies 2 absent other events. For real data check that split only inside the protected import. Before freeze use synthetic events. Check one [issuer distribution](https://www.ssga.com/us/en/intermediary/resources/documents/etf-dividend-distributions) per fund per bundle where available, and suspicious jumps. Keep the checks and unresolved gaps. Samples cannot certify all actions.

**Overlap.** Bind all originals to one batch. Compare the 2015-12-31 signal using both complete lookbacks. Do not compare a signal until its lookback is complete. For the shared 2015 window and each later weekly overlap, compare raw prices and adjacent adjusted returns, never adjusted levels across vintages. Uniform rebasing cancels except for rounding. Flag raw changes, adjusted-return differences above 1 bp or a changed eligible target at any precision. Investigate before release. Preserve every revision separately. A corrected historical series never overwrites a committed paper target.

**Storage.** Stage locally, validate, hash and atomically rename on the same volume. Duplicate content reuses storage with a new receipt. Failure exits nonzero with an explicit reason and leaves the prior snapshot intact. Never treat that snapshot as a fresh update.

### Weekly paper cycle

At freeze list 52 weekly opportunities in New York time, starting with the next full weekend after the planned release. Extend in advance if still active. H2 authorizes the operating series only after a valid release. Record any elapsed scheduled opportunities as missed if release was late. Never move the start to hide misses. Pre-entry rows supply warm-up only. A rejected or inconclusive study ends after its first operational target and subsequent reconciliation. If the first two scheduled rehearsal opportunities both fail, record the failure and close without replacing missing targets.

1. **Reconcile** the last timely target using the first accepted batch covering its expected fill. Apply both closes of each newly marked interval from one vintage. Append fill and return events to the original ID. Missing fills leave valuation pending. Late receipts can reconcile past marks.
2. **Commit** only between Saturday 08:00 and Sunday 18:00 in America/New_York. Require the scheduled week-end bars, both file receipts and any known publication times no later than actual commitment. Log week, freeze, hashes, mean, input close, previous holding, target and next fill session by system UTC. Exclusively create a record for (freeze, scheduled week), including unchanged targets. A second attempt cannot replace it. Do not allow backdating.
3. **Miss** only after the deadline. Failed imports before the cutoff stay pending and may be retried. After a miss carry the actual holding or pre-entry cash, respecting previously committed fills. Start both passive controls with the first timely entry. Keep missed weeks and their actual held returns in the paper series. Detect skipped weeks on next invocation. Never insert a hypothetical catch-up trade. At the next timely decision compute from the actual carried holding. Distinguish market performance from process failures.

**Recovery.** At most one manual retry within the three-download allowance. For the fallback use two EOD, two split and two dividend calls per batch, at most two retries per call on timeouts, 429 or 5xx with backoff and Retry-After. Stop on entitlement errors. [Pricing](https://eodhd.com/pricing/) lists 100,000 calls/day and 1,000/minute paid, 20/day and 20/minute free. The [limits FAQ](https://eodhd.com/help/limits) gives a general 1,000/minute. Cap locally at 18/day and 10/minute. After downgrade the one-year overlap cannot repair a longer outage. Reconstruct volume using [all subsequent splits through the retrieval vintage](DATA.md#when-to-change-feeds). Keep any key in a personal keychain, inject at runtime and redact request URLs and exceptions.

Back up development before the restore rehearsal. After freeze, release and each weekly update copy private data, journal, code bundle and lockfile to independent encrypted storage. Check hashes. On day two and quarterly thereafter restore to an empty directory, replay a run and locate a failed variant. Alert below 5 GiB free. Never prune frozen inputs to make a run pass.

## Decision calculations

**Ledger.** Earn `A[t]/A[t−1] − 1` on each previous holding. Mark first, then trade. These are vendor total-return proxies, with no extra distributions. Use the raw close for the fill proxy. With fee fraction `c`, initial invested value is `wealth/(1+c)`. A full switch leaves `wealth × (1−c)/(1+c)`. Holding costs zero. For the passive mix split initial invested dollars 80/20 once and compound each sleeve separately. Never reset its weights. Mark to the same final close. Use unrounded values for tests and decisions.

**Risk and exposure.** CAGR uses elapsed calendar days from the common first fill divided by 365.25. Measure maximum of `1 − wealth/running_peak`, including pre-fee starting wealth. Report recovery dates or open drawdowns, volatility scaled by √252, daily SPY beta, average earned equity weight, turnover (both legs/pretrade wealth), fees, and gross and net growth. Report the passive mix’s minimum, mean and maximum equity weight. A completed exit cycle starts on a switch from SPY to BIL and ends on reentry. Initial BIL and terminal open positions affect returns even if they do not count as cycles. Flag each leg above 0.1% of trailing 20-session median raw dollar volume through the decision. This screen cannot establish depth.

**Common stress episodes.** On the passive SPY net wealth path, take the latest running peak before a decline, starting with initial cash. A fall of at least 10% qualifies. Multiple crossings before recovery to that peak belong to one episode. End at first recovery, then start looking for another peak. Retain a terminal open episode with its recovery censored. Use the first occurrence of the lowest wealth within each episode as the trough. Report the dates and number of episodes separately from the number of trades.

For each portfolio compute the signed loss `1 − wealth[trough]/wealth[peak]` and subsequent gain `wealth[recovery]/wealth[trough] − 1` on those exact dates. For open episodes show rebound to latest mark separately. Relief is SPY's signed loss less the rule's. An extension requires positive relief in at least two distinct qualifying episodes and at least one recovery. Report the worst missed rebound versus both controls. Episodes can still be dependent.

**Attribution only.** For each earned interval let `z` be the prior SPY weight (0 or 1), `p` its sample mean and `g` the difference between SPY and BIL log growth. The rule's log wealth relative to SPY must reconcile to

```text
less equity       (p − 1) × sum(g)
timing          + sum((z − p) × g)
trading costs   + sum(log(rule fee multiplier) − log(SPY fee multiplier))
```

Include entry once. This identity explains the realized path. It does not simulate a tradable constant-weight portfolio or establish predictive skill.

**Decision checks.** Apply [the ordered decision table](DESIGN.md#decide-before-seeing-results) to the base run only. Never let a shortage of trades excuse a rule that fails the economic limits. For extension require all of the following.

- Vary only one assumption per stress. Use 180 and 220 sessions, then 15 bp per leg, then second subsequent close for every fill. Apply execution and fee changes to all portfolios. For the delay case retain initial cash until the common delayed entry. Every stress must preserve positive relief versus SPY. The cost and delay stresses must also keep annual growth cost ≤2 points versus SPY.
- Sum daily net log growth differences **against the passive 80/20 mix** by calendar year and remove the largest contributing year. Require a positive remaining sum. Keep original weights and paths. This measures concentration, not a simulated rerun.
- Resolve all liquidity warnings with documented evidence. Missing diagnostics block extension. No substitution of a different variant. Report the base and four dependent variants, all additional attempts and separate release counts. [Repeated search](https://www.nber.org/papers/w21329) weakens evidence.

**Uncertainty.** On historical base runs resample paired post-entry daily net returns in [circular blocks](https://bashtage.github.io/arch/doc/bootstrap/timeseries-bootstraps.html) of 126 and 252 sessions. Use common indices for all portfolios, 2,000 draws per length, NumPy PCG64 seed 1729 reset per length, trim to original length and apply entry once outside the sample. Show 5th–95th percentiles of relief and growth cost. These describe sensitivity to paths of realized returns. Never use resampled drawdowns to inflate observed episode counts. They break position continuity at joins, omit selection uncertainty and contain few distinct crises. Never interpret them as odds of success. Daily intervals do not overlap. Future fitted forward labels require purging boundary-crossing observations and spacing folds by the unresolved horizon.

## Acceptance checks

| Independent challenge | Must observe | Does not establish |
|---|---|---|
| Replace every later bar with extreme valid prices, append a future split and inject a row first seen after the paper cutoff | Prior decisions and saved receipts identical. Uniform scaling of the entire signal window leaves the target unchanged. | Vendor's historical vintages or absence of AI hindsight. |
| [Christmas week 2026](https://www.nyse.com/trade/hours-calendars) and a synthetic 10% gap in SPY while holding flat BIL | Use Thursday Dec 24 early close, commit by Sunday Dec 27, simulate entry at Monday Dec 28 close. Earn none of SPY's pre-entry gap. An exact mean tie selects BIL. | Ability to fill at the displayed price. |
| Start with $100.05. Buy at $100, pay $0.05. A $2 distribution takes raw close to $98. A 1-for-2 reverse split takes it to $196. Adjusted closes are 196, 196, 196. Then switch and earn 2%. | Wealth stays $100 through both events. After the sale $99.95 remains. New exposure is $99.900050. Finish at **$101.898051** within $0.000001. A doubled dividend or missing leg fails. | Correct treatment of every real corporate action or tax. |
| The prior raw price is $100. On a $2 ex-date the raw close is $99. | The primary vendor proxy earns 99/98 − 1, about 1.0204%. An exact cash credit gives 1%. Do not combine them. | A broker's reinvestment convention. |
| Fee-free $100 control. SPY rises 25% then falls 20%, BIL flat. The rule holds SPY then BIL. | The passive mix goes $100 → $120 → $100. A daily 80/20 reset would finish at $100.80. Rule ends at $125. Attribution is zero exposure effect and log(1.25) timing. | That a real signal predicted this path. |
| Synthetic drawdowns of 25%, 19%, 20% and annual growth of 10%, 8%, 9% for SPY, rule and mix. Two distinct qualifying declines with recoveries and two exit cycles. | The rule clears both SPY hurdles but sacrifices growth versus the mix. Expect an inconclusive classification. Reduce mix drawdown to 19% and expect archive. Neither fixture may trigger a real decision. | Whether the preferences suit an investor. |
| Alter only a later adjusted series by uniform scaling. Separately revise a single bar enough to reverse a saved target. | First comparison passes within rounding. Second is quarantined without rewriting the logged decision. | Completeness of issuer records. |
| SPY wealth 100 → 89 → 92 → 88 → 100 → 89 → 100. The rule switches several times before the first recovery. | Count two episodes, with losses of 12% and 11%. The first five marks alone contain one episode and cannot support extension. | Independence of market shocks. |
| A scheduled exit is missed. SPY loses 20% while BIL is flat. A valid file arrives late. | Keep the 20% loss and one miss, no backdated sale. Reconciliation-only never emits another decision. | Real execution cost. |
| Competing release requests, two writers targeting the same week, then a stale backup | Exactly one valid claim and one commitment. Stale recovery permits replay only. Permuting the paper manifest fails. | Protection against deliberate owner tampering. |
| Restore in a clean checkout, then alter one raw byte | Identical canonical hashes on the first run. Refusal before calculation on the second. | Accuracy of an unchanged file. |
| Drop Friday, duplicate a session, supply a zero close, kill ingestion before rename, attempt late paper entry | Visible failure or explicit miss, no stale target, last good snapshot intact. | Vendor uptime or all silent data errors. |
| Force a crash, a loss, a superseded spec and a second release | All records discoverable, old results preserved, repeat release blocked. | Tamper-proof records. |
| Request protected rows from development, merge stages, rename a fixture or backfill a missed week | Access denied, mismatched lineage rejected and no synthetic, replay or historical output labeled prospective. | Independent proof of a local clock or owner conduct. |
