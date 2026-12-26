# Gold recovery through 2020

Use private copies of the frozen discovery package. Keep exports out of the live research library.

* G27. Run `python -m quantlab.gold_bangkok REPLAY BK_PANEL PACKAGE PRIVATE_OUT` against the standalone 412638 replay and breadth-v26 BK panel. The [SET notice](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=2020033663&symbol=S11) restores April 13–15, 2020. Of 894 directory rows, 335 had receipts in this copy. The three sessions supplied 119, 175 and 174 valid prices. Of 54 gaps with eligible anchors, 48 had complete chains. The 192 daily returns are diagnostics only. Obtain the remaining receipts, verify the December calendar, rebuild session indices and rerun eligibility, rankings and execution before promotion.
* G28. Run `python -m quantlab.gold_exchange_days PACKAGE SCHEDULES`. Each full schedule records its sources in venue_years.csv. NYSE 2014–20 and ASX 2020 matched exactly. A schedule match does not establish security eligibility or validate every listing's trading venue.
* G29. Use the documented returns.csv from gold_insert_replay. Call `gold_scan.scan(package, out, review=cash_folder, combined=returns_csv)` with Path objects. Both releases are pinned. The combined scan completed 514 of 2,964 single strategy paths, the union of 512 reviewed cash and 507 calendar paths with 505 in common. No Korean reference marks, Bangkok chains or Philippine calendar changes enter this result.
* G30. Run `python -m quantlab.etf_lab --gold-folder PACKAGE --gold-reviewed CASH_FOLDER --gold-combined RETURNS_CSV --gold-readiness OUT/combined_trials.csv`. Leaving off the combined flag requires a matching earlier readiness file. The Paris 2014 quarterly ETF comparison supports save and replay with holiday evidence. Supplements apply to held positions only. Historical discovery results can include leveraged or inverse ETFs and omit FX, taxes and market impact.

## Market-wide calendar scenarios

Run `python -m quantlab.gold_market_rebuild HISTORY PACKAGE BANGKOK_OUTPUT NEW_PRIVATE_OUTPUT` with the original discovery panels and the two pinned G27 CSVs. The three workers cover every market with a calendar difference. The remaining calendars stay unchanged. Results through December 2020 are retrospective.

For each market, compare the original signal set and 63-session momentum and volatility to the frozen release. Any mismatch sets the market to investigate. The corrected run uses 252 preceding traded returns, checks peer price paths and excludes reviewed cash windows. A bar on a removed date blocks that listing from the conflict forward. A missing inserted return interrupts the window. The Bangkok April chains are used only in subsequent monthly decisions.

| Market | Frozen listing-months | Corrected candidates | Added | Added with strict fill |
| --- | ---: | ---: | ---: | ---: |
| Bangkok | 1,704 | 1,818 | 114 | 114 |
| Manila | 577 | 718 | 141 | 141 |
| Bucharest | 36 | 38 | 2 | 0 |

The strict fill column is an after-the-fact execution check. Never use it to rank securities or replace missing trades. The two Bucharest candidates lack traded closes on May 3, 2016. Keep all three scenarios separate from Gold until the calendar evidence, holdings, rebalance trades and exits pass review. Calendar corrections cover specific dates and do not establish complete exchange calendars.

## Corrected calendar trials

Run `python -m quantlab.gold_calendar_trials HISTORY PACKAGE BANGKOK_OUTPUT NEW_PRIVATE_OUTPUT`. Pass the result directory to the ETF Lab as `--gold-calendar-trials` alongside the original Gold execution package. The trial catalog accepts only the three pinned outputs. Use the matching readiness scan for each holiday supplement version, since Madrid and Paris together have a different snapshot from Paris alone.

The fixed grid has 360 attempts across three venues, ten years (2011–2020), two asset classes, two rebalance frequencies and three rules. It deliberately includes years without enough listings. The 192 overlapping original attempts reproduce all prior statuses. Only the first blocker is reported for an incomplete run. The strategy requires three positions and never substitutes a lower-ranked listing.

| Venue | Complete | Insufficient coverage | Missing holding mark | Missing execution |
| --- | ---: | ---: | ---: | ---: |
| Bangkok | 8 | 60 | 49 | 3 |
| Manila | 4 | 90 | 26 | 0 |
| Bucharest | 0 | 120 | 0 | 0 |

Completed runs reconcile 8,760 held-position daily returns and 636 incoming and outgoing position checks. A retained position is checked on both sides of a rebalance. Final values are marked without liquidation. No exit proceeds are inferred. Manila 2020 monthly momentum uses nine calendar marks and matches the standalone PSE replay. It is the only additional completion against the original calendar. The twelve completions overlap existing work and must not be added to the combined Lab total.

Madrid 2019 and 2020 and Xetra 2020 matched the cached calendar dates. Madrid's Christmas closures allow two additional held returns on 2019-12-27. Neither changed a fixed trial outcome. All scenarios remain retrospective.

## Holding gap investigation and broader history

