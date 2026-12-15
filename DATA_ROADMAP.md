# QuantLab data roadmap

**14 December 2026 · Wave 1 shipped · Batch report built · Both studies awaiting evidence**

**Collect broadly, check every delivery automatically and qualify only the data a study will use.** Keep acquisition running within its safeguards. The first batch report reproduces the warning baseline and checks individual missing sessions and unmatched action dates. Five warning types cover **844 of 906** US ETF histories in review. [Acquisition](HISTORIAN.md#recurring-acquisition) · [Batch report](WORLD_SCREEN.md#batch-quality-report)

[Priorities](#near-term-data-priorities) · [Design](#recommended-design) · [First batch report](#first-batch-report) · [Collection](#grow-the-worldwide-archive) · [Futures and options](#futures-and-options-pilots) · [Wave 1](#wave-1-completed) · [Audit](#lessons-from-the-first-audit) · [Study blockers](#immediate-work) · [When to stop](#when-to-stop-investigating) · [Next studies](#next-studies) · [Backlog](#future-backlog) · [Research](#research-findings)

## Near-term data priorities

Run acquisition verification and batch evaluation in parallel. Choose the first cleaning rule after sampling. Review the effort split after two recurring worldwide runs and their verified restores.

| Order | Share of effort | First deliverable | Acceptance check |
|---|---:|---|---|
| 1 · Acquisition | 45% | Reconcile daily reservations, receipts, imported rows and restore coverage. | Show net progress against the [remaining queue](#grow-the-worldwide-archive), including failures, disk growth and backup lag. |
| 2 · Evaluation | 30% | Run the [batch report](#first-batch-report) on new deliveries and review the session and action-date sample first. | Reproduce the baseline, identify untested cases and draw a small sample including screened histories. |
| 3 · Batch cleaning | 20% | Preview one evidence-backed rule on the affected group. | Account for every change and quarantine. Replay twice with identical results and zero unrelated changes. |
| 4 · Active studies | 5% | Reopen [Q1 or Q2](#immediate-work) when evidence changes. | Clear a named blocker or record what would justify another attempt. Keep the original study gates. |

**Measure progress** by newly restored complete histories, histories checked automatically, and manual minutes per 1,000 completed histories. Count study releases separately. A falling warning count can reflect a different market mix or a weaker test. Compare rule changes on the same frozen sample.

## Recommended design

Keep the existing SQLite archive, DuckDB projection and Python checks. Add two private outputs, a batch report and a versioned set of proposed changes. Keep both outside Git. The first two stages already run.

| Stage | Responsibility | Boundary |
|---|---|---|
| 1 · Preserve | [Historian](HISTORIAN.md) stores original responses, request identity, receipt times and hashes. Reuse saved jobs within a vintage. | Store a later refresh as a new vintage. Identical bytes can share storage while each actual delivery retains its own receipt. Never infer a transfer time from a copy. |
| 2 · Normalize | [DuckDB](WORLD_DATABASE.md) decodes a fixed receipt prefix and screens affected addresses. Trace a row by vintage, receipt ID and source ordinal. | Keep raw and adjusted fields, rejected rows and duplicate observations distinguishable. Market and code identify a request. Research needs a dated instrument and venue match. |
| 3 · Evaluate | Read a verified checkpoint after the maintenance writer releases it. Emit a small JSON report and a review table with counts, examples and source references. | Defer on lock contention. Mark stale, partial or unverified reports explicitly. A failed report cannot publish a clean result or consume provider quota. [DuckDB concurrency](https://duckdb.org/docs/current/connect/concurrency) |
| 4 · Derive | Apply reviewed transformations to a separate view or export. Keep unknowns visible. Rebuild the affected scope when inputs change. | No mutation of originals or the verified projection. Reuse [action decisions](ACTION_CORRECTIONS.md) for eligible ETF snapshots. A new snapshot needs fresh validation. |
| 5 · Release | Use the existing [study review](STUDY_REVIEW.md) for the exact fields, dates, evidence, assumptions and intended trades. | A screen or cleaned export grants no research approval. Keep prior releases replayable. |

**Handle revisions explicitly.** Record the economic date, provider publication time when supplied and actual UTC receipt time separately. Compare overlapping vintages on matched instruments and fields. Separate added and removed rows, changed raw observations, changed actions and historical adjusted-price recalculations. Recompute the full affected adjustment path when an action changes. [EODHD overwrites corrections and recalculates adjusted history](https://eodhd.com/help/methodology). A current download cannot establish earlier availability.

## First batch report

The [report command](WORLD_SCREEN.md#batch-quality-report) reproduces these counts from a read-only projection. It reports candidate session gaps and classifies unmatched action dates. The maintenance worker can publish a private snapshot after a verified refresh. Adjustment and large-move priorities use the existing screen findings.

The [first audit](WORLD_BATCH_AUDIT.md) reviewed all 12 sampled histories and excluded 520 bars across four ETFs from a derived export. After the [Global X group review](WORLD_BATCH_AUDIT.md#global-x-group-review), the first checkpoint has 1,296 proposed exclusions across 17 ETFs using documented trading dates. It ranks 412 histories with unresolved zero-volume boundary rows. Review unmatched action dates separately, starting with EFAS and CGCV.

The [maintenance reports](WORLD_MAINTENANCE.md#inspect-the-last-run) now publish daily receipt and recovery counts, a cleaning preview diff after a verified projection change, and quality coverage for non-US histories from a pinned baseline. The first recurring window includes a bounded sample from London, Toronto and Xetra before the main history queue. Choose the first venue calendar to validate after those receipts land.

**Baseline from the December 14 morning archive.** Use vintage `2026-12-13`, screen v2, 8,784 receipts, source SHA-256 prefix `b9eda460490b`. Filter [`quality_queue`](WORLD_SCREEN.md) to both `screen_status='REVIEW'` and `severity='REVIEW'`. Count distinct market and code pairs per group. Keep all reasons for diagnosis. The third column counts each address only at its first matching group in this order.

| Check in order | Matching addresses | Newly covered | First diagnostic |
|---|---:|---:|---|
| Sessions and event dates · `calendar_gap`, `missing_event_bar` | 430 | 430 | Compare observed sessions with the verified venue calendar and listing interval. Separate closures, uncertain trading status, price gaps and event dates without a bar. |
| Adjustments · `action_adjustment_gap`, `unexplained_adjustment` | 278 | 200 | Check currency, split units, missing actions and both [return conventions](#what-a-price-or-return-represents). Report the residual in basis points. |
| Large moves · `large_adjusted_move` | 369 | 214 | Compare raw and adjusted returns, nearby actions, trading gaps and independent quotes. Preserve genuine extremes. [NIST outlier guidance](https://itl.nist.gov/div898/handbook/eda/section3/eda35h.htm) |
| All other review reasons | 104 | 62 | Retain individual reasons and examples. Escalate recurring patterns or material study risks. |

These are **warnings to investigate**, with no estimate of how many can be fixed. For example, 264 grouped `missing_event_bar` findings across all statuses represent 256 distinct addresses, of which 248 are in review. Among those 248, only 13 of 2,435 unmatched events fall on weekends. Check listing dates and session conventions before attributing a missing bar to a calendar issue.

<details>
<summary>Reproduce the four counts in DuckDB</summary>

Use a [read-only connection](WORLD_DATABASE.md#query-the-private-database) and check the vintage, receipt count and digest in `checkpoint` first. A later checkpoint describes a different batch. The query returns the four groups in table order.

```sql
WITH matches AS (
  SELECT DISTINCT market, code,
    CASE
      WHEN reason IN ('calendar_gap', 'missing_event_bar') THEN 1
      WHEN reason IN ('action_adjustment_gap', 'unexplained_adjustment') THEN 2
      WHEN reason = 'large_adjusted_move' THEN 3
      ELSE 4
    END AS priority
  FROM quality_queue
  WHERE screen_status = 'REVIEW' AND severity = 'REVIEW'
), ranked AS (
  SELECT *, min(priority) OVER (PARTITION BY market, code) AS first_match
  FROM matches
)
SELECT priority, count(*) AS matching,
       count(*) FILTER (WHERE priority = first_match) AS newly_covered
FROM ranked GROUP BY priority ORDER BY priority;
```

</details>

### Acceptance checks

1. **Account for the whole directory.** Collapse addressable listings to distinct addresses before joining `coverage`. Retain unsupported entries, identity collisions and pending directories separately. Reconcile untouched, partial and complete addresses. Distinguish pending endpoints, saved empty lists and rejected rows. An empty action list cannot establish that no action occurred.
2. **Show what each test covered.** Report eligible, tested, failed and unknown counts by market, instrument type, active or delisted status and reason. Separate distinct addresses from event occurrences. Include representative dates and receipt references. The current gap rule checks intervals over 14 calendar days. Add a missing-single-session test on known schedules using [exchange_calendars](https://github.com/gerrymanoim/exchange_calendars). Leave uncertain venue, listing period or trading conventions unknown. Never assign all US instruments the same schedule by default.
3. **Verify the report itself.** Pin the full checkpoint digest, schema, screen, calendar and report versions. A rerun must reproduce counts, examples and sample selection. Compare new results with the preceding report, separating new arrivals from changed findings on existing addresses. Recheck histories affected by a later directory. Confirm an incremental result matches a full rebuild on a fixed batch.

### Sample before cleaning

All 38 blocks and 510 of 906 reviews came from the 1,005 delisted ETF addresses. The other 396 reviews came from 1,876 active addresses. Keep both groups visible to avoid quietly removing failed funds from later research.

Start with **12 histories**. Randomly draw three active and three delisted addresses from each of `SCREENED` and `REVIEW`. Save the seed, population sizes and selected IDs. Check a specific event or expected session in each, including potential misses in screened histories. Record confirmed error, explained difference or unresolved, with the source and field checked. Cap the initial manual pass at one hour. This is a diagnostic sample. Estimating error rates would require a larger [stratified audit](https://online.stat.psu.edu/stat506/Lesson06) with appropriate weights and uncertainty. Keep known trouble cases separate as regression tests.

**Choose one rule** by distinct histories helped, likely economic impact and verification effort. Start with a documented unit conversion or proven duplicate if supported. Validate the rule on separate examples from the affected group before applying it broadly. If evidence is insufficient, improve the diagnostic and leave values unchanged. Never interpolate trades, silently move dates, delete outliers or merge distributions merely because dates match.

**Require a preview and replay.** Record rule ID and version, scope, original receipt and ordinal, expected prior value, proposed value, reason and evidence hash. Reject stale or conflicting changes. Count changed, unchanged and quarantined rows. Compare expected and actual rows in both directions with [`EXCEPT ALL`](https://duckdb.org/docs/current/sql/query_syntax/setops) to preserve duplicates. Test BIL’s reverse split, IEF’s omitted payment, a genuine jump and two valid same-day payments. Reapplying a rule must never double a conversion. Removing it must reproduce the original projection.

### Group the findings and replay a cleaned dataset

Run the review queue and export against the same replay-verified quality snapshot. This example scans repeated price blocks for 2015–2026 and tests BNE's reviewed trading dates. Save the results in a private directory.

```sh
maintenance="$HOME/Library/Application Support/QuantLab/Market/Historian/maintenance"
private="$(mktemp -d)"
install -m 600 "$maintenance/batch-quality.json.gz" "$private/quality.json.gz"

uv run --offline --locked python -B -m quantlab.world_review_queue 2015 2026 \
  --quality-snapshot "$private/quality.json.gz" \
  --baseline "$maintenance/venue-coverage-baseline.json.gz" \
  --out "$private/review-queue.json"

uv run --offline --locked python -B -m quantlab.world_clean_dataset \
  --quality-snapshot "$private/quality.json.gz" --address US:BNE --out "$private/cleaned.json"
uv run --offline --locked python -B -m quantlab.world_clean_dataset \
  --quality-snapshot "$private/quality.json.gz" --replay "$private/cleaned.json"
```

The queue groups exact reviewed exclusions, unresolved trading bounds, missing sessions, action mismatches and repeated price blocks. Each group includes evidence examples and a suggested check. Count histories with new receipts separately from warnings on the new receipts themselves. The repeated-block scan counts matching blocks and groups exact sets of histories across quarters so one investigation can cover the same recurring pattern. These counts can overlap other findings. Prioritize a cause affecting several histories, then verify it on a small sample.

The export records its checked archive prefix, exact listing identity, rule version, retained bars, and the original value and evidence for each exclusion. It preserves dividends, splits, rejected rows and the original screen findings. Adjusted closes retain the source calculation. Replay rebuilds the artifact and verifies the checksum. A separate build with `--without-exclusions` reproduces the complete normalized price input. Use the current database only while it matches the pinned quality snapshot. After it advances, rebuild a separate private projection [through the artifact's receipt count](WORLD_DATABASE.md) from the archive, verify that prefix, and pass it with `--database`. Keep the quality snapshot with the derived artifact.

For the first 2026 non-US sample, a complete, unambiguous, readable price and action trio can join the export with another `--address`. Its rows pass through until a reviewed trading-date rule is available. The sample's independent session-date screen requires an exact venue, listing identifier and quote unit match. It checks only the observed overlap with the pilot audit year. The file records observed dates separately from documented trading dates. Research qualification remains a separate step.

### Run the batch review automatically

After both manual checks pass on a new verified checkpoint, the [Mac installer](collector/install-world-batch-review-mac.sh) checks the accepted batch directory and can activate the published release. Run `sh collector/install-world-batch-review-mac.sh --check "$accepted_batch"` to validate the private seed and `--activate "$accepted_batch"` after the reviewed commit is on `origin/main`.

The separate `local.quantlab.world-batch-review` job checks at minute 5 each hour. It uses the same verified projection and quality report for the queue and cleaned dataset replay. Each successful checkpoint writes one private, checksummed bundle under `Market/Historian/batch-review` in the QuantLab app folder. The bundle retains its quality snapshot, comparison baseline, queue, cleaned dataset and replay summary. Subsequent batches compare against the previous successful checkpoint. The automated dataset scope starts with BNE's reviewed trading dates. A busy or changing projection defers publication until another check. Errors are recorded in the installed `WorldBatchReview` release log.

The bundle records the restore coverage available when it ran. Use the latest [maintenance status](WORLD_MAINTENANCE.md#inspect-the-last-run) to track recovery as backups catch up. The downloader and backup schedules continue independently.

## Grow the worldwide archive

The December 14 morning [maintenance report](WORLD_MAINTENANCE.md#inspect-the-last-run) matched the loaded database and last verified restore at 8,784 receipts. The [worldwide database](WORLD_DATABASE.md) contains **3,530,200 price rows across 2,881 US ETF addresses**. All three endpoints were saved for each address. The screen classified 1,937 as `SCREENED`, 906 as `REVIEW` and 38 as `BLOCK`. One blocked price response was empty and 37 histories had invalid closes or volume. None has research approval from this screen.

The 332,084 directory entries yielded 332,055 distinct addressable pairs. That leaves 329,174 untouched pairs, **987,522 known history endpoints** and two pending directories. The [forecast](HISTORIAN_FORECAST.md) requires about 38,000 saved responses per UTC day over December 15 through January 9. The recurring ceiling of 54,000 counts reservations, including unsuccessful attempts. Sustained throughput and storage at that scale remain unproven.

**After each recurring window**, compare saved endpoints per elapsed UTC day with remaining endpoints divided by remaining days. Reconcile reservations without receipts, import lag, archive and DuckDB growth, backup capacity and the last restored source digest. Database replay verifies decoded rows. The [restore and quota audit](HISTORIAN.md#check-the-worldwide-archive) verifies recovery and request accounting.

If the forecast slips, diagnose missed windows, retries, provider limits, disk space and backup delays first. Keep the included quota, cutoff, 50 GiB free-space floor and restore margins intact. Preserve unresolved endpoints in the queue. Quarantine individual data issues while unrelated acquisition continues. A shared integrity or safety failure follows the [collector’s stop rules](HISTORIAN.md#recurring-acquisition).

## Futures and options pilots

The [free VIX futures pilot](WORLD_BATCH_AUDIT.md#free-vix-futures-pilot) reproduced a settlement-based transition from the November to December 2026 contract using public Cboe files. In ten matched observations, the saved FinzData closes agreed with Cboe settlement. Two volumes and one open-interest value differed. Keep volume-based roll selection out of the pilot.

**Use existing or free samples first.** Before a purchase, name the study and missing fields, check retention and backup rights, identify upstream sources and compare total cost per usable contract history or chain-day. Record coverage, storage and manual review time. Hold bulk orders and intraday expansion. No new spending is authorized.

1. **Futures first.** Reuse the December 13 FinzData check. All 279 matched final VX/VXM closes agreed with [Cboe settlements](https://www.cboe.com/markets/us/futures/market-statistics/historical-data/futures/), but 45 volumes matched the next trading session and two low-volume records were absent. Keep volume-dependent use on hold. Test previous, same and next sessions for diagnosis only. A blanket shift would break the 234 same-session matches. This free sample leaves paid coverage unknown.
2. **Test one roll.** Compare two adjacent contracts, such as ES, across one roll. Save contract definitions, expiry, multiplier, session, last trade, daily and final settlement, volume and open interest. Retain preliminary and final observations and publication times. Reconstruct the roll from actual contracts using only information available at the decision time. Keep the continuous series separate. Use product-specific validity checks, including negative prices where permitted. [CME settlements](https://www.cmegroup.com/education/courses/introduction-to-equity-index-products/understanding-equity-index-daily-and-final-settlement) · [Databento publication timing](https://databento.com/docs/datasets/glbx-mdp3) · [CME negative prices](https://www.cmegroup.com/notices/ser/2020/05/SER-8595.pdf)
3. **Then test options.** Reconstruct one expired equity or ETF chain around expiration and test an [OCC deliverable adjustment](https://infomemo.theocc.com/infomemo/search-memo). Pin underlying, expiry, strike, right, multiplier, deliverable and actual quote time. Check bid, ask, sizes, volume, open interest availability, missing versus zero bids and stale quotes. [Cboe Option EOD Summary](https://datashop.cboe.com/option-eod-summary) distinguishes the 15:45 Eastern and closing snapshots. [Half-day quote labels](https://datashop.cboe.com/faqs) can retain 15:45 for a 12:45 observation. Confirm the exact file convention before simulating fills.

## Wave 1 completed

Commit `09de3e8` passed 278 targeted tests in a clean checkout. The [combined study review](STUDY_REVIEW.md) reproduced the archived qualification and preflight. The private bundle contains checksummed reports for Q1 (SPY/IEF/BIL) and Q2 (SPY/BIL).

| Workstream | Available now |
|---|---|
| [Provenance](HISTORY_ACQUISITION.md#recover-transfer-evidence) | Validate reviewed receipts and check recovered completion times against each ZIP’s earliest observed copy. Recheck a replacement plan against the archive before spending free quota. |
| [Split verification](SPLIT_HISTORY.md) | Report unsupported dates, flagged receipts and conflicting events. Reject extracted price files reused as issuer evidence. |
| [Corporate actions](P14_ACTIONS.md) | Rank cash differences by economic impact and check the full adjustment path even where amounts agree. |
| [Study readiness](STUDY_REVIEW.md) | Replay both qualification paths, generate scoped follow-ups and rehearse the decision rule on invented prices. |

## Lessons from the first audit

| Observation | Change to the roadmap |
|---|---|
| The December 13 Marilux delivery repeated five of six price CSVs. Only adjusted IEF added new data. Both original three-fund ZIPs still lack exact transfer times. | Check the exact study scope in the archive before any export. For a new request, record the missing evidence, how the proposed delivery would supply it and how to capture a verifiable receipt. [Acquisition guide](HISTORY_ACQUISITION.md#check-the-shared-inventory) |
| The 4,666 SPY sessions share one coverage gap. Issuer NAV and both price series support continuity, and the five return flags on the long EODHD receipts fit dividend adjustment. A complete eligible independent action record is still missing. The same NAV audit reproduced BIL’s known reverse split. | Seek one dated, eligible SPY trust-unit action history spanning the gap. Preserve the NAV and price cross-checks as corroboration. Use BIL’s known split as a positive control for candidate action feeds. [Split review](SPLIT_HISTORY.md#check-historical-share-units-against-issuer-nav) |
| IEF’s missing payment changes the reconstructed one-day fund return by 39.65 bp. The other 19 amount differences fit quoted precision and each changes a single-day return by at most 0.0043 bp. Five of 268 raw close differences affect ex-date reinvestment under common issuer cash. | Prioritize cash, opening and ending prices, trade or reinvestment dates, and observations that could move drawdown across the study threshold. Preserve the other findings and apply the study’s policy to the remaining path. [Cash reconciliation](P14_ACTIONS.md) · [Price review](P14_PRICES.md) |

## Immediate work

**Both studies remain blocked.** The [December 13 three-fund snapshot](P14_OPERATIONS.md) contains all 4,917 expected closes per fund from May 30, 2007 through December 11, 2026. The archive matches both original ZIPs and lacks both transfer completion times. Use the existing snapshot for diagnosis.

Keep these follow-ups within the study allocation. Resume a shared check when its evidence becomes available. Reuse the scoped reports and avoid repeat exports while independent action coverage remains unresolved.

| Order | Action | Evidence that closes the task |
|---|---|---|
| 1a · Both studies | The three-fund pair’s Chrome entries show the transfer day. Retrieve exact completion fields if the original History database becomes readable. Q2 also has an older two-fund pair with byte-identical price CSVs and unknown completion times. Reuse both deliveries for review while independent split evidence is pending. | Two verifiable UTC completion times for one pair on the same New York day, with reviewed settings and usage rights. See the [provenance audit](HISTORY_ACQUISITION.md#recover-transfer-evidence). |
| 1b · Both studies | State Street NAV supports SPY share-unit continuity across the study, including the five flagged cash dates. Obtain explicit dated SPY trust-unit split coverage. The six-source review still leaves 4,666 SPY sessions supported only by flagged records. The same audit confirmed BIL’s 2017 reverse split and vendor share units. | Eligible split coverage for the chosen route. Q1 requires an eligible primary action record through the capture cutoff. Its current issuer record leaves 14,747 fund-sessions unsupported. See the [split review](SPLIT_HISTORY.md#check-historical-share-units-against-issuer-nav). |
| 2a · Q1 | Reconcile IEF’s missing September 4, 2007 payment of $0.333602 per share. It changes the one-day reconstructed return by 39.65 bp. The other 19 amount differences fit printed precision, with a maximum daily impact of 0.0043 bp. Prioritize the IEF closes on September 4 and November 1 separately. | Confirm the paired adjustment includes the payment and resolve required price evidence. Preserve the original delivery and correction history. See the [cash reconciliation](P14_ACTIONS.md) and [price review](P14_PRICES.md). |
| 2b · Q2 | With verified share units, rerun the 40 SPY and eight BIL dividend comparisons against the EODHD pilot. Review the SPY receipt flag and the raw close gap on June 12, 2009. | Clear the scoped reference and sensitivity checks. See the [study review](STUDY_REVIEW.md#december-14-2026-replay). |
| 3 · Recheck | Regenerate both scoped reports when evidence changes. Send the first eligible study for owner review. Start with Q1 if both qualify. | Save the qualified report. For each remaining block, record the fund, dates, required evidence and retry condition. See the [replay workflow](STUDY_REVIEW.md#reproduce-the-report). |
| 4 · Deliver | After data approval, publish and verify the scoped release. Use the study’s own registration and run decision. | Reproduce Q1’s eight ledgers and decision or replay Q2’s primary and reference paths on the recorded inputs. See the two release paths below. |

**If both routes remain blocked after the targeted evidence pass, screen the archive for one simpler fixed-allocation question.** Choose a question, window and source pair for economic reasons before reviewing any portfolio outcomes. Require existing evidence to pass the current policy for that exact scope. A viable candidate follows its own approval, registration and replay. Preserve Q1 and Q2 with their original dates and explicit conditions for resuming work. [General research policy](RESEARCH_POLICY.md) · [Study agenda](RESEARCH_AGENDA.md)

**December 14 feasibility check.** The [2025 SPY/BIL candidate](STUDY_REVIEW.md#2025-spybil-feasibility) reproduced 502 exact close matches across four qualification checks. Both SPY references carry historical flags outside the study window. Under the current receipt policy, the candidate still needs an eligible SPY reference, eligible SPY split evidence across all 250 return intervals and verified completion times for one Marilux pair. Recheck the four SPY dividend comparisons after confirming the share basis.

**Replacement rule.** Run inventory for the selected study before opening the export page. Compare CSV hashes across archived ZIPs and recover transfer evidence from the original delivery where possible. The planner blocks overlap by default. Use the [unreceipted pair exception](HISTORY_ACQUISITION.md#replace-an-unreceipted-pair) when a receipted pair would advance qualification after the independent evidence checks. Recheck the reservation before download. For a permitted [fresh capture](HISTORY_ACQUISITION.md#scan-one-retrieval), use the latest completed session, record both actual completion times after close and before the next open, and retain the original study dates.

### Choose the correct release path

| Question | Inputs and approval path |
|---|---|
| Does replacing 20 percentage points of SPY with IEF help a portfolio starting with 20% BIL? | [Treasury protocol](PORTFOLIO_STUDY.md) uses one approved paired Marilux release and its validated adjusted prices. Follow `history qualify` → `history release` → `market-study register` → `execute` → `confirm`. |
| How do different fixed SPY/BIL allocations compare? | A separately scoped [general study](RESEARCH.md) reconstructs returns from raw prices and reviewed actions with a reference feed. Use `research check` → `build` → `verify` → `register` → `run` → `replay` with its own approvals. |

If IEF alone stalls, check the SPY/BIL question independently. Shared receipt or action gaps may block both. Reuse verified source evidence across workflows. Their release IDs, split rules and approvals are distinct. The general workflow’s optional `--reference-splits` cannot clear the Treasury gate.

## When to stop investigating

- **Block the affected use** for ambiguous identity, currency or units, corrupted inputs, unexplained required gaps, repeated histories across funds, missing receipts or unreconciled required actions.
- **Investigate a flagged observation** by checking session, venue, field definition, action and independent evidence. Preserve genuine extremes. Never invent a trade at a stale or interpolated price.
- **Defer a discrepancy** once all required checks pass and it cannot change the proposed use. Record its scope and reopen it if inputs, dates or trading rules change. When evidence is exhausted, park the blocked study until the recorded retry condition occurs.

The [general research policy](RESEARCH_POLICY.md) retains its 1 bp buy-and-hold and 0.5 bp periodic limits. One basis point (bp) is 0.01 percentage point. [Grade A](RESEARCH_GRADES.md) permits review, B is a proposal, C permits raw inspection and D requires quarantine. No grade grants approval. Keep any future Grade B release process separate and versioned. Revisit it only if repeated cases pass all evidence checks and fail solely on sensitivity measures irrelevant to the proposed use.

### Optional follow-up — could a disputed observation change the answer?

The [IEF reconstruction](IEF_RECONSTRUCTION.md) estimates a 3.20 bp change in candidate ending wealth from the proposed payment. After the insert, allowing either observed quote and either amount for eight other IEF cash differences bounds the candidate’s relative ending wealth spread at 0.019104 bp and maximum drawdown spread at 0.944641 bp. These figures assume ex-date reinvestment, common splits and fixed SPY and BIL issuer cash. They do not cover comparator uncertainty, establish an official close or validate the vendor-adjusted series.

**The [synthetic rehearsal](STUDY_REVIEW.md#test-decision-sensitivity-on-invented-prices) tests the decision rule on four paired paths.** Keep both portfolios on the same observations. After an authorized run, bound both passive 80/20 minus candidate 60/20/20 differences using consistent quotes for shared holdings. Match the study’s return convention or label the exercise a separate scenario. At the primary 5 bp fee, use unrounded values.

| Conservative bounds | Interpretation |
|---|---|
| Minimum drawdown reduction ≥ 5 percentage points **and** maximum annualized growth cost ≤ 1 percentage point | All covered paths meet the proposed decision rule. |
| Maximum drawdown reduction < 5 percentage points **or** minimum growth cost > 1 percentage point | All covered paths miss at least one requirement. |
| Otherwise | Inconclusive. Narrow the bounds or investigate influential dates. A wide interval alone does not establish a reversal. |

The [study protocol](PORTFOLIO_STUDY.md) governs the decision. The 15 bp run provides context. Rebalancing deserves its own tests. In the [monthly reset analysis](P14_UNCERTAINTY.md), holding the two disputed IEF reset prices equal across scenarios reduced the ending wealth uncertainty ceiling from 60.02 to 1.60 bp. Check those dates before reviewing every other close.

## Next studies

**Target ten distinct questions with verified replays.** Include negative findings. Count fee variants and reruns once.

1. **Reuse the evidence.** Try the fixed SPY/BIL allocation question if it has not run already. Compare hands-on review minutes, new downloads and blockers across the first two studies. Automate the costliest repeated step.
2. **Add one exposure per question.** Consider TLT for duration, GLD for diversification, then EFA and EEM for international exposure. Qualify each exact window. The [47-fund list](ETF_UNIVERSE.md) was selected retrospectively and cannot establish past investability.
3. **Feed repeat findings back into screening.** Apply reusable checks to the [worldwide quality queue](WORLD_SCREEN.md) after validating them on a representative sample.

**Operating limits.** Keep [acquisition](HISTORIAN.md) within the existing quota with no extra charges. Preserve 50 GiB free on the Mac plus restore and database growth margins. Track [database integrity and backup coverage](WORLD_MAINTENANCE.md) separately. Keep receipts and raw data private. Consider a provider purchase only for a named gap after checking rights, independence, coverage and cost.

## Future backlog

**Capture now, build later.** Preserve dated active and delisted directories, unchanged source files, observed retrieval times and revisions as they arrive. Today's downloads cannot recover what a vendor showed an investor years ago.

After the first batch report and cleaning trial, build from observed bottlenecks. If a second study repeats the same archive review, add one acquisition summary to the existing inventory and study review. Show reusable deliveries, the specific gap a new request would close and the acceptance check for the result. Keep the [live revision checks](ROADMAP.md#live-collection-checks) running.

### When to add tools

Keep the [locked dependencies](pyproject.toml) for the next build. Use DuckDB SQL for counts, joins and comparisons, and Python for provider conventions, calendar selection and evidence checks. Evaluate additional tools only when a measured problem justifies the maintenance cost.

| Trigger | Candidate | Prove before adopting |
|---|---|---|
| New feeds repeat the same DataFrame validation | [Pandera](https://pandera.readthedocs.io/en/stable/supported_libraries.html) | Catch a changed schema, unit or null policy while preserving the original row and diagnostic. |
| Several dependent SQL datasets require manual rebuild ordering | [dbt with DuckDB](https://github.com/duckdb/dbt-duckdb) | Rebuild only affected datasets and reproduce the existing checks and release hashes. |
| Operators repeatedly coordinate backfills across providers | [Dagster backfills](https://dagster.io/docs/guides/build/partitions-and-backfills/backfilling-data) | Resume a failed partition without duplicate requests or bypassing the shared budget. |
| Options scans or portable snapshots exceed the current time or disk budget | [Parquet with DuckDB](https://duckdb.org/docs/data/parquet) | Benchmark representative filters, storage and replay. Retain the original receipts. |

### Study and data backlog

| Trigger | Feature to retain | Proof of readiness |
|---|---|---|
| Repeated fixed-window study blocks caused solely by transfer precision | Evaluate provider transfer receipts or independently verified time bounds under a separate policy proposal | Bind evidence to the exact files and show that both transfers met the session and same-day requirements. Test known-good transfers, repeat downloads with identical content and transfers that cross a cutoff. Require a new policy version and review before a release uses it. |
| First historical rebalance study | Extend existing cost and reset tests to payment-date cash and stale-fill rules | Replay trades under alternate eligible prices and reconcile positions, fees and cash. |
| Next signal-driven study | Historical availability times, signal stability, order cutoffs and next eligible fills | Future data changes cannot alter earlier signals. No order uses a close learned after its cutoff. |
| First universe selected dynamically | Dated security master, ticker reuse, exchange transfers, historical membership, closures and delisting proceeds | Recreate a past eligible universe including failed funds and trace each exit. |
| First macro or fundamental signal | Effective, publication and ingestion timestamps, revision vintages and reporting lags | Replay an as-of query around a revision without exposing later information. Mark unknown publication times explicitly. |
| First non-US portfolio | Local calendars, early closes, time zones, currency units, FX timing and withholding assumptions | Reconcile a foreign holding across a holiday, dividend and currency conversion. |
| Repeated provider disagreements | Stratified vendor audit by era, venue, liquidity, active status and event type | Separate confirmed errors from disagreements. Publish sample sizes, unresolved counts and evidence of supplier independence in the private report. |
| Multiple studies share a release | Experiment index, correction impact report and automated regression replay | A changed input identifies dependent studies while the original results remain reproducible. |
| First futures study | Contract definitions, expiries, multipliers, settlement, rolls and margin | Reconcile a roll using actual contracts and separate the continuous signal series from traded prices. |
| First options study | Historical chains, expired contracts, adjusted deliverables, spreads, exercise and assignment | Reconstruct an expired position through a corporate action and settlement. |
| Intraday research or prospective deployment | Timestamped quotes, liquidity, gaps, latency, paper fills and reconciliation | Demonstrate realistic fills and recovery from a missing feed before considering live use. |

After each study, record the dataset and policy versions, replay result, unresolved decision-sensitive findings, hands-on review time, new downloads, blockers cleared by those downloads and incremental spend. Promote the next backlog item only when its trigger occurs or it removes a recurring blocker. Keep the [frozen weekly experiment](ROADMAP.md) separate.

## Research findings

These are published practices and examples. The actions in the right column are recommendations for QuantLab. None of the sources sets a universal tolerance for ETF backtests.

### Financial databases and historical revisions

| Finding | How to use it |
|---|---|
| [EODHD](https://eodhd.com/help/methodology) publishes current history and overwrites corrections without preserving revision times. Its delisted series can end early. | Keep dated source snapshots and compare later deliveries. Flag missing terminal proceeds. A current download cannot establish what was observable in 2007. |
| [CRSP](https://www.crsp.org/research/) tracks a security over its life with a permanent identifier. [Databento](https://databento.com/docs/conventions/symbology) documents ticker reuse. | Give each security a stable internal ID and date its symbol and venue mappings. Test both a renamed fund and an unrelated security that later reuses its ticker. |
| [Kenneth French’s Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) documents a CRSP change from month-end dividend reinvestment in legacy monthly returns to compounding daily returns with ex-date reinvestment. | Pin the dataset format and calculation convention alongside the vintage. Reconcile a dividend month under both methods before classifying a difference as an error. |
| [ALFRED](https://fred.stlouisfed.org/docs/api/fred/alfred.html) records initial releases and revisions. January 1990 US unemployment was first reported at 5.3% and revised to 5.4% in 1996. | Store the economic period, public availability and local receipt separately. A query as of March 1990 should return 5.3%. Intraday use also needs a reliable release time. |
| [CRSP’s published index restatement policy](https://www.crsp.org/wp-content/uploads/2023/11/CRSP-Index-Restatement-Policy-and-Guidelines.pdf) gives a three-basis-point index move as a general review trigger. | Rank corrections by affected holdings and decision impact. This historical policy concerns index republication. Applying 3 bp to every raw quote would answer a different question. |

### What a price or return represents

**Use evidence specific to the field.** For a distribution, start with the issuer declaration. For an official close, seek the venue’s dated record and contemporaneous rule. [NYSE Arca’s closing-price rules](https://www.nyse.com/publicdocs/nyse/regulation/nyse-arca/NYSE_Arca_Rule_1.1.pdf) illustrate auction and fallback methods. [BlackRock’s disclosure](https://www.ishares.com/us/literature/brochure/finding-dividend-income-ishares.pdf#page=5) describes historical iShares market-price returns based on bid/ask midpoints. An issuer return therefore cannot settle the [2007 IEF closing-price dispute](P14_PRICES.md). Check upstream independence before counting agreeing websites as separate witnesses.

**Reconcile formulas before correcting data.** For a cash-only ex-date with a prior close of $100, a $1 dividend and a $101 close, the two calculations differ by about 2.02 bp with identical source observations.

| Calculation | One-day return |
|---|---:|
| [EODHD backward adjustment](https://eodhd.com/financial-academy/financial-faq/adjusted-close-and-close-whats-the-difference) · 101 / (100 − 1) − 1 | 2.0202% |
| [Economic return](RESEARCH_ACTIONS.md) · (101 + 1) / 100 − 1 | 2.0000% |

Keep both series. Never add the dividend a second time to a dividend-adjusted return. For liquidity measures, [EODHD’s split-adjusted volume](https://eodhd.com/help/methodology) needs a price in matching split-adjusted units. A split alone should leave comparable dollar volume unchanged.

### Trading and backtesting

| Finding | Test before relying on a result |
|---|---|
| [Landis and Skouras](https://www.sciencedirect.com/science/article/pii/S0378426621000868) separate security, observation and formation-date filters. [Shumway](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1997.tb03818.x) documented large omitted delisting returns in historical CRSP data. | Include a failed security in a test universe until its actual exit. Trace proceeds or flag them unknown. One bad observation should not erase the security’s entire history. |
| [QuantConnect’s research guide](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/research-guide) shows how future adjustments can distort historical price-level screens. | Add a later split to a fixture. Earlier dollar-price eligibility and signals must remain unchanged. |
| [Market-on-close orders](https://www.quantconnect.com/docs/v2/writing-algorithms/trading-and-orders/order-types/market-on-close-orders) have submission deadlines. [Stale fills](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts) can produce unrealistic trades. | A signal requiring the final close trades at the next eligible opportunity. A carried valuation during a halt cannot fill an order. Check the actual venue cutoff. |
| [CFA Institute](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/backtesting-and-simulation) discusses rolling tests, sensitivity analysis and historical selection bias. | Record prior trials, freeze the question and test plausible inputs. Label retrospective results honestly. A second replay on the same history checks reproducibility only. |