Run `python -m quantlab.gold_mark_resolution HISTORY PACKAGE BANGKOK_OUTPUT CASH_FOLDER NEW_PRIVATE_OUTPUT`.
The 75 first failures represent 40 listing-date pairs. A PHP 0.63 RRHI distribution on June 24, 2016 recovers two Manila low-volatility paths in the separate gross reinvestment replay. See the [issuer declaration](https://www.robinsonsretailholdings.com.ph/wp-content/uploads/2022/01/PSE-Disclosure-Form-6-1-Declaration-of-cash-dividend-on-June-9-2016-2.pdf#page=2) and [ex-date record](https://ph.investing.com/equities/robinsons-reta-dividends). The wider sensitivity scenario completes four additional paths using unconfirmed events. It cannot authorize fills or change signal eligibility. The remaining 73 evidence-track failures include 39 attempts with absent bars.

Run `python -m quantlab.gold_cash_windows HISTORY PACKAGE CASH_FOLDER NEW_PRIVATE_OUTPUT`. The four markets use the frozen execution universe, so the screen cannot assess names that never entered the execution tape. Each candidate has 251 strict returns plus one cash event reconstructed under two conventions. The 5% distribution cap and 5 bp convention-difference cap are exploratory filters. The ranking date excludes the fill session. The strict_fill field is for subsequent execution checks only. Review.csv files group required evidence by listing and ex-date, ordered by affected tradable windows. None of these windows enter the strict Gold release or default Lab rankings.

## Four-market dividend verification

Run `python -m quantlab.gold_dividend_verify HISTORY PACKAGE CASH_FOLDER CANDIDATE_FOLDER specs/gold_dividends.csv NEW_PRIVATE_OUTPUT` after the cash window screen. This runs four offline workers. A successful run writes summary.json last. A failed run may leave partial files, so use a new output directory for each run.

The frozen archive contributes 11,164 listing-specific events. Direct evidence is supplied through the existing issuer checks and the reviewed CSV. The program automates reconciliation, not issuer document collection. Enter gross amounts in the quote unit (GBX is pence). For a withdrawn proposal the date identifies the disputed archive row and does not assert an actual distribution. Store the source notice link. Date offsets within five days trigger review only. An exact date still requires a matching listing, currency, share class and gross amount within 0.000005 quote units. The program does not infer FX rates or shift record dates.

There are 28 matched events (210 listing-months), four conflicts (27 listing-months) and 11,132 events awaiting evidence (75,115 listing-months). The four conflicts are in conflicts.csv. The per-market event files link each result to its action receipt. The matched files retain all signals, even the two with missing strict entries. Use issuer-queue.csv to prioritize further source acquisition. The matched set is retrospective and subject to issuer coverage bias. Never screen a ranking on the future availability of a fill or treat these signals as completed strategies.

## Automated issuer intake

Run from the checkout using a new private cache for each acquisition vintage.

```sh
uv run --no-project --with pypdf==6.21.4 python -IB src/quantlab/gold_issuer_acquire.py CACHE specs/gold_dividends.csv NEW_INTAKE --fetch
python -m quantlab.gold_dividend_verify HISTORY PACKAGE CASH_FOLDER CANDIDATE_FOLDER NEW_INTAKE/registry.csv NEW_VERIFICATION
```

Omit --fetch for offline replay. Each market runs independently. Existing receipts are reused, and invalid or incomplete sources are held in sources.json. Check for holds before interpreting coverage. Each accepted input records its URL, timestamps and byte digest. Changed bank PDF layouts require review. Fund pages must identify the expected ticker and share class. Canadian distributions use cash paid per unit, excluding reinvestment. Other iShares tables use total distributions as published. Split adjustments and rounding differences require separate investigation.

The first intake parsed 745 positive distributions from 17 series through December 2020. The combined registry and frozen issuer checks matched 78 of 11,164 candidate events, covering 556 listing-months. Of these, 554 had strict entry closes. There were 53 review events and 11,033 without independent evidence. This is a retrospective matching exercise, not permission to trade or a point-in-time universe. The new data are opt-in and leave strict Gold unchanged.

## Expanded issuer trials

Use a private cache and fresh output paths. Run from the checkout with the project environment.

```
python -m quantlab.gold_issuer_discovery CACHE PREVIOUS_VERIFIED/issuer-queue.csv LEADS.csv --fetch
# Review product links and identifiers before adding any new series to JOBS.
# Repeat issuer intake and dividend verification above with the expanded series.
python -m quantlab.gold_expanded PACKAGE CASH_REVIEW VERIFIED EXPANDED.json
python -m quantlab.etf_lab --gold-folder PACKAGE --gold-expanded EXPANDED.json
```

Directory links are leads only. The US and Canadian lists yielded 161 unique ticker links across 697 directory symbols. The first expansion added 22 attempted series across four venues. SLXX failed the payout currency check. The combined intake has 1,499 positive distributions from 38 series. The frozen report matches 129 events, with 109 held and 10,926 awaiting evidence. The matched events support 991 additional listing-months, including two without an entry close. A different report or replay requires reviewing its digest before changing the pins.

Keep all conflicts out of signals. Of 105 amount differences, 79 are consistent with rounding to a thousandth and seven more fit after converting EWU to its historical share basis using the [2016 MIAX alert](https://www.miaxglobal.com/alert/2016/11/04/miax-corporate-action-alert-ishares-msci-united-kingdom-etf-ewu). These are hypotheses only. The remaining 19 amount differences, three date issues and one withdrawal stay on hold too.

Build each signal from the preceding 252 sessions with exactly one independently supported gap. Use the issuer amount for the gross cash return. Rank the latest 63 returns before testing fill availability. Compare three equal positions in each affected venue, asset type, year and currency, with monthly or quarterly rebalancing and 5 bp per side. Expanded runs change both selection and holding marks. No use of supplemental marks to trade. No terminal liquidation, FX conversion or exit estimates. These are retrospective, selected comparisons through 2020.

Across 318 paired trials, 85 target schedules changed. 127 completed in both modes, 177 in neither, 12 only with expansion and two only under strict inputs. Both newly blocked portfolios selected EXV6 in October 2013. On October 15 the issuer paid EUR 0.22005 versus archived 0.2201. The difference exceeds the fixed tolerance, so no holding price is admitted. Do not infer improved performance from completion counts.

## MVP coverage and comparison

Generate the offline dashboard with the project environment and frozen inputs.

    python -m quantlab.gold_dashboard PACKAGE COMBINED_TRIALS.csv VERIFIED REPORT.html INVENTORY.json

The inventory handoff is pinned to the 584,691-response report. Review provenance and update the pin before using a later cut. The Gold inventory uses the separate execution manifest, and the completed-trial rate is specific to the pinned combined scan. The later eight-series pilot held EFV and the existing SLXX series. Seven added sources brought matched distributions to 137 and supported listing-months to 1,073. These diagnostics do not change the 991-month issuer comparison or strict inputs.

In Gold backtests, search completed presets or set a basket and use Check signal coverage. The US fixed basket is SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY. From 2016–20 only January–March 2020 had all ten signals together. A changing eligible set is a different study from a fixed ten-name portfolio. Historical membership, holding marks, exit proceeds and economics require separate review.

Run a comparison. Completed runs enter the session library. Duplicate settings to vary a rule while keeping its control. Export JSON before closing and use Replay to recheck a file in a fresh session. Search narrows the list. Groups require identical settings apart from the tested rule. Files and source packages remain private. For browser regression use tests/browser/gold_reviewed.cjs with the expanded launcher URL and --recovery --combined --calendar --expanded --mvp, plus tests/browser/gold_dashboard.cjs with the generated HTML path.

## Workspace pilot

Use the expanded launcher settings plus --gold-workspace PRIVATE_DIR. The directory must be owner-only. Its sources.json contains inventory (absolute path to the frozen inventory handoff), sha256 (independently checked digest of the inventory file itself) and verified (absolute path to a supported issuer report directory). Change this file atomically after verifying a delivery. The open dashboard checks for a changed handoff every minute. It does not poll live ingestion. A different Gold release requires review of the separate execution, evidence and trial pins.

The dashboard and Lab share the loopback server. The workspace keeps research.sqlite with approval history and experiment recipes. Recipes preserve the plan field order used by the original browser receipt. Restore recomputes the result against the same snapshot before showing performance. Export a JSON receipt as well. The database alone cannot replace the frozen inputs. Use an isolated temporary workspace for browser tests with --workspace.

The next eight issuer series raised the independent match count from 137 to 146 and supported windows from 1,073 to 1,131. To reproduce the separate holding-price scenario run gold_scan.scan(package, private_out, review=cash_folder, combined=calendar_csv, issuer=verified_folder) with Path arguments. Keep issuer_trials.csv next to the verified folder. All 2,964 original selections use the combined baseline. Extra cash returns can mark a holding only. Seven of eleven affected paths completed, three encountered another missing mark, and one required an unavailable trading price. The experimental total is 521 compared with 514. Neither the baseline nor the earlier expanded ranking trial changes.

## Guided workspace

Add --gold-deliveries pointing to the local GoldDiscovery-v2 producer folder and --gold-continuous pointing to the reviewed scan directory. The dashboard checks the published checkpoint, verified file and compressed payload digest. It displays up to 30 verified cuts through the published tip. An unchanged signal panel can accompany a larger receipt total. Detailed intake and execution still use separate frozen inputs.

Build the continuous scans using gold_scan.scan(package, output, review=cash_folder, combined=calendar_csv, span=n) for 2, 3 and 5 years. Keep the original start year and the span-specific filename together. These are contiguous paths with no annual restart. Of 2,622 two-year trials, 156 completed, giving 28 settings with at least two complete rules. Three-year trials yielded 55 of 2,298 and seven matched settings. Five-year trials yielded 12 of 1,686 and no matched settings. The picker only shows matched settings. This retrospective screen favors complete histories and cannot establish strategy superiority.

Restore saved recipes before comparing results. Within each settings group choose a ranking metric and inspect strategy and control balances by trading session. Browser checks use --guided in addition to --workspace. Keep test databases isolated from personal experiments.

The latest issuer pilot matched 152 events across 1,170 signal months. XPF, EFV and SLXX remain held. Combined plus issuer holding marks still completed 521 paths. The baseline is unchanged.

## Comparison insights pilot

Use the guided launcher with five.json in the continuous directory. Rebuild with python -m quantlab.gold_five_year PACKAGE CASH_FOLDER COMBINED_RETURNS.csv OUTPUT.json. The screen tests five predefined ETF baskets over 2011–15 and 2016–20, monthly and quarterly, with three rules versus equal weighting at 5 bp per side. A missing eligible ticker at a decision can change the basket, so check the dated coverage. Only the five Treasury funds completed both legs. All five had signals at every scheduled decision for the 12 completed examples. The other 48 attempts remain visible. No research on the parked two-fund study is implied.

The library shows annualized net growth, volatility, drawdown depth and turnover against the control. Scales are local to each metric and pair. The delivery panel charts up to 30 verified checkpoints and raises an in-page alert on a decline in US listing or signal-month counts. An unchanged panel is labeled separately. These checks run while the workspace is open.

The next eight issuer requests contributed seven accepted series. CYH failed the Canadian currency check. The new pilot matches 154 events and 1,189 windows. Use gold_scan.scan with issuer and span=5 to produce issuer-continuous-5.csv separately. All 1,686 broad-market selections were held fixed. XEG on 2015-03-18 supplied the additional holding mark for the Toronto quarterly 2011–15 reversal path. 13 experimental paths complete versus 12 baseline. No additional paired setting qualified.

## Portfolio paths pilot

Open Build and reuse a portfolio to save a ticker basket, rules, comparison, dates, schedule, eligibility filters and trading assumptions under a name. Use a new name to change the setup. Names and settings are scoped to the current snapshot in the private workspace. Restore verified runs with matching settings and a common control, changing only the rule, to see Compare wealth and underwater periods. Each line starts with 10,000 in quote currency before fees. The initial balance counts toward the peak.

Run python -m quantlab.gold_equity_screen PACKAGE CASH_FOLDER COMBINED_RETURNS.csv EQUITY_JSON and put the checked equity.json in the continuous scan folder. This pilot preserves all 120 attempts. Only monthly and quarterly inverse volatility versus equal weights on IVV VTI IJR IJH in 2011–15 completed. They used two to four eligible listings per decision. No fixed four-name or international result qualified. Historical selection and availability bias still apply.

The independent evidence batch added ten accepted series. Matches reached 163 events and 1,239 signal months. One-year and five-year experimental completion counts stayed at 521 and 13. The five-year overlay had 1,029 first holding-price failures on 441 distinct listing dates. Recovery leads rank candidate windows with an entry price. They are not projected successful trades. The separate browser regression is tests/browser/gold_portfolio.cjs with a disposable workspace.

## MVP 1.6–4.6 · Isolated allocation and recovery studies

Select Custom weights and enter percentages in ticker order. The cap applies to rebalance targets, not subsequent drift. Supply up to 50 distinct symbols, positive weights totaling 100%, and up to six decimal places. The comparison stops if any custom holding is ineligible at a scheduled decision. It never reallocates a missing target. Older recipes retain their original fields and checks.

Run python -m quantlab.gold_long_screen PACKAGE CASH_FOLDER COMBINED_RETURNS LONG_JSON and pass --gold-long LONG_JSON to the guided launcher. The screen retains 144 attempts, including all failures. It uses the original ETF groups and six retrospective US stock baskets. US stocks require dated membership. Compare quarterly two-position momentum, two-position low volatility and whole-eligible-basket inverse volatility with equal weights at 5 bp. Of 96 five-year comparisons, 12 completed across three baskets. Three of 48 ten-year comparisons completed on AMZN ADBE ORLY AZO. The names were chosen with hindsight. Neither the selection nor the overlapping periods support an out-of-sample claim.

Use gold_scan.scan with the previous five-year issuer settings, span=5 and gap_file pointing to the pinned issuer-continuous-5.csv. Put gap-review.csv and cash-gap-scenario.csv beside LONG_JSON, one directory below the baseline. The 441 first gaps map to 1,029 blocked paths. For diagnostics only, compute (close + cash) / prior - 1 where the prior agrees with the strict tape, cash is positive and at most 5% of the prior, and the vendor return is within 5 bp. The diagnostic is limited to holdings, never executions. Of 207 affected paths, two finished. The cash data lack independent approval. Keep this scenario outside the Lab rankings.

The library uses annualized mean daily net return divided by sample standard deviation with zero cash rate and 252 sessions. Zero volatility is unranked. Worst rolling 252-session growth includes first-fill costs. Cost sensitivity reprices the same targets at 0, 5, 20 and the selected basis points per side. The research launcher uses separate local storage during Pi migration.

### Ranked strategies and dated membership

Use the Gold strategy form to apply optional trailing 63-session average traded value
(local quote units) and annualized volatility (%) limits before ranking. Both legs
use the same filters. Inverse volatility and risk parity can weight the selected
strategy names using the 63 returns before each fill. Legacy plans omit the new
fields. The sensitivity table replays 63, 126 and 252 sessions with zero, entered
and 20 bp costs per side. It does not save trials or optimize a rule.

Run `python -m quantlab.gold_member_screen PACKAGE REVIEW CALENDAR OUTPUT_JSON`
on the frozen execution package. Quarterly top ten vs equal members, strict exits,
5 bp each side, 2011–15, 2016–20 and 2011–20. With and without a 10 million
daily value floor and 30% volatility ceiling, all 24 comparisons blocked. First
control failures were AXP on 2011-01-05 (16), CEMP (4) and CSCO (4) on 2016-01-04.
The strategy legs also have independent blockers. Do not infer performance.

Run `python -m quantlab.gold_gap_quotes PACKAGE GAP_REVIEW_CSV PRIVATE_DIRECTORY`
to replay the pinned Korean subset offline. Add `--fetch` for missing Naver
responses. The report records the cache modification time and response digest.
Of 441 first failure marks, 54 were in scope. Seven had positive volume and
matching adjacent closes, 21 had no source volume, 15 need neighbor review and
11 lacked valid evidence. Source adjustment conventions and identity need
independent confirmation. The report cannot modify execution prices.

### Period comparisons through 2020

Run `python -m quantlab.gold_period_screen PACKAGE REVIEW CALENDAR OUTPUT_JSON`
and supply the resulting file to the Lab with `--gold-periods`. The frozen report
checks all 16 baskets across three windows and three rules. Quarterly selection
uses one position at 5 bp per side against equal weight. Every ticker must qualify
on each selection date. Of 144 combinations, 42 passed in 2011–15, 39 in 2016–20
and 39 in 2011–20. These are overlapping examples, including subsets of four
stocks known to have usable histories. They do not establish broad coverage.
The period button starts each window independently. Trials do not enter the
library. A changed basket or a missing exit cannot generate a partial result.

Run `python -m quantlab.gold_holding_audit PACKAGE DIVIDEND_REVIEW STRATEGY7 BREADTH_V14 OUT`
with the original frozen quote CSV, its cached inputs, and the four markets'
dividend verification files. The output joins the 441 first gaps to the available
evidence. It never edits the package. Of 23 dates overlapping dividend reviews,
22 need evidence and one has an amount discrepancy. Ex-date references for
AXP and CSCO are identified in the audit code. Record and payment dates are
not substitutes for ex-dates. An isolated holding-only sensitivity check moved
the 2011 control blocker from AXP to ARTG (unfiltered) or LOW (filtered).
CSCO still lacks a strict entry. CEMP has no matching event in the frozen
action table on 2016-01-04. Do not infer a split from a large price change.
Cempra's [2015 amended annual report, Item 5](https://www.sec.gov/Archives/edgar/data/1461993/000119312516625012/d199753d10ka.htm)
gives a fourth-quarter range of $15.43–34.79. The archive's December 31 value
of $155.65 is outside that range. This establishes a price basis conflict but
does not establish an exact replacement close.

### Historical events and concurrent gaps

Run `python -m quantlab.gold_event_review PACKAGE HISTORY OUT` with the frozen US
inputs. The three checks run in parallel. Only the private events.json is written.
The report stores the independent year-end CEMP reference separately from the
next archived close. Their ratio is diagnostic. Never apply the factor across
the entire history. AXP, LOW and CSCO returns include gross ex-date cash. They
cannot authorize executions. ARTG has an entitlement of six dollars per share.
Until settlement is evidenced, that claim is unavailable to fund purchases.

The opening-quarter diagnostic counts the first absent strict mark per original
equal-weight holding through the next rebalance, inclusive. It covers 27 of 731
and 17 of 385 listings in 2011, and 119 of 1,049 and 69 of 388 listings in 2016
(unfiltered then filtered). These overlapping counts include unresolved exits.
They measure missing strict observations, not losses or additional eligible studies.

### Batch reconciliation of historical US members

Run `python -m quantlab.gold_event_batch PACKAGE HISTORY PRIVATE_OUTPUT`
against the same inputs plus the pinned breadth-v4 payment table. The batch
examines quarterly eligible members before optional filters, from opening
through the next rebalance or final session, stopping at the first session
after the last raw bar. This measures potential gaps even after an earlier
blocker would have halted an account. It does not simulate completed trades.

The 40 quarters contain 41,619 listing-quarter observations and 3,489 distinct
missing listing-dates. Of these, 2,916 enter one or more reviews. The other
573 are retained separately. The categories overlap. In particular, the 433
terminal gaps are possible exits, not 433 confirmed acquisitions. The 26 cash
terms candidates have no settlement authorization. The ARTG claim is separate.
A matching internal dividend return does not independently confirm an event.
Split scenarios test alternative units without changing prices or signals.
The batch writes a private batch.json and cannot change execution eligibility.

Of 2,916 distinct gaps routed to reviews, 23 appear in multiple categories.
The review isolated three of the original 29 acquisition candidates.
[Alder](https://www.sec.gov/Archives/edgar/data/1206828/000119312519271317/d797829dex99a5f.htm)
and [Dova](https://www.sobi.com/en/press-releases/sobi-successfully-completes-acquisition-dova-pharmaceuticals-1744009)
include contingent rights. [Precision Castparts](https://berkshirehathaway.com/news/jan2916.pdf)
closed on January 29, 2016. The archive reports February 1. Neither a closing
announcement nor a quoted consideration establishes the account payment date.

### Independent evidence and eligibility

Run `python -m quantlab.gold_event_readiness PACKAGE REVIEW CALENDAR FOLDER`.
The private folder contains the reviewed batch.json and references.json.
The latter records a manually researched sample of external facts and source
URLs. Matching is automated. The sample does not cover all issuers. Changing
the input requires reviewing its lineage and updating the pinned digest.
The output readiness.json contains the evidence decisions and strict reruns.

Of 2,116 internally reconciled dividends, 54 had matching symbol and ex-date
references. There were 48 exact amounts and six differences consistent with
display precision. A rounded amount cannot replace a precise record. Seventeen
exact matches fall on required trades. The seven ratio checks among nine split
cases do not resolve price units, spinoffs or successor securities.
All 26 remaining cash candidates have supporting quoted amounts, some from
offer documents. A quoted amount is insufficient to prove payment. Neither
the settlement ledger nor the execution package changes. None of the 24 broad
comparisons completed under the frozen policy.

The reviewed reference file uses listing ID, symbol and batch gap date as
the first three fields of every record. The gap date identifies the archive
row. It is not proof of an issuer event date or settlement. The old ticker-only
file remains separate and will fail the new fingerprint check. Use the reviewed
folder to replay the four checks. Missing available cash is not equivalent to a
verified zero balance.

### Expansion and remaining source requests

Run `python -m quantlab.gold_event_expansion PACKAGE REVIEW CALENDAR FOLDER`
using the reviewed readiness.json and expansion-input.json. Four concurrent checks
produce expansion.json. The source extract covers repeated dividend gaps for 93
symbols. The 311 additional ex-date observations come from public Slickcharts
dividend tables. A match on symbol, amount and date is a lead. It does not
independently prove the archived security ID, currency or adjustment basis.
The split conversion assumes new shares per old share and reports both price
conventions. Spinoffs and successor shares require additional evidence.
Settlement searches distinguish debt language and paying-agent instructions
from account credits. No settlement date was established.

Run `python -m quantlab.gold_event_intake EXPANSION_JSON CAPTURE_DIRECTORY NEW_QUEUE_JSON`
to group outstanding requests and parse available private captures. Each file
uses the name in the queue, the exact source URL on line one and UTF-8 text
below. Dividend rows require the dividend, ex-date and pay-date headings.
This is an offline import. The first acquisition used web search and table
extraction. No background downloader or new provider calls are scheduled.

Coverage measures uninterrupted strict tape presence from the opening through
the next rebalance inclusive, or the last 2020 session. A listing can have a
complete window without qualifying for every quarter. The report compares
strict study outcomes with the pinned baseline and does not feed references
back into execution. Recheck evidence before replacing either input digest.

### Standalone quarterly discovery

Run these modules with the research interpreter from the checkout. FOLDER is a
private folder with batch.json, readiness.json, the reviewed expansion.json
and the new cash-wave.json reference extract.

```
python -m quantlab.gold_quarter_lab PACKAGE FOLDER
python -m quantlab.gold_quarter_dashboard FOLDER
python -m quantlab.gold_quarter_dividends FOLDER
```

Open Quarterly Lab.html locally. The dashboard reports 40 independent quarters
for each of five rules and three policies. No subsequent price or survival
information is used to choose the top ten. Historical directory and membership
quality can still bias the input universe. Quarters end at the final close in
the calendar quarter, unlike the full continuity audit which also requires the
next rebalance. Fees apply to purchases only. There is no chain of successful
quarters, substitution, forward fill, or automatic delisting payout.

The cash policy leaves missing entries uninvested until the end of that quarter.
The gross policy additionally permits unapproved internally reconciled gross
dividend scenarios for intermediate marks only. A missing final price or an
unresolved exit blocks a result. Empty portfolios are blocked. Neither policy
affects Gold qualification. The dividend refresh compares public Slickcharts
ex-date tables to dated requests and retains every unmatched event. Exact
amounts still require identity, unit and adjustment checks.

### Continuous strategy builder

With the quarterly files present, run
`python -m quantlab.gold_continuous_lab PACKAGE FOLDER` and open
`Strategy Builder.html` locally. This standalone file contains private price
returns and should stay in the research workspace. Only the ranked top ten
per quarterly rule and the five named benchmark paths are embedded.
The builder uses the Lab's existing replayTargets accounting engine. The
outgoing holdings earn each rebalance day's return before the next purchase.
Unfilled slots stay in cash when enabled. An unavailable sale, unresolved
exit or final mark blocks the run. The buy-and-hold benchmark never uses
fallbacks. QQQ and BIL have uninterrupted coverage here. SPY, VTI and IWM
can block particular windows. The displayed 2019 example was selected for
availability. The calendar-year buttons report data readiness only.

The separate command `python -m quantlab.gold_quarter_dividends FOLDER --second`
compares a frozen second public dividend sample with the previous unmatched
set. The 644 requests targeted previously unqueried symbols with two outstanding
events. The 528 additional dated records came from Slickcharts dividend
tables. No source observations enter the strict tape. This step produces
cash-progress-2.json and leaves the first report intact.

### Reopen and compare exploratory runs

Export each successful comparison before closing the tab. Reopen the
unchanged JSON in the same builder to recompute both accounts and check
every recorded value. Replay checks consistency with the local dataset.
It does not authenticate the person who exported the file. Runs in the
current tab share a comparison table only when the dates, benchmark, fees
and gap policy agree. Drawdowns start at the initial capital before fees.
Annual turnover excludes entry and halves the traded amount relative to
pre-trade capital. A blocked comparison can suggest a different fund or the
longest runnable span within the request. Availability determines the
suggestion, with ties resolved by earliest start. Treat any shorter span
as a separate exploratory question.

Use `python -m quantlab.gold_quarter_dividends FOLDER --third` with
the pinned third-wave.json to generate cash-progress-3.json. The first
80 outstanding eligible alphabetic symbols by event order outside the
previous two request sets yielded 26 dated records. Eleven agree exactly,
four require precision review and eleven disagree. A public ticker and
date match alone does not establish historical identity or share basis.

### Browser library and restoration order

Save in this browser stores settings and a SHA-256 fingerprint of the complete
comparison in local storage. Search by date, rule, cost or ticker. Replay
recalculates both accounts before displaying a saved result. Changing settings
creates a separate comparison. Browser storage depends on the browser profile
and the local file location. It is outside the encrypted dataset restore.
Keep portable JSON exports separately.

For the third evidence wave, rebuild quarters and then run the dividend
command three times in order (no flag, then `--second`, then `--third`).
Build the continuous Lab last. The trade-date filter covers the whole
review sample and never changes the trading tape. In the frozen sample,
19 of 40 trade events have exact cash references, 9 lack references,
7 need precision review and 5 have amount conflicts.

Sensitivity recalculates both accounts at 0, 5, 10 and 25 basis points
per side plus the selected rate. Worst drawdown recovery uses the first
close back at or above the prior peak. The session count excludes that
recovery close and includes all remaining underwater closes if unrecovered.

### Trade-date evidence and coverage

Keep the pinned private `trade-references-v2.json` beside the three dividend
reports when rebuilding this release. The 21 previously unresolved cases
include 18 exact date and amount matches, two Comcast declarations that
round to the archived value and conflicting Ambev ADR reports. These are
public cross-checks. Data vendors may share sources. Preserve the original
observations and all execution holds. Trinseo classified its 2016 distribution
as a repayment of equity. It overlaps the outgoing 252-session momentum
basket at rank ten, already blocked by HPY on April 25. Confirm HPY identity,
cash delivery and successor shares separately before modeling that exit.

The coverage table counts all 820 contiguous quarter spans per rule with ten
positions and SPY. A missing sale mark matters only if the account continues
across that boundary. Count the same missing listing and date once even if
both a sale and entry need it. A window with two missing observations cannot
count toward either isolated total. The results describe data availability
and must never enter candidate ranking.

Use Export saved comparisons to download verified runs in this profile,
including those hidden by search. The file contains private results. Replay
accepts up to 100 runs and 32 MB. The whole bundle must pass before any run
is added to the current tab. Replay does not write browser storage.

#### Priority evidence for the next replay

- [Comcast’s 2011 declaration](https://www.cmcsa.com/static-files/fb7ef331-e91a-44f9-95f1-119daf3784e6) and [2018 payment](https://www.cmcsa.com/news-releases/news-release-details/comcast-declares-quarterly-dividend-30) confirm 0.1125 and 0.1575 USD. Both round half up to the archived three decimal places. Keep both precisions visible.
- [Ambev’s filing](https://www.sec.gov/Archives/edgar/data/1565025/000129281414002942/ambevsa20141222_6k.htm) identifies interest on capital and the NYSE record date. Require the USD depositary notice to settle the conflicting amounts.
- [Global Payments’ merger filing](https://www.sec.gov/Archives/edgar/data/1123360/000112336016000080/a8-kcompletionofheartlandt.htm) identifies $53.28 plus 0.6687 GPN shares per ordinary eligible HPY share. The frozen HPY row has no ISIN. Confirm listing identity and actual delivery dates before booking consideration.
- [State Street’s distribution notice](https://www.ssga.com/library-content/announcements/etfs/au/distribution-announcement-au-en_gb-spy-20181221.pdf) reports USD 1.435429 for December 21, 2018. Confirm the US ex-date and compare the two unadjusted closes. [Nutrisystem history](https://www.investing.com/equities/nutrisystems-dividends) reports $0.175 on May 4, 2017. Separately verify the May 2, 2014 Endocyte move with independent unadjusted prices. No automatic replacement is permitted by these checks.

### Four historical price marks

The private price-audit.json captures adjacent observations and same-day
cash events from the frozen breadth-v14 Parquet files for ECYT, NTRI and
SPY. Keep this small file with the other builder inputs. Its pinned digest
and the execution snapshot identify the release. Regenerate the builder
after restoring the file. A missing extract omits the panel. It never
changes account results.

The gross calculation uses (close + distribution) / prior close − 1.
Compare with close / (prior close − distribution) − 1 and the archived
adjusted-close ratio. Check whether rounding each adjusted close to
four decimals explains the residual. This test diagnoses conventions.
It cannot independently establish the provider's calculation method.

Across the fixed 3,280 rule windows, 111 run under strict pricing.
The four marks are the only gaps in 37 more, including 12 NTRI, 12 ECYT,
12 SPY in 2018 and one SPY in 2015. Keep NTRI pending independent closes
for May 3 and 4, 2017. Preserve the large ECYT loss in any future reviewed
tape. Require a separately qualified release and full replay before using
any reviewed observations in a strict run.

Recreate the exact review extract with
`python -m quantlab.gold_price_review PACKAGE BREADTH_V14 FOLDER`.
The command verifies its digest before writing and checks existing copies
without overwriting them.

### Qualified holding returns in the offline builder

The price review now also feeds a separate fixed replay. Use the disclosure
above the form and download the CSV after the daily comparison passes.
The original strict builder and prior exports use the unchanged tape.
The three observations qualify only inside a holding period for their
pinned listing, date, snapshot and evidence batch. No signals, rebalance
prices, exits, final marks or general Gold eligibility change. The
Endocyte loss remains in full. SPY uses gross reinvestment at the closing
price with USD 1.21155 and 1.435429 respectively. Nutrisystem is excluded
pending independent May 3 and 4, 2017 closes.

The 25 historical comparisons span 23 distinct overlapping date ranges.
The grid uses quarterly equal weights across ten stocks ranked by momentum
against buy-and-hold SPY at five basis points per side. Python solves
post-cost wealth by bisection. The browser first confirms the original
failure, then applies one observation to a private copy and runs the
existing engine. Both legs must match the independent daily paths,
turnover, fees, drawdown and ending wealth within 1e-10. A mismatch
withholds the table and export. CSV returns, drawdowns and turnover
are fractions. The gap is in percentage points. Window selection reflects
data availability and cannot support an independent performance inference.

### ETF-first workspace · MVP-5 to MVP-9

Build from the same pinned execution package and private report directory.
For the optional ETF review, first run
`python -m quantlab.gold_etf_events PACKAGE BREADTH_V14 FOLDER`.
Then run `python -m quantlab.gold_continuous_lab PACKAGE FOLDER`.
Open Strategy Builder.html, choose US ETFs or add #etf to the file URL.
Switching universes reloads the page. Save or export before switching.
A different storage prefix and panel fingerprint keep ETF saves separate.
The stock quarter dashboard and corrected stock comparisons remain scoped
to the stock view.

On each signal date exclude flagged cash observations and require an ISIN
with one listing line. Rank using only the preceding session. A separate
diagnostic counts continuous eligible months and strict execution sessions.
It has no effect on selection. Frozen release counts are 73,880 eligible
listing-months, 1,535 distinct ETF listings, 212 complete five-year histories
and 97 complete ten-year histories. Leveraged and inverse products remain
eligible. Exposure policy and independent release review are still pending.

Strict results for the 820 ranges per rule are 50, 79 and 69 completions for
63, 126 and 252-session momentum and 161 for 63-session low volatility.
The 211 single-gap windows share 14 dated listing observations. Cash events
account for 209 and a zero-volume observation accounts for two. An amount
match or a compatible adjustment formula cannot authorize substitution.
The evidence table separates missing references and unresolved units.
This is an offline full build. No ingest hooks, Pi writer or service changes.

Run from the repository root with PYTHONPATH=src and the project Python:
`python tests/browser/verify_etf_windows.py FOLDER PACKAGE`. It independently
orders candidates with SQL, scans every comparison for missing returns and
checks completed paths with the bisection solver. Run the desktop and mobile
browser check with `node tests/browser/gold_etf_builder.cjs "FOLDER/Strategy Builder.html"`.

### ETF holding review and incremental checks

The frozen ETF event extract adds two independent panels under US ETFs.
The original strict grid stays at 359 of 3,280. The first panel covers
80 more SPY comparisons, including 16 with two affected sessions. The prior
December 2015 and 2018 close pairs plus the March 19–20, 2020 pair
($240.51 and $228.80) agree with [daily prices](https://finance.yahoo.com/quote/SPY/history/).
Use [State Street's March distribution](https://www.ssga.com/library-content/announcements/etfs/au/20200320-SPY-Distribution-Announcement.pdf)
of $1.405559. Only interim holding returns are replaced. The exports
list multiple corrections in date order, separated by a vertical bar.

The second panel is sensitivity only. The [TNA OCC notice](https://www.miaxglobal.com/sites/default/files/alert-files/TNA%20Distribution-33713.pdf)
gives $1.187180 per share, a short-term capital gain. The
[RXL cash history](https://www.dividendvision.com/assets/tickers?ticker=RXL)
shows $0.11808 originally and $0.00738 after subsequent share adjustments.
Using original cash with archived closes supplies 93 TNA and 33 RXL
sensitivities. Independent closing pairs in consistent share units are
still required for December 11–12, 2013 and September 20–21, 2011 respectively.
Do not add these 126 windows to qualified totals.

QualificationIndex indexes missing observations by rule and date range.
An update takes the complete approved set for the same snapshot and panel.
Only ranges depending on added or withdrawn observations are reconsidered.
It is an in-memory availability check. Source verification and reviewed
account replay remain mandatory. A changed panel requires a new index.
Run the independent window verifier above to compare with full recomputation.

### Optional Studio integration

Add `--gold-research FOLDER` to the ETF Lab command with
`--gold-folder PACKAGE`. The Studio and ETF comparison pages link to
`/gold-research#etf`. The server generates the view in memory from frozen
inputs, serves scripts from its own origin and leaves the original folder
unchanged. Only approved asset routes are served. Without the option,
existing Studio routes are unchanged. A new port or browser profile
has a separate local library. Use JSON export and replay to move runs.
