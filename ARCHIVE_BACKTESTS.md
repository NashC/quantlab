# Archive backtests

From a clean research checkout, run `.venv/bin/python -IB -m quantlab explore studio --open-browser` and choose **Data explorer · archive backtests**. The studio is local. It uses the Historian and its matching verified quality evidence. For offline work, append `--bundle "$PIN"` with the path to an existing private pin. For a Data handoff also provide its independent manifest digest via `--handoff-sha256`.

1. Choose full calendar years from 2011 through 2025. **Check history** includes the warm-up needed for 252 returns through the close before entry. The worker checks one date range at a time. The first scan can take a long time. Keep the studio running. Rechecking the same dates reconnects to an active check.
2. Review exclusion reasons and warnings. A fund must have an unambiguous US ETF identity, a supported venue, USD quotes, an exact usable calendar and reconcilable prices and actions. An empty action response from one provider remains limited evidence. Readiness applies only to this source and interval. A pin covers only the listings it contains.
3. Search names, tickers and venues. Filter exposure by evidence quality and check the listing’s source. **Add eligible matches** respects filters. **Select all eligible** ignores them. Under **Save or load a universe**, enter a name and choose **Save locally**. Use **Refresh lists** and **Open selection** to reuse it, or copy the JSON between studios. A missing ticker blocks import without changing the selection.
4. Choose **Use top 20 momentum** to rank by trailing 252-session total return above the 200-close moving average, allocate by inverse volatility with a 10% cap and rebalance monthly against SPY. Choose at least 20 funds and ensure SPY qualifies. The benchmark can be outside the selected universe. **Reset rules** returns to equal weights across all selected funds.
5. Set top funds to zero to skip ranking. Optional filters combine positive momentum, a moving average on total-return levels, annualized sample volatility and the current decline from the highest level over the lookback. A positive dollar threshold uses the 63-session mean of raw close times volume. Missing volatility blocks risk-based sizing. Fewer passing funds can mean fewer holdings. No survivors means cash.
6. Risk parity targets equal variance contributions before caps using 20% diagonal covariance shrinkage. Caps redistribute excess proportionally and can increase idle cash beyond the reserve. Cash earns zero. BIL competes like any other ETF. Decision weights use information through the prior month or quarter end. Execution follows one to five trading sessions later. All accounts start with $10,000 and pay fees on ETF purchases and sales. The benchmark and hold control buy once. The reset control equal-weights the liquid universe on each fill. No forced final liquidation.
7. Inspect wealth, drawdown, calendar returns and rebalance details. Contributions measure modeled variance after constraints and can be negative. For very large runs the receipt samples detail rows at a disclosed stride, preserving the first and last fills and all daily balances.
8. Save the result ID. **Replay result** checks the original matrix and recomputes the receipt on a clean revision. A newer revision can replay an old run only if the entire original receipt reproduces exactly. New runs require fresh qualification on the current revision. Keep the private studio root, including `archive-universes`, `archive-matrices`, `archive-runs` and `archive-batches`. An ID alone cannot restore missing files.

The private cache stores little-endian daily simple returns by column with a content checksum. Source identity, calendar, code and environment bind the manifest. A new qualification verifies the input source even on cache hits. A run uses its frozen matrix. On a snapshot mismatch, use an earlier verified pin or wait for Data to publish matching evidence. Never combine mismatched snapshots.

## Data explorer

Use **Check history** to publish or reopen a private US ETF panel. Search a date such as `2023-04-06`, a ticker, a venue, an exposure or a warning. Use **Grade** and **Evidence** together. To start a study, filter to C and choose **Replace selection with eligible matches and build**. It replaces the full selection, including hidden tickers, with all eligible matches across pages. You need two or more. Check the resulting list before running.

**Interpret the scope.** The vintage identifies the source snapshot. It does not certify the time of the most recent download. The receipt count covers the checkpoint, while the date range includes warm-up. Storage covers the manifest plus its return and dollar-volume file. Shared files can count toward several panels. A pin can contain a subset of listings. Exposure clues from names, current issuer matches and dated mandate caveats are discovery aids. They cannot prove historical membership or continuity through ticker reuse.

**Explorer grades apply to this window.** C permits retrospective exploration with warnings. D holds cases for investigation, including ambiguous identities, isolated gaps and conflicting adjustments. F blocks missing, insufficient or unsupported inputs. Both D and F disable selection. These labels belong to `us-etf-exploration-v1`. The [study-specific review](RESEARCH_GRADES.md) uses a separate policy. This screen never awards A or B or authorizes formal research.

**Review findings before drawing conclusions.** Price checks include original observations, even those with reviewed exclusions. Boundary gaps can reflect inception or exit. Shared internal gaps invite a calendar or provider check. Ten consecutive unchanged valid closes trigger a review. Findings can overlap. They do not fill gaps or change eligibility.

The action check rebuilds daily returns for eligible histories from prices, cash and splits. It compares the adjusted series against both daily and cumulative limits. Cash impact in basis points equals 10,000 times the ratio of backward-discounted to reinvested terminal wealth minus 10,000. A positive number means backward discounting ended higher. The absolute difference filter uses the unrounded value. This is a single-fund sensitivity including warm-up. The backtest continues to reinvest at the ex-date close. Empty responses remain weak evidence.

**Reproduce a selection.** The matrix ID covers the policy, code revision, checkpoint, pin when present, dates, listings, grades, diagnostics and binary file digest. A new check on a different revision or source creates a separate version. A saved ticker list requires fresh eligibility. Replaying a saved run checks the original matrix and receipt. Preserve the private manifest, binary file, run and original source evidence together.

## Follow-up evidence checks

Use the run ID from the saved comparison and the matrix ID from **Matrix identity** for the same panel. Keep detailed reports private. The first command reads the public [FINRA daily volume file](https://cdn.finra.org/equity/regsho/daily/CNMSshvol20230406.txt) and checks its pinned hash. The other two use the existing local archive.

```sh
set -o pipefail
curl -fsS https://cdn.finra.org/equity/regsho/daily/CNMSshvol20230406.txt |
  .venv/bin/python -IB -m quantlab.april_gap_review "$RUN_ID"
.venv/bin/python -IB -m quantlab.action_conflict_batches "$MATRIX_ID"
.venv/bin/python -IB -m quantlab.venue_readiness --start-year 2021 --end-year 2025
```

The April check compares the single-session gap with reported volume by ticker, surrounding observations and available archived retries. A matching symbol cannot establish instrument identity or reconstruct an opening or closing price. The action check recalculates the complete reasons for each blocked action case, including dates omitted from the explorer. Pass `--details` to either command to display individual cases.

The venue screen covers directory entries for common stocks and ETFs, including inactive listings. It counts each entry at the first gate that needs attention. It checks the address, three receipts, identity, quote units, exact sessions, daily bars and intake flags. It uses the US window including warm-up and the local session dates within its bounds for verified London, Toronto and Xetra pilot identities. Other markets await explicit mappings. Use `--out` with a new private path to retain the per-listing report.

The venue counts include untouched listings. They differ from the explorer’s ETF results because this preliminary screen holds all intake flags for review and checks identifier reuse across asset types. It never enables a backtest. Reconcile actions, historical eligibility, quote conventions and terminal proceeds before admitting stocks. New issuer labels apply only to fresh checks and cannot change a frozen panel.

## Comparing periods

Add trailing periods before checking history. Review each period’s eligible and blocked counts. Select funds eligible in every period to replace your selection with the intersection, or choose a common subset manually. Different checkpoints or ineligible selections prevent freezing. Overlapping periods share observations.

Choose a positive top count to compare all three rankings. Save the batch ID. Pause between trials or resume by ID after restarting. Completed results replay, failures stay visible and unfinished trials require the original revision. To change a failed plan, freeze a new comparison.

This is retrospective fixed-universe research. Requiring a complete history can favor survivors and exclude new listings. The engine does not reconstruct historical membership or qualify international securities. A 1,000-fund synthetic run tests capacity only. Count real eligible ETFs separately.

## Review a frozen scan

Open **Why funds were excluded** after checking history. The list ranks reported causes by affected ticker count. A ticker can occur in several groups. The initial directory check stops at the first failed gate. Later checks retain up to five reasons and flag truncated evidence. A single reported cause does not guarantee that a fix would qualify a fund.

For private examples and the exact tickers that gained or lost eligibility, copy the hashes from **Matrix identity** and run this from the research checkout with its Python environment active.

```sh
PYTHONPATH=src python -B -m quantlab.archive_review "$STUDIO_ROOT/archive-matrices" "$CURRENT" --baseline "$PRIOR"
```

Omit the baseline to inspect one matrix. Append `--include-codes` to list all affected tickers per cause, including every fund short by one price row. The comparison verifies both manifests and return files and requires the same source, window, calendar and listings. It reads existing files only. Reverse the hashes to inspect the opposite transition. Keep the original inputs for replay and the report private. Counts reflect reported reasons. Verify root causes independently.

## Rehearse engine capacity

Run `PYTHONPATH=src python -B scripts/archive_rehearsal.py` for a seeded 1,000-column synthetic 2021–2025 run. It times the engine after input construction and checks passive controls across equal weighting and monthly top-20 momentum. The separate reference test reconciles daily wealth and costs with a share ledger on a small synthetic panel.

## Verify the preset independently

Run `.venv/bin/python -IB scripts/verify_archive_preset.py "$STUDIO_ROOT" "$RESULT_ID"` for an unchanged top-20 preset. The default studio root is `$HOME/.quantlab/history/exploration-p17`. This check verifies stored file identities and reads the return columns directly. It rebuilds screening, weights, trades, risk contributions and the four daily paths with price products, dense covariance and a bisection fee calculation. It checks execution on the supplied archive. It cannot independently validate the provider’s historical prices.

New receipts retain counts for liquidity, combined signal filters, ranking and invested positions at each displayed execution. Results also show how many selected funds have warnings, and identify the peak, trough and first recovery of the worst drawdown. Older receipts retain their original format. If a saved universe fails its checksum the list browser reports it separately and leaves other versions available.

## Laptop ETF comparison lab

Double-click **ETF Comparison Lab.command** from this checkout, or run `.venv/bin/python -IB -m quantlab.etf_lab`. Studio opens on a local loopback port. Close it with Control-C in that Terminal. A running Studio on this revision also serves `/etf-lab`. The separate Pi deployment is unchanged.

**Offline comparison.** Choose **Open cached 2021–2025 ETFs** to load the reviewed December 13 snapshot with 353,383 responses. Six funds are initially selected. Choose **Select all eligible ETFs** to clear the search and include all 1,163 grade C tickers. To reproduce the broad test, set top funds to 20, use 252-session momentum, monthly equal weighting, SPY, a one-session delay, a 100% cap and 5 bp per side. Save a named experiment, then click its library entry to recompute the receipt.

This option is restricted to the exact reviewed manifest and its checksummed return and volume columns. The matrix records the original qualification revision. Each new cached run records its own engine revision separately. The frozen sample is retrospective, includes 1,151 funds with warnings and never grants live qualification. If the cache is missing or altered, restore the original files or use the live check. Other windows still require qualification.

1. Set exact trading dates in 2011–2025 and select **Check eligible ETFs**. Full years containing the endpoints plus warm-up determine the fixed grade C sample. This can exclude a fund that traded for only part of a year. Full-window eligibility can introduce survivorship bias. Checking a new span can take several minutes. No provider calls are needed.
2. Choose at least two funds. Search filters the visible list. **Add matches** includes every match and preserves other selections. The initial basket suggests SPY, QQQ, IWM, EFA, TLT and GLD where eligible. Changes in the full year span require another check. The benchmark can be outside the selection.
3. Rank by momentum, low volatility or daily mean return divided by volatility, or hold all selected funds. Choose equal weights, inverse volatility or risk parity. The lookback is in sessions. A position cap can leave cash earning zero. Set one-way trading costs in whole basis points and delay in exchange sessions.
4. The initial signal uses the close before the requested start session. Delay one fills on the start date. Another signal is allowed at a month or quarter end from the first fill onward. The final close marks holdings without a sale. Buy and hold and the benchmark pay entry costs. Annualized returns can be misleading over short windows.
5. **Run and save locally** records settings, qualified matrix ID, daily paths, costs and rebalance details. Repeating identical inputs reuses the receipt. Select an experiment to replay with checksums before displaying results. Preserve both `archive-matrices` and `etf-experiments` under the private Studio root. A replay from a new session needs another history check before running variations unless the exact reviewed frozen matrix is verified. These remain exploratory comparisons.

### Matched ETF downside sensitivity

Run `.venv/bin/python -IB -m quantlab.etf_downside` on the laptop with the original
`017279ce2216…` experiment and `fa150523bdc6…` matrix present. The command verifies
the saved comparison, prints all six results and makes no provider requests.
It uses the 1,163 funds and dates above with unchanged selection, timing and fees.

The only added setting tested was a 15% annual volatility target. At each
decision close, estimate the proposed basket's sample volatility from its
preceding 63 daily returns through that close, using the proposed weights on
each row and annualizing by √252. Invest the smaller of 100% and target divided
by estimated volatility at the next close. Cash earns zero. Allow holdings to
drift until the next monthly fill. Charge 5 bp per side on actual ETF trades.
Realized volatility uses daily changes following entry. Drawdown includes entry fees.

| 2021–25 account | CAGR | Realized volatility | Worst drawdown | Reduced exposure at fills |
|---|---:|---:|---:|---:|
| Momentum | 16.78% | 35.26% | 48.89% | 0/60 |
| Momentum with target | 10.88% | 17.19% | 28.27% | 58/60 |
| Equal weight | 7.07% | 11.07% | 19.88% | 0/60 |
| Equal weight with target | 6.79% | 10.77% | 19.40% | 10/60 |
| SPY | 14.68% | 17.11% | 24.50% | 0/60 |
| SPY with target | 13.88% | 14.41% | 18.91% | 23/60 |

The common target left different realized risks. Ordinary SPY happened to
match scaled momentum closely on volatility while delivering higher growth
and a smaller drawdown. This retrospective comparison was chosen after seeing
the initial drawdown. Next check which holdings contributed to the loss before
changing the ranking rule. Preserve the fixed sample and its survivorship caveat.

### Momentum loss attribution

Run `.venv/bin/python -IB -m quantlab.etf_loss` with the same saved experiment
and cache as the downside comparison. The JSON includes contributions by fund,
month and review group. The ledger earns returns on opening holdings before
executing signed trades at the close. It charges each fund 5 bp on absolute
orders and verifies daily account values. Contributions divide net dollars
by peak wealth. Months include only sessions after the peak through the trough.

The account fell from $14,891.61 on June 7, 2022 to $7,610.41 on October 26,
2023 over 349 trading intervals. The $7,281.21 decline comprised $7,221.43 of
market losses and $59.77 in fees. It recovered on June 26, 2025. Across 94
funds the five largest net losses were BOIL, FNGD, UCO, YANG and SQQQ, together
31.84% of the net decline. June 2022 lost $3,224.80 led by BOIL, ERX and UNG.
November 2022 lost $2,043.39 led by YANG, FXP and EDZ.

The following retrospective screens rerank the remaining funds each month
with unchanged settings and SPY benchmark. Only explicit issuer-reviewed
classifications trigger exclusions. Inverse includes leveraged inverse funds.
Unknown and unreviewed exposures remain eligible. These labels were available
at review time and may contain information unavailable at the original signal.

| Excluded | Funds left | CAGR | Worst drawdown |
|---|---:|---:|---:|
| None | 1,163 | 16.78% | 48.89% |
| Leveraged long | 1,124 | 12.51% | 45.60% |
| Inverse | 1,141 | 19.58% | 46.81% |
| Both | 1,102 | 15.68% | 42.13% |

These are full-period drawdowns with replacement holdings. They cannot isolate
causality. Next measure concentration across related exposures at each signal,
starting with the two worst months and preserving unclassified holdings.

### Compare rankings and inspect risk

In the ETF Comparison Lab select a ranked strategy and enable **Compare three
rankings and inspect risk**. All three use the selected lookback, top count,
dates, fill delay, allocation and costs. Risk-adjusted ranks by mean daily
return divided by sample volatility. A flat series can make this ranking
undefined. The chart, holdings, concentration and drawdown attribution follow
the selected ranking with limits. The extra table shows all three before and
after limits. Existing experiments can replay without enabling this option.

Limits apply to target weights after sizing. A zero flagged allowance removes
flagged positions first. The correlation check keeps higher ranks in ticker
tie order and skips flat series or pairs above the chosen positive threshold
on the last 63 completed returns. Positive flagged and asset caps then reduce
weights proportionally within each group. Unknown assets share one cap.
Unused capital earns zero. Holdings drift between fills. Mean cash averages
the target cash percentages at fills. Effective holdings use inverse squared
weight concentration on invested capital. Signed pair correlations omit flat
series. Loss attribution needs every fill and is omitted for sampled trade logs.

The frozen 1,163-fund sample has 981 labeled asset classes at the fund level.
61 leveraged or inverse flags came from issuer reviews and 67 from name
signals. These retrospective estimates can miss products or reflect later
mandates. Unflagged funds may have unknown exposures. The original momentum
portfolio had a pair above 0.95 correlation on 59 of 60 signals.

For the 2021–25 top-20 settings above, each cell reports CAGR / worst drawdown.
These five settings were explored after observing the initial losses.

| Limits | Momentum | Low volatility | Mean / volatility | Momentum mean cash |
|---|---:|---:|---:|---:|
| None | 16.78% / 48.89% | 3.08% / 0.86% | −0.04% / 27.54% | 0% |
| 40% per asset class | 12.29% / 37.29% | 1.22% / 0.35% | −1.73% / 23.78% | 37.25% |
| 10% flagged | 14.56% / 25.97% | 3.08% / 0.86% | 0.99% / 22.65% | 46.92% |
| 0.90 correlation | 7.12% / 32.15% | 3.06% / 0.86% | 2.56% / 14.64% | 43.00% |
| All three | 5.51% / 15.33% | 1.22% / 0.35% | 1.21% / 11.65% | 71.05% |

Compare against a control with the same investment fraction before attributing
any reduction in drawdown to improved diversification.

### Cash-matched ETF research

Run `.venv/bin/python -IB -m quantlab.etf_matched` in the research checkout
with the frozen 1,163- and 611-fund matrices in the private Studio library.
The JSON contains each fill, target weights, settings, matrix IDs and results.
The 611-fund sample uses checkpoint 371,383. The 1,163-fund sample uses
353,383. Respectively 600 and 1,151 funds carry warnings. Different data
vintages and full-window eligibility complicate comparisons across samples.

Use monthly top-20 momentum over 252 sessions, equal sizing, next-close fills
and 5 bp per side. Cash earns zero. Match each strategy's intended investment
fraction at each fill with both original momentum and SPY. Between fills the
portfolios drift independently. The matching controls pay their own trade costs.
The single limit caps flagged holdings at 10%. Combined limits also cap each
asset class at 40% and positive pair correlations at 0.90. Replacement scans
down the ranking for compliant 5% positions. Diversification alternates broad
asset classes before the same scan, with unknowns last in each round. Broad
classes cannot resolve overlapping underlying holdings.

Each cell shows CAGR / maximum drawdown in percent. All runs are retrospective.

| Portfolio | 1,163 ETFs 2021–25 | 611 ETFs 2021–25 | 611 ETFs 2016–25 |
|---|---:|---:|---:|
| SPY | 14.68 / 24.50 | 14.68 / 24.50 | 14.89 / 33.70 |
| Original momentum | 16.78 / 48.89 | 21.62 / 39.31 | 5.21 / 61.34 |
| Single limit | 14.56 / 25.97 | 18.58 / 23.41 | 9.60 / 34.32 |
| Momentum matched to single limit | 12.38 / 35.03 | 17.06 / 28.97 | 6.74 / 41.88 |
| SPY matched to single limit | 5.24 / 19.56 | 7.95 / 20.68 | 8.05 / 24.77 |
| Combined limits | 5.51 / 15.33 | 7.41 / 10.47 | 3.80 / 25.66 |
| Momentum matched to combined limits | 7.91 / 15.04 | 9.61 / 8.57 | 4.14 / 28.13 |
| SPY matched to combined limits | 5.37 / 4.87 | 6.02 / 5.91 | 5.33 / 13.74 |
| Replacement | 11.57 / 25.18 | 12.24 / 22.20 | 8.39 / 38.63 |
| Round-robin diversification | 7.84 / 22.81 | 5.94 / 18.84 | 2.99 / 26.40 |

Both replacement methods filled all slots. The 10% screen was selected after
observing earlier results. Overlapping samples, eligibility based on complete
histories and retrospective product classifications preclude an independent
validation claim. Next verify exposure labels at signal dates before freezing
a prospective test.

### Interactive momentum research

Open a cached sample in the ETF Comparison Lab. Select all eligible ETFs and
set Top funds to 20. Under **Momentum research**, choose no filter, trend,
absolute momentum or both. The example button applies the 40% class cap,
10% leveraged/inverse cap and 0.90 correlation limit. Leave the 252-session
ranking, monthly frequency and 5 bp cost for the documented comparison.
Give the experiment a name and run it. Its library entry replays the calculation.

The research mode uses equal weights, a one-session delay, SPY and no
additional position cap. The chart follows the original top picks passing
the filter. Trend requires the signal close above the trailing mean of N
total-return closes. Absolute momentum requires positive growth over N
intervals. Filtered slots earn zero. The table also limits those picks,
searches lower ranks for replacements and interleaves broad asset classes.
Each comparison matches its target investment fraction separately against
the original momentum basket and SPY at each rebalance.

The historical evidence table checks the latest recorded disclosure available
before each signal against the effective date and cached identity. It covers
20 mandates, with remaining exposures unverified. This is a diagnostic.
Limits still use retrospective labels. No continuous mandate history or
point-in-time universe is implied.

For each full test year following two full calendar years, choose the highest
two-year net return among original, screened, limited, replacement and
diversified accounts. Record that account's next-year return alongside SPY.
Each account continues its own holdings. There is no cross-strategy switching
cost, so these annual comparisons cannot be chained into an executable strategy.
Previously inspected periods are in-sample research even with this chronology.

### Continuous walk-forward account

New momentum trials include a second calculation for the complete test years.
The first two full years rank candidates. At the first close of each later
year the chosen strategy's target replaces the actual prior holdings. Existing
positions earn the return through that close. Net ETF orders pay the configured
cost at each scheduled fill. SPY enters on the same first test close. There
is no forced exit. The annual selection table still shows separate diagnostics.

Include BIL in the selected universe to invest each residual in that fund while
holding strategy decisions fixed. BIL purchases and sales incur costs and net
against any existing BIL allocation. This reserve can increase total fixed-income
exposure beyond the candidate's asset cap. Excluding BIL changes the ranking
universe. Compare the two accounts within a single run.

Rolling returns use 252 complete close-to-close intervals. The longest underwater
period counts consecutive closes below the previous peak, including any open
drawdown. Downside capture is the ratio of mean returns on SPY down days.

For the 200-session combined screen and example limits, 611 funds produced
eight test years from 2018 through 2025. Idle cash, BIL reserve and SPY ended
at $22,480.14, $22,517.17 and $28,753.39 per $10,000. The 1,163-fund sample
has only three test years starting in 2023. These are retrospective simulations.
Run `.venv/bin/python -IB scripts/verify_etf_trials.py` to check price-based
signals, fees, annual choices, daily account values and worst rolling returns.

New receipts also check 62 additional names against the June 2018 ProShares
prospectus, starting the day after publication. Coverage at the end of 2025
is 82 and 51 funds in the five- and ten-year samples respectively. The screen
still uses retrospective labels. Old receipts retain their earlier evidence set.

### Multi-asset core and experiment dashboard

Open any of the four cached samples. Select both the core funds and the
candidate universe for the ranked strategy. Under Portfolio construction
choose fixed weights, a 200-session moving average filter or weights tilted
by inverse 63-session volatility. Enter distinct tickers with whole weights
adding to 100. A ranked share of zero runs the core alone. A share of 100
runs the ranked strategy alone. Both components are calculated on the same
dates. The combined account trades the net target once per rebalance. Idle
cash earns zero. Component results are standalone comparisons.

Check two to four library entries and choose Compare selected experiments.
The Lab replays each receipt and compares its main strategy account. Different
universes, fees, delays, dates or matrices trigger a warning. Annual selection
diagnostics and continuous accounts remain in their individual reports.

The historical screen reconciles exclusions against each immutable matrix.
The five- and ten-year panels were joined by code, name and venue to the
9,045-row directory at checkpoint 304,038. Its 3,079 delisted designations
include later changes and renames. Four five-year candidates and zero
ten-year candidates carry that status. NIB, RUSL and SLY have documented
exit terms but lack the required return columns. No eligibility was relaxed.
The other two panels display unknown former status pending verification.

### Optimized cores, robustness and visual comparisons

Select 2–30 core tickers from the selected universe. Minimum variance and
risk parity use 252 completed daily returns with 20% diagonal covariance
shrinkage. The optimizer requires positive variance and a feasible long-only
weight cap. The maximum applies to each core ETF before blending. Binding
caps can prevent equality of risk contributions. Results are retrospective.

Use the daily slider or pointer to inspect wealth and drawdowns. Allocation
bars show target weights on reported fill dates. The library overlays up to
four replayed strategy paths when dates agree. Its holdings table uses the
last reported fill for each account, which can differ from final holdings.

The sensitivity button replays the saved ranked lookback and computes the two
alternatives among 63, 126 and 252 sessions without saving extra experiments.
The trend grouping uses the benchmark's change over the preceding 63 sessions.
Calendar returns mark partial years. Overlapping rolling windows are descriptive.

Run `.venv/bin/python -IB -m quantlab.market_eligibility PANEL --cache CACHE --verify-stock`
on the pinned Wave 20 price panel and neighboring panels.sqlite. The screen
checks instrument identity, original references and the existing fixed US
study separately from price coverage. Four of 1,678 US price candidates
match that study. The other 1,674 stocks, 15 Toronto ETFs and 340 Xetra
ETFs remain price-only. Historical identity, exits and corporate actions
require review. Cross-currency comparisons also require FX evidence.

### Custom rules, batches and contributions

Customize entry, exit and volatility applies after selection and sizing. At each
rebalance the entry test and drawdown threshold withhold failed positions in cash.
Drawdown uses the latest 63 returns through the decision close. The annualized
sample volatility of surviving positions over those returns can reduce exposure.
There is no intraperiod stop or leverage increase. Zero disables either limit.

Run and save six variations starts from the displayed receipt. The grid crosses
63, 126 and 252 ranking sessions with monthly and quarterly trading. The entry
filter period stays fixed. Successful runs get individual receipts. Errors stay
visible in the table. Overlapping retrospective tests provide sensitivity evidence
only. Some strategies ignore ranking lookback and may have identical results.

Explain gains and losses requires every fill. It reconciles daily dollar gains
and net trading charges to the strategy account. Sleeve and asset breakdowns
each sum to the same net gain. Rounding can affect displayed totals. Asset
labels are descriptive and do not establish historical leverage or exposure.

### Choosing a tradable subset and checking sensitivity

The custom builder can screen funds before ranking using average dollar volume
over 63 sessions and annualized sample volatility over the ranking window.
Passing funds compete for slots. The minimum cash percentage reduces the
investment budget before the entry and exit rules apply. Cash can drift below
the target between rebalances and earns zero. The first fill shows the count
after each filter. Rebalanced equal weight uses the same liquidity screen at every fill.
Buy and hold uses that screen only at entry. Neither applies the strategy's
volatility, ranking or cash limits.

The six-run summary compares each strategy with equal weighting rebalanced
on its own schedule. Ties do not count as wins. If any run fails, individual
results remain visible and the aggregate is withheld. Selecting the best
historical combination introduces selection bias.

For a selected benchmark, contributions subtract the return in dollars on a
single buy-and-hold benchmark position after delay and entry costs. If the
strategy owns that ETF, its row shows the net difference. This accounting
does not separate factor exposure from manager skill.

### International action review

Run `python -m quantlab.coverage_actions PATH_TO_INTLFRESH` against the frozen
Wave 21 directory with its adjacent archive. The screen checks every daily
interval against the same provider's adjusted returns, with a one basis point
tolerance. It excludes events on the starting close. A matching series still
requires independent action evidence, identity and exit checks, and currency
treatment before general backtesting. No market sample is modified.

### Combined constraints and following-year tests

With custom rules enabled, optionally limit asset classes, flagged exposures
and pair correlations after filtering. Correlation requires a ranking. These
limits can reduce invested capital before volatility targeting. Classification
uses the frozen metadata and can miss historical changes in fund mandates.

For a standard or custom plan, **Test on following years** compares the six
lookback and schedule combinations on two complete XNYS calendar years.
The next year starts a separate account from cash using the winner and the
same fee and execution delay. Only complete test years appear. The automatic
tie order is 63, 126, 252 sessions and monthly before quarterly within each.
The fixed universe and prior inspection of the period make this retrospective.
No annual results are linked. The report is recalculated from the source receipt.

Run `python -m quantlab.coverage_conflicts PATH_TO_INTLFRESH` to separate
dividend-date adjustment conventions from unexplained intervals. See
[issuer checks](ACTION_ISSUERS.md) for independent evidence on the Toronto subset.

### Continuous discovery account

For a standard or custom plan ending by December 31, 2020, select at least
three full years and choose **Test on following years**. The continuous
account starts from cash once, then trades from drifted holdings even when
the annual winner changes. Switch fees include ordinary rebalancing on the
same date. The annual table below it still uses separate, fresh accounts.
Signal dates and trade dates are distinct. The universe is retrospective.

The strategy gap compares ending wealth against each baseline. Tracking
error is the sample standard deviation of daily net return differences
times the square root of 252. The information ratio divides the annualized
mean difference by tracking error and is blank for effectively zero tracking
error. The 63-session gaps compare compounded returns across overlapping
windows. Lab turnover sums absolute traded dollars divided by pre-trade
wealth across fills, including initial entry.

**Sector strategy comparisons** reads the eight-column Worker 3 sector
summary locally. Choose the date and fee group before comparing against SPY
and equal weight. The imported annual one-way turnover excludes entry and
uses a different convention from Lab turnover.

See [Canadian and Korean checks](ACTION_EXPANSION.md) and the [IVE review](IVE_ADJUSTMENT.md)
for 2025 data quality findings outside discovery.

### Portfolio impact in the ETF Comparison Lab

- Open the Worker 3 LEADERBOARD.csv locally. Compare rows with the same
  menu, dates, fees and case. Strategy and peer exit gaps stay visible.
- Choose a ranked standard or custom experiment ending by December 31, 2020.
  **Compare rankings and sizing** runs three rankings with equal and inverse
  volatility weights. Select both SPY and TLT for the additional fixed 60/40
  benchmark. Its weights ignore active screens. All runs use the saved costs,
  schedule and delay.
- Import a single dated holdings CSV with columns `as_of,symbol,market_value`.
  Include one row per ticker and use CASH for uninvested funds. Use one currency
  throughout. File contents and weights stay in the tab. Clear the snapshot
  when finished. Imported holdings never enter saved receipts.
- **Test a funded allocation** requests the saved experiment's selected
  histories using only its receipt ID. Missing tickers block the calculation.
  Change the percentage locally to compare a buy-and-hold replay against a
  pro-rata allocation at entry. The two sleeves drift separately after launch.
  The strategy sleeve follows the saved path net of its ongoing fees. The
  baseline buys each ETF at the strategy's first fill and pays the same fee rate.
  Turnover includes entry and uses the combined portfolio value before each trade.
  Concentration is the largest ETF at entry after combining overlapping positions.

Results are normalized to $10,000. Replaying current weights over historical
prices can introduce hindsight bias. This is a hypothetical allocation test.
It cannot measure realized performance, transfer costs, taxes or savings from
netting offsetting trades with an existing account.

### Comparing funded candidates

Download the holdings template in the Lab or supply a single-currency
snapshot. The coverage line checks ticker matches against the selected
experiment. A match does not prove continuity of the security's identity.
Missing tickers block the comparison. CASH is excluded from ticker counts.

After comparing combinations, use **Test allocation** on any successful
strategy with complete fills or the fixed SPY/TLT candidate. Each candidate
uses its own dated net path, opening positions and trades. Changing the
allocation or candidate reuses the loaded columns locally. The imported
leaderboard contains aggregate metrics only, so it cannot provide daily
funding paths.

Entry overlap is the sum of the smaller ETF weights in the two standalone
portfolios. It excludes cash and cannot detect different ETFs holding the
same securities. Annualized volatility is based on daily close-to-close
returns. Each sleeve contributes its daily dollar change divided by prior
combined wealth. Its share of variance is the sample covariance of this
return contribution with total returns divided by total sample variance.
Multiplying by total volatility gives the additive volatility contribution.
A hedge may contribute negatively. Zero variance produces zero contributions.

### Stock coverage

Select both Worker 3 files, STOCK_BREADTH_MONTHLY.csv and
STOCK_BREADTH_COVERAGE.csv. Compare the original and experimentally added
populations separately from the evidence filter. Corroboration requires
both name and ticker evidence. The files contain separate aggregates and
cannot establish the intersection. Coverage is not a trading authorization.

The issuer identity view uses a separate frozen aggregate from Worker 3's
breadth-v2 fundamentals.parquet (SHA-256
`b724f78624016b9b27dd1ae0a82642b87af94ed1e14cab1e30c1f635ffffa91d`).
It counts listing-months by alias, issuer_change, added and corroborated.
Exclude issuer changes by default. This snapshot covers 2011–2020 and
does not update when the original monthly CSVs are replaced.

### Scenarios and diversification

Add up to six funded allocations for one snapshot and experiment. The table
compares each with the same hypothetical buy-and-hold portfolio. Removing
the snapshot, switching experiments or clearing imported histories clears
the table. Nothing is written to the research library.

Correlation uses daily net returns of the standalone sleeves. The marginal
volatility estimate differentiates the daily return of the drifting blend
with respect to its initial allocation. It is a local estimate for a one
percentage point weight change. The comparison with weighted standalone
volatility uses initial weights. Drift can make the difference negative.
Flat or short series can leave correlation or marginal volatility undefined.

### Linking daily histories

Choose the reviewed discovery-v2 LEADERBOARD.csv together with one or more
matching *_paths.csv exports. File hashes, terminal growth, drawdown, exit
gaps, dates and fees are checked. A path can fund a comparison only when
the fee matches and every required session is present through 2020.
At the original start, use the net series. For a later entry, purchase the
existing strategy at that close, charging one modeled entry fee. Use subsequent
net changes without repeating historical fees. This inherits the strategy's
positions and does not refit or restart it. The history alone cannot establish
overlap, individual trades, turnover, total fees or entry concentration.
Those fields stay unavailable.

### Actual account performance

The personal account CSV is separate from discovery. It accepts dated
account values and external flows, including later personal records.
The first date has an opening value only. Report account values after
deposits and withdrawals on each flow date and at the end. Use a single
currency and positive amounts. Each interval return is the closing value
less net external flows, divided by the previous post-flow value, minus one.
The calculation assumes end-of-day flows. Buy, sell, dividend and fee entries
are informational because they already affect account values. Drawdown uses
observed valuations, so sparse observations can miss losses. This is measured
from supplied records and cannot detect missing cash flows.

For the discovery-v2 import the volatility check follows each export's
definition. The mixes file uses close-to-close daily returns. The other
verified histories also include the entry return from initial capital.
Both use annualized sample standard deviation. The allocation comparison
uses matched close-to-close returns for both sleeves.

### Portfolio overview and historical allocation checks

Open the ETF Lab and use **Map CSV columns** for a single USD account. Select the date, ticker and market value columns for one snapshot, or date, activity type and amount for account history. Inspect the result below the mapper. Unsupported events, multiple currencies and missing post-flow valuations require correcting the input. Clear the source file and clear the applied snapshot or account history separately. Closing the tab discards the imported data.

The overview separates observed time-weighted returns from hypothetical changes in annualized growth and maximum drawdown. Sparse valuations can hide losses. The snapshot weights are applied retrospectively, even when the snapshot is more recent than the simulated period.

After funding a strategy, set any of six optional limits. Missing trades in imported histories leave affected checks unresolved. Stress comparisons start at the entry close and exclude the initial trade from subsequent close-to-close returns. The worst 63-session interval is chosen from the original portfolio alone. Named periods need matching endpoints and session counts. Use daily histories ending by 2020-12-31 for discovery. Stress episodes and adjustable limits are descriptive and cannot establish prospective performance.

### Compare saved strategies against one portfolio

Under Saved experiments, select two to four discovery runs with identical dates, matrix, funds, fee, execution delay, frequency and benchmark. Compare them, load a snapshot and choose **Test against holdings**. The Lab verifies entry dates and identical holding returns before applying the snapshot. Enter up to ten distinct whole percentages from 1 to 100. The original portfolio is the zero-allocation baseline.

Limits in this table are independent of the single-allocation panel. Rankings count the limits met, with ties broken by smaller drawdown and then higher net CAGR. Without limits the table sorts by drawdown then CAGR. Missing required metrics put a comparison last. Enter both minimum CAGR change and minimum drawdown reduction to measure how often those two objectives were met over overlapping 252-session windows. Windows end every 21 sessions counting backward from the final close. They measure the existing portfolio path without resetting its weights. These comparisons reuse the discovery sample and are descriptive only.

### Inspect an allocation

Choose **Inspect** in a matched row. The passive comparison replaces only the strategy portion with each available costed alternative at the same initial percentage. The risk breakdown attributes annualized volatility to the two sleeves. A negative contribution offsets risk. ETF overlap measures shared ticker weights at entry and does not detect underlying securities held by different funds.

The growth and drawdown frontier includes unchanged holdings and all tested allocations. A row is on the frontier when no alternative improves one of those measures without worsening the other. This comparison ignores fees as a separate criterion, turnover and other limits, although the growth paths already reflect modeled fees. Rolling details show the worst growth differences first, with missed growth and drawdown limits indicated separately.

### US stock exits and ranking sensitivity

In the Lab, expand **US stock exits and ranking sensitivity** and select any of the ten original CSVs. The browser checks the exact file contents locally. Revised files need a fresh review before their checksums are updated. Clearing the reports removes the tables. The displays summarize existing simulations and do not run new stock backtests.

- **STOCK_RANK_STRESS.csv** compares eight recovery assumptions before and after the 100-case review. Select terminal and other recovery independently. Efficiency uses a different eligible population.
- **STOCK_PAYMENT_DELAYS.csv** uses an earlier set of 59 estimates. Compare modeled trading-session delays against immediate availability within the same recovery setting. These dates cannot establish actual settlement.
- **STOCK_RANK_GAPS.csv** orders gaps by the four-model mean exposure or a selected model. Exposures across dates cannot be interpreted as losses.
- **STOCK_RANK_EVENTS.csv** starts with unresolved cases. Only estimated rows display terms. Even those require independent checks of identity, election, timing and proceeds.

The ranking, gaps and exit reports come from Worker 3 revision 7887f71. The delay report comes from 406a143. Do not combine their counts or use these retrospective diagnostics as trading signals.

### Valuation study (Worker 3 revision d531853)

Open these files together in the same panel for four additional views. They cover 2011–2020 only.

- **STOCK_MARK_REVIEW.csv** shows how the original 443 ticker-dates were treated. A modeled return of zero differs from a missing value. No estimate creates trading permission.
- **STOCK_MARK_STRESS.csv** compares four valuation methods under eight recovery combinations. The provisional extreme scenario uses returns that lack independent corroboration. A second view counts requested buys and sells with zero capacity separately from missing position values. Both recovery controls default to full recovery. These are counts across models and can repeat a ticker-date.
- **STOCK_MARK_QUEUE.csv** orders unresolved observations by exposure. With the review file loaded, the Lab compares exact ticker and session pairs. Of 242 remaining pairs, 215 recur and 27 are newly exposed dates for previously seen tickers. An earlier gap dropping out of the queue can reflect a change in timing or valuation assumptions.

The ranking snapshot predates this study. Keep estimates from different revisions separate, especially for merger cases that were reviewed again.

### Flagged moves and Southern Union (Worker 3 revision d40008c)

Open all three shock reports together to see the event details beside each omission result. The Lab uses ticker plus session to join event evidence and uses the full-recovery event scenario for each model’s comparison.

- **STOCK_SHOCK_STRESS.csv** covers 160 combinations of treatments, models and recovery assumptions. The additional four cash-election rows are compared only with their corresponding default-election runs in the 16-event treatment. A blank difference means the model had no applicable position.
- **STOCK_SHOCK_REVIEW.csv** classifies 100 flagged moves. The exposure percentage uses the sum of mean pre-gap weights across dates. A nearby announcement provides context but cannot verify the price, allocation or timing of proceeds.
- **STOCK_SHOCK_IMPACT.csv** reports 32 individual omission effects. Subtracting the reported effect from the included CAGR gives the implied CAGR without that observation. Later trading decisions may differ, so individual effects cannot be summed. Missing model-event combinations remain unavailable.

The distribution and scale scenarios are hypotheses for retrospective valuation only. They do not alter source data, trading permissions or eligibility. No new study is run when these reports are opened.

### Compare five ETF universes

In ETF Comparison Lab, expand **ETF strategy research · compare five universes** and select Worker 3’s original ETF_COMPARISON.csv from revision 36e328f. The browser reads the 420 saved results locally. This view does not run a new backtest or qualify additional securities.

- **Matched benchmarks** compares 14 models against SPY and equal weighting within the same universe, dates, cost and valuation. Blocked references leave differences blank.
- **Trading cost sensitivity** varies cost per side from 5 to 15 bp and holds valuation fixed. Costs include initial deployment. Annual one-way turnover excludes initial deployment.
- **Valuation sensitivity** compares strict prices, estimated marks and a write-off at a stale sale for the same model and fee. Marked results cannot resolve a strict pricing failure.
- **Calendar-year comparison** reports individual years against both benchmarks. Annual differences are percentage points. The win count includes only years with both strategy and SPY returns.

The earlier sector menu covers 2001–2010. The other menus cover 2011–2020. The broad universe includes overlapping exposures, notes and trusts. The version excluding GBTC and BDCL is a post hoc sensitivity. Universe and valuation assumptions remain retrospective. No strategy is promoted by this comparison.

### Replay ETF strategies with custom costs

Open **Replay ETF strategies** in the Lab and select the private ETF-replay.json file. It contains the discovery returns, fallback marks, dated targets, monthly screen counts and forecast allocations from the same study. It stays in browser memory. Clear the replay when finished.

Select a universe, valuation rule and cost from 0 to 100 bp per side, then recalculate. The browser replays fixed orders using prior holdings, drift and self-financing fees on each rebalance. It does not refit signals or assume that a new cost changes selection. Strict gaps block the affected model. The other valuation choices are exploratory. Inspect target changes separately from actual trades. Coverage counts are monthly, and forecast targets can differ from realized volatility.

To rebuild from the frozen Worker 3 snapshot, run `python -m quantlab.etf_local_pack SNAPSHOT ETF-replay.json` where SNAPSHOT contains expanded-v1 and sector-discovery. Use a new private destination outside Git. The browser accepts the pinned file only. Run `node tests/browser/etf_local_replay.cjs ETF-replay.json ETF_COMPARISON.csv` to compare all 420 reference cases before considering a new file version.

### Build a signal

Open **Replay ETF strategies**, load the same private ETF-replay.json, and select **Build a signal**. Select a universe, first scheduled fill, final month-end close, valuation and trading cost. Click **Recalculate** after edits. Select a planned fill to inspect its signal date, scores, ranks, weights and retained positions. Results stay in this browser tab.

- Momentum compounds strict returns within the lookback, dropping the most recent skip sessions. A 252-session window with 21 skipped sessions uses 231 returns. Low volatility ranks by ascending annualized sample standard deviation over the entire window.
- The universe comes from each date’s archived equal-weight basket. Signals end at the preceding close and never use fill-day returns or fallback prices. The requested lookback must fit within the local file, which shortens the usable simulation period. Retrospective eligibility and exposure limitations still apply.
- The retention buffer allows prior selections to stay through rank N plus the buffer. Vacancies go to the highest remaining ranks. Each run starts without incumbents. Quarterly fills use January, April, July and October. Intervening holdings drift.
- All comparisons start together. The equal-weight benchmark resets on the strategy schedule and SPY is bought once. All use the selected fees and valuation. A blocked result can still show planned targets. These exploratory runs do not change the underlying data or create saved experiments.

### Save, reopen and compare local signal experiments

In **Build a signal**, select **Download experiment** after a calculation. The small JSON file contains the universe, rule, parameters, evaluation dates, trading assumptions, data version and replay checksum. It contains no raw ETF history or personal holdings. Keep the original ETF-replay.json separately.

Load the matching discovery file, choose **Build a signal**, then **Verify and reopen an experiment**. The Lab recomputes targets and results, including available daily paths, before replacing the controls. It checks numeric outputs rounded to ten decimal places. A match demonstrates reproducibility under this calculation version. It cannot establish authorship or validate the historical data. Blocked cases reproduce their stop reason.

**Add to comparison** holds up to four strategies in this tab. Universe, dates, frequency, cost and valuation must agree. Rankings, lookbacks, skips, portfolio sizes and retention buffers can differ. The current chart includes available benchmarks, while the comparison chart includes only selected strategies. Both support wealth per $10,000 and drawdown from the running peak including starting capital. Use the date slider for precise values. Clearing the replay removes the in-memory comparison. Downloaded files remain on disk.

### Parameter sweep and walk-forward tests

Under **Build a signal**, calculate a valid setup and open **Parameter sweep and walk-forward tests**. Enter comma-separated session lengths and position counts. The Lab tests their Cartesian product (2–12 unique settings). Other controls stay fixed. Opening a setting recalculates the single experiment and clears the grid. Save that experiment individually.

Sensitivity shows changes in annualized net return in percentage points relative to the row for adjacent values along either axis. The robustness rank sorts by the lowest annualized return among the row and its immediate neighbors at ten additional basis points per side, capped at 100 bp. At 100 bp the Lab suppresses rankings because no higher cost is available. Each lookback must exceed the momentum skip. Calendar gaps and incomplete final months block walk-forward testing. Missing neighbors block ranking. Edges have fewer neighbors. This descriptive score depends on grid spacing.

Walk-forward testing starts with the first selected month. Each window uses 24 months of training and the following 12 months of testing, advancing one year at a time. Training uses all entered settings independently of the full-sample ranking. Every run starts without holdings, pays entry costs and may use earlier prices for warm-up. Separate test windows do not represent a continuous trading account. The retrospective universe and repeated exploration still limit inference. Discovery ends December 2020.

**Numerical sensitivity in the broad sample.** For monthly momentum with 63 sessions, 21 skipped, five positions and no buffer, CQQQ and URA were effectively tied at the September 2017 cutoff. Both scored about 12.5%. A 50-digit check of the near-tied products supported the Lab's log-return ordering (CQQQ first). Ordinary floating-point multiplication selected URA instead. With marked prices and 5 bp per side, this changed the 2016–17 training CAGR by 1.37 percentage points. Across the 63/126/252 by 5/10 grid, all seven training winners and subsequent test returns were unchanged. Treat such tiny score gaps as economically indistinguishable. The replay retains its original ranking convention.

### Reading the grid report

The grid flags adjacent scores no more than 1e-12 apart when only one ETF is selected. This includes retention decisions. A flag identifies a possible source of sensitivity without changing the ranking. Warnings distinguish full-window runs from independent test windows. Test holdings reset at each start.

Each benchmark has its own count of paired test windows. The median and worst gaps are annualized strategy return minus benchmark return, after costs. A gap within 1e-12 in fractional CAGR counts as a tie. The lead over second place measures the training CAGR gap and is unavailable for a single candidate. Selection stability counts changes only between consecutive training winners, including winners whose test later failed. A missing training winner breaks the sequence.

**Download grid report** saves settings, the discovery file identifier, metrics, flags, blocked reasons and window summaries locally as JSON. Returns are fractions. The report can contain tickers and strategy details. It omits daily paths and prices. Use the single-experiment download for verified reimport.

### Explaining walk-forward shortfalls

Each test compares net CAGR with the same trades at zero fees for both portfolios. Subtracting the benchmark's fee impact from the strategy's gives their relative fee effect. The fixed control uses the displayed lookback and position count, even when they fall outside the grid. It resets each year like the selected portfolio. Choose a grid member before running to isolate switching versus holding that particular configuration.

Two breakdowns explain the same end wealth difference against SPY. Monthly changes include entry costs. The daily breakdown separates entry and groups subsequent dollar changes by SPY direction. Positive amounts narrow a deficit or extend a lead. Dollar contributions depend on prior wealth and do not measure market exposure or conditional return. The grid report stores these values per initial dollar. Missing comparisons remain unavailable.

### Fund contributions and exposure

The month selector opens at the largest deterioration against SPY across the independent tests. Fund gains are measured on prior closing positions, including the move into each rebalance. Trading fees appear separately. Both use dollars per $10,000 of initial test capital. Their sum is the portfolio change, before subtracting the change in SPY wealth.

Scheduled target weights are shown even for blocked valuations. Sector groups are a limited retrospective screen based on economic_groups.py, with gold and silver miners grouped under Materials. They do not measure underlying issuer exposures. Signed target flags use the dated subset in etf_dated.py and mandate_history.py through 2020. A negative multiple below −1 counts in both inverse and leveraged weights. Unknown exposure is never inferred to be ordinary long exposure.

For optional local evidence, supply a JSON array like this synthetic example. Each row refers to the signal close, with availability by that close. Use consistent security identifiers across funds. For each fund include a signed daily multiple, complete long-only constituent weights summing to one, or both. Conflicting imported and archived multiples are flagged and counted as unknown. The importer checks structure and dates. It cannot verify the source or the time of day. Never use a later snapshot to fill an earlier gap.

```json
[
  {"signal":"2016-07-29","available":"2016-07-29","source":"Example A","code":"AAA","multiple":1,"holdings":{"issuer1":0.4,"issuer2":0.6}},
  {"signal":"2016-07-29","available":"2016-07-29","source":"Example B","code":"BBB","holdings":{"issuer1":0.5,"issuer3":0.5}}
]
```

Overlap sums the smaller constituent weight for each shared identifier (40% here). The table reports the largest observed pair and the number of covered pairs. A missing pair is unavailable. The report includes source labels, target tickers, weights and attribution. Constituent lists stay out of the report.

### Matched diversification tests

Run **Test grid** to compare the original selected strategy with five exploratory screens. Each uses the same training winner, prior-close ranks, dates, equal position weights, retention buffer, valuation and costs. The screens run only in the subsequent test window. Each screen starts fresh and gives qualifying incumbents priority only for a positive retention buffer, then scans ranks until full. A failed fill blocks the window without resizing, dropping a date or replacing the training winner. The JSON report includes the successful orders.

- **Mapped cap** limits each known sector and each economic family to 40% at each fill. At least three positions are required. Industry metals (XME and MNM) join mining funds under Materials. Reports distinguish missing sectors from funds missing both labels. The family map is a static snapshot of economic_groups.FAMILIES. A fund without either label is unconstrained. The reported ungrouped weight makes that limitation visible.
- **Correlation** accepts positive correlations through 0.80, including negatively correlated pairs. It requires 63 consecutive numeric returns ending at the signal close with nonzero variation. This filter includes recent sessions even when a momentum skip is used.
- **Known exclusions** removes known inverse, amplified or conflicting signed targets. **Known multiples only** also removes missing targets. Verification here means a supplied or archived multiple is available. Imported evidence requires independent source review. No other baseline or signal is affected by the file.
- **Combined** applies mapped caps, correlation and known exclusions. Screening uses greedy rank order. An incomplete selection does not establish that no feasible basket exists.

Edge is screened minus original net CAGR. Relief is original minus screened drawdown magnitude. Both display percentage points. Coverage fractions use equally weighted fill dates. The thresholds and group definitions are retrospective choices after reviewing losses. Keep comparisons within discovery through 2020.

### Risk controls and costs

The Lab compares nine correlation filters across 42, 63 and 126 prior sessions and maximum positive correlations of 0.70, 0.80 and 0.90. No filter is selected from its test performance. The original winner remains fixed throughout each independent test.

Inverse volatility uses normalized reciprocals of 63-session sample standard deviations on the original holdings. The target-only rule starts from the original equal weights. The combined risk rule applies inverse volatility to the 63-session, 0.80 correlation basket, then scales down to target 10% annual volatility. It does not apply the separate sector or mandate screens. Scaling uses the proposed portfolio's historical daily returns at constant weights, annualized with 252 sessions. Actual holdings drift until the next scheduled rebalance. Missing or constant required returns block the affected test.

Exposure never exceeds 100%. Residual cash earns zero and has no transaction fee. ETF purchases and sales incur the selected per-side cost. The three sizing rules and their matched original portfolios also replay at zero, ten extra and 25 extra basis points, capped at 100 with duplicate costs removed. The report stores orders at the selected cost only. All cost scenarios use those same orders. The median cash figure summarizes target cash allocations at fills, not daily cash balances.

### Matched volatility targets and reserve returns

The risk comparison window selector shows four targets (8%, 10%, 12%, 15%) for the selected strategy, the correlation-plus-inverse-volatility portfolio and SPY. All scale the risky sleeve using its own trailing 63-session volatility. The separate exposure control holds SPY at the tested strategy's risky weight on each fill. Neither control promises identical realized volatility.

For each rule the idle reserve earns zero. The alternative invests residual cash in BIL using the archived ETF returns and the same trading fees. BIL must be eligible at every scheduled fill and have strict returns throughout the test. This is a traded Treasury ETF proxy, not a direct Treasury bill yield. A BIL position already in the strategy nets with the reserve. Sizing is fixed before allocating reserves. Mean total reserve and exposure-matched SPY include signal-held BIL in the BIL reserve. The report also keeps the incremental reserve separately. Peak-to-recovery duration includes the decline and uses the test end for an open drawdown.

Ratios use daily net returns including the first entry fee and a zero hurdle. Sharpe uses sample deviation. Sortino uses root mean squared downside over all observations. Both annualize by the square root of 252. Calmar divides net CAGR by maximum drawdown magnitude. Undefined ratios are blank. Recovery is the session count from the deepest trough to the first return to its previous peak, including starting capital as a possible peak. Open drawdowns show elapsed sessions through the last observation. Each test starts separately.

### Strategy comparison

After testing a grid, compare the independently restarted test windows in **Strategy comparison**. Rebalance the passive 80% SPY / 20% BIL and 60% SPY / 40% AGG portfolios on the same fill dates. Both constituents must be eligible at each fill and have complete strict returns for the test. SPY buy and hold remains the reference.

For momentum grids the selected relative strategy also supplies the training lookback and skip for two alternatives. Absolute SPY compares SPY with BIL over that same prior-close window. Dual momentum tests each selected position against BIL and transfers failed positions to BIL without re-ranking. Both require a valid BIL comparison and tradable reserve. Ties within 1e-12 go to BIL. These comparisons reuse the selected parameters without separate optimization.

The attribution table differences successive net CAGRs from SPY through the selected portfolio, the 63-session 0.80 correlation filter, inverse volatility and the 10% target with zero-return residual cash. Timing includes the effect of lower exposure. The order matters and this is not a causal decomposition. The last column reconciles to the targeted portfolio minus SPY before rounding.

Only strategies with SPY comparisons in every test window receive a rank. Sort by the highest worst annualized gap, breaking ties on the median gap. SPY itself has a zero gap. This is one retrospective robustness measure, sensitive to the chosen windows. The worst drawdown is the deepest within any one test. Windows are never chained. Per-window exclusions and paired counts remain visible.

### Continuous portfolios

Run a grid with at least 36 complete months. The continuous table uses only complete test years after the first 24 training months. It replays one funded account from the first test fill to the last test close. Annual selection starts fresh for each training winner, while the trading account carries actual holdings and wealth. A blocked test prevents a continuous strategy result. Passive comparisons remain available subject to the dated universe and strict data checks.

SPY buys once. The passive mixes and adjustable SPY, AGG, BIL, GLD and EFA portfolio rebalance on the chosen monthly or quarterly schedule. The three illustrative mixes add gold, international equities, or both. The custom weights are percentages and must total 100. Zero-weight funds need no coverage. Recalculate with **Compare portfolios** after editing. The continuous report is a separate download with settings, allocation weights, annual winners, performance and rolling observations. It omits daily paths.

Three- and five-year comparisons start at a month-end and finish 36 or 60 months later. The first month-end anchors the first comparison. Window returns use actual elapsed days, with costs already reflected in account wealth. These are overlapping observations from one history. They are not independent trials.

### Allocation explorer, rebalancing and stress

Open **Explore 126 allocations** below the continuous tables. The grid includes all long-only combinations of SPY, AGG, BIL, GLD and EFA in 20 percentage point steps. Zero weights require no data. Each point uses the selected monthly or quarterly schedule with strict returns and trading costs. The historical frontier contains points with no alternative having at least as much net growth and at most as much volatility, with one strict improvement. It is descriptive and sensitive to the sample.

Inspect a point to preview its stress and schedule rows. Applying it changes the custom weights and reruns the comparison. The continuous download includes the applied portfolio's schedules and, if opened, the allocation grid. A preview alone does not change the custom portfolio.

Schedules reset on entry, then every one, three or twelve months from the first fill. The alternative drift rule inspects the prior month-end and trades at the following first session close when any asset deviates by at least the stated band of two, five or ten percentage points. Fees apply to actual trades. The historical stress table measures peak-to-trough losses, subsequent recovery and portfolio losses on days when both SPY and AGG declined. The simultaneous shock uses target weights and assumes SPY and EFA lose 30%, AGG loses 10%, and BIL and GLD are unchanged. It is a hypothetical instantaneous stress, not a forecast.

### Walk-forward portfolio construction

Open **Compare optimized portfolios** for three long-only methods using SPY, AGG, GLD and EFA. The four-asset universe deliberately excludes the BIL reserve to avoid conflating security allocation with cash sizing. Portfolios are fully invested with no individual position cap. The table shows peak concentration. Eligibility is required for all four on every scheduled fill. Each forecast uses strict observations through the preceding session only. Rebalance monthly or quarterly on the continuous comparison calendar. Trading costs apply to actual trades from drifted holdings. No method can switch to a shorter sample when data is missing.

The default estimate uses 252 sessions and shrinks off-diagonal covariance by 20% toward zero. Stability comparisons change one assumption at a time to 126 or 504 sessions, or to zero or 50% shrinkage. Weight shift is half the absolute distance summed across ETFs between two target vectors on the same date. It is separate from realized turnover.

Minimum variance and maximum Sharpe enumerate all nonempty subsets. Maximum Sharpe uses sample arithmetic means and a zero hurdle. When all expected returns are nonpositive, the best single-asset ratio is used. Equal risk contributions use positive coordinate updates with a convergence check. Singular estimates block the affected case. Results are retrospective. The report includes allocation dates, prior signals and weights for every completed case when the optimization panel has been opened since the last change.

### Laptop workspace preview

Open the ETF Lab replay section and load the original private ETF-replay.json. Search by exact ticker to see strict return gaps and monthly membership across five cached universes through 2020. The first signal date comes from the archive because the prior close precedes the panel. Choosing a universe preserves every dated membership list. Full-period coverage is a retrospective diagnostic only.

Choose **Build a signal**, then **Portfolio workspace**. Compare the same dates and fees against SPY and passive controls. The funded account combines a capped SPY/AGG/GLD/EFA minimum-variance sleeve with 60/40 SPY/AGG before calculating trades. For example, 50% optimized with a 40% sleeve cap allows up to 50% SPY in the combined account. Risk shares use the combined target and the prior 252 sessions with 20% correlation shrinkage. A missing estimation window blocks any positive optimized allocation. A zero allocation follows the passive 60/40 control directly.

**Save in this browser** stores up to 30 signal configurations and replay checks in unencrypted local storage for this browser origin. To save the cap, blend and optional typed basket, select **Include portfolio in saves** and compare before saving. Version 2 checks the reconstructed targets and results. Version 1 still replays signal-only files. Funded blends rank separately from signals. Reopen the library after loading the same file to recompute results. Only matching data, dates, universes, costs, valuation and schedules share ranks. Use Download experiment for portability. Clear replay releases the loaded data. Remove entries separately in the library.

**Compare holdings.** Open the holdings snapshot in the Lab or type a basket such as `SPY=60 AGG=30 CASH=10`. Each scheduled fill resets weights, with cash held at par. A later snapshot introduces hindsight. These are hypothetical results. Missing holdings block that comparison. Snapshot data stays in the tab and must be supplied again to reproduce the holdings line. Manually typed weights are stored when included in a saved portfolio.

**Check sensitivity.** Compare net results under 25%, 60% and chosen sleeve caps. The three hypothetical shocks apply once to the last target and the 60/40 control before trading costs. The percentages appear in SPY, AGG, GLD and EFA order. They do not model a recovery path or predict future losses.

**Search additional listings.** Load the reviewed Wave 22 coverage.json under the price archive search. Its pinned 412,638-receipt sample includes 219 US listings. Search by prefix and choose 2016–20 or 2019–20. The view retains holds for shared identifiers and shows gaps and archived read timings. These price diagnostics do not add listings to the strategy universe.

### Dated ticker lists and matched accounts

Choose **Build a signal** and select the parent universe. In **Optional strategy tickers**, enter up to 100 distinct symbols such as `SPY AGG EFA GLD XLC`. Use **Inspect the first decision** to review which members have sufficient prior returns. Set the number of positions to fit the available candidates and recalculate.

The Lab intersects your list with the archived members separately on every decision date. It never fills missing months using a later membership list. Equal weight includes every dated member of the subset, including those without a valid ranking score. SPY stays the buy-and-hold reference. Portfolio controls and holdings use the parent universe. A handpicked list can introduce hindsight and survivorship bias. This workflow creates additional retrospective comparisons using existing data. It confers no new formal authorizations.

Version 3 experiments bind the sorted ticker list to the replay check. Saved comparisons separate different lists. Versions 1 and 2 retain the full parent universe. Clear the list to use the full-universe grid and walk-forward tools.

In **Portfolio workspace**, compare matched accounts to see net results, differences from SPY, turnover, paid fees and terminal wealth on one screen. The chart shows up to four available paths, named above the table. A blocked account retains its reason and has no chart line.

### Compare rules and validate across time

Under **Build a signal**, recalculate the desired full or custom universe. Open **Compare rules and validate across time** and select **Run comparisons**. Editing the signal clears any previous output. Reopening the saved signal restores the inputs. Run comparisons again to regenerate the tables.

- Fixed rules compare momentum and low volatility at 63, 126 and 252 sessions plus the active lookback. Momentum uses the active skip (zero when starting from low volatility). A blocked variant keeps its reason. Open a successful row to inspect or save that configuration.
- Each complete 24-month training window selects by net CAGR, then smaller drawdown, shorter lookback and momentum for exact ties. Every candidate is tried during training, regardless of its full-period outcome. The next 12 months start with a fresh account and no retained positions. Incomplete final years are excluded. Median differences use matched years only.
- The active rule is repriced at zero, the chosen fee, and 10 and 25 additional basis points per side, capped at 100. Duplicate levels are collapsed. Each control incurs costs on its own trades.
- Sector history compares April 2002 through December 2010 and April 2012 through December 2020. It uses three positions among the same nine sectors with zero retention buffer. This is separate exploratory evidence. Custom tickers are never backfilled into an earlier period.

### Weighting and robustness leaderboard

After recalculating a signal, choose **Weighting and robustness leaderboard**. The comparison tests equal weights, inverse volatility and an optional intermediate mix within each rule. The default blend allocates half to each method. Standard deviations use only the previous 63 sessions by default. Missing or constant risk estimates block affected allocations.

The score is the minimum annualized growth difference versus buy-and-hold SPY in percentage points across the selected lookback and common valid neighbors 21 sessions away, at the chosen cost and 10 additional basis points per side (maximum 100). Unavailable cases and lack of a cost or lookback alternative prevent ranking. Do not treat this retrospective score as a forward test.

The separate coverage table replays the active rule with equal weights on every cached full universe covering the exact sessions. Its counts include tickers present on any scheduled fill. No extra tickers enter your selected list. The standard signal record does not include the leaderboard. Use Download weighting report to persist the comparison.

### Weighting reports and historical checks

Each completed leaderboard creates a local research report. **Download weighting report** saves the signal configuration, selected ticker list, weighting share, estimation window, minimum-variance cap, sensitivity results, full-universe summaries and annual checks. **Restore weighting report** uses the same discovery file to recalculate the comparison and verify its checksum. Files are unencrypted. A checksum detects changes but does not establish authorship. The report omits the holdings snapshot and separately entered portfolio basket.

Minimum variance uses the active rule’s selected names on each date. It estimates covariance from prior sessions, shrinks off-diagonal entries by 20%, and limits each long-only target to the requested cap. If the cap cannot fund the account or an estimate is unavailable, the comparison shows a blocker. This optimized account is separate from the sensitivity rankings.

The annual check restarts each full parent universe in January, even when a ticker subset is active. It checks the chosen rule and rebalance schedule using equal sizing and strict execution and holding marks. Earlier sessions in the same panel may supply lookback history. A passing year does not establish a continuous multi-year result, complete corporate actions or point-in-time investability. Overlapping universe-years are not independent observations.

### Portfolio research dashboard

Load the private replay file, choose **Build a signal**, recalculate, then open **Portfolio research dashboard**. Choose the percentage for momentum. Low volatility receives the remainder. Each sleeve selects equally weighted positions using the current count, retention buffer and lookback. The momentum skip is zero when starting from low volatility. Common ticker targets are added before fees are assessed on net trades. Use **Download portfolio blend** to retain the fixed mix, allocation limits, signal and results in an unencrypted report. **Restore portfolio blend** checks the file and recomputes the dashboard before applying its settings. These reports exclude separate holdings snapshots and typed account baskets.

The annual test compares five prespecified mixes in the prior 24 months, from all low volatility to all momentum in 25-point increments. All five must be executable. The highest net CAGR wins, with ties broken by lower drawdown and then lower momentum exposure. Each subsequent 12-month test restarts with no incumbents and includes entry costs. The user-selected fixed mix is a comparison only. This rolling analysis is retrospective and leaves the post-2020 holdout closed.

The coverage table independently resets a three-year fixed mix every January on each complete parent universe with strict pricing. The windows overlap, and optional ticker lists do not apply to this coverage table. A blocker is recorded without dropping the affected ticker. No new price history or corporate-action evidence is inferred.

### Continuous portfolio results

The continuous account begins at the first annual test and ends at the last complete test close. Ranking incumbents restart annually while holdings drift through the boundary. Each first fill of the new year trades from actual prior holdings. A missing test blocks the continuous result. The fixed control uses the same test dates and annual ranking resets. The fixed portfolio chart above the full discovery period covers a different time span.

Attribution shows gross dollar changes by ETF per initial $10,000 in the continuous selected account. Deduct actual traded fees once to reconcile to the change in wealth. The separate limited account clips each ETF to the cap and scales the resulting risky basket down when its annualized volatility across 63 prior sessions exceeds the target. The defaults are a 35% position cap and 10% target. Idle cash earns zero. The limits apply at scheduled fills, with no guarantee on future volatility or drifted weights.

Version 2 blend reports also bind the daily wealth paths, record monthly net changes and distinguish fills affected by position caps from those affected by volatility scaling. A fill may count toward both. Existing version 1 reports still replay with their original summary checks. The checksum verifies reproduction, not the identity of the report author.

### Research command center

After recalculating a signal, select **Research command center** and **Run research checks**. The three diagnostics use the active dated universe, valuation and fee settings. They do not change the active strategy.

- Parameter selection compares valid combinations of the current lookback and ±21 sessions with the current position count and ±1. Each complete 24-month training period selects by net CAGR, then lower drawdown, shorter lookback and fewer positions. At least two training candidates must be available. The next 12 months compare fresh accounts for that selection and the unchanged rule. Incomplete trailing years are omitted.
- Regimes use the prior 126-session SPY return and prior 63-session annualized volatility. A zero return is classed as up. High volatility starts at 20%. The first entry cost is excluded from the daily averages. Missing history stays unclassified.
- The circular block bootstrap resamples paired strategy and SPY net daily returns for 500 paths of the original length. The first fill is applied once. The default block is 21 sessions with a fixed seed of 73129. Blocks can wrap across the sample boundary. Each path preserves local sequences inside a block. It does not simulate fresh signals or trades. Percentiles summarize these historical resamples only.

The block length is a temporary control. All calculations stay within the discovery sample through December 2020.

### Guided strategy search

Load ETF-replay.json and open **Guided strategy search**. Its universe and costs are independent of the advanced controls. Choose a cached universe or the combined nine-sector panel. The latter joins the two cached return histories only after checking the December 2010 prior close, monthly membership, 5,032 ordered sessions and strict returns for all nine ETFs and SPY. This adds no new listings or provider data.

Use 2–12 lookback and position-count combinations. Each tests momentum, low volatility, reversal and low downside deviation. Reversal selects the lowest compounded trailing returns. Downside deviation is the annualized root mean squared negative daily return, counting nonnegative days as zero. Signals end at the prior close. Selected holdings are equal weighted without a retention buffer.

The search uses common dates after the longest warm-up and ranks by strict net CAGR before the last two years. Lower drawdown, shorter lookback, fewer positions and then display order break ties. The winner alone is tested against equal weight and SPY on the final two years from a fresh account. A failed winner stays blocked. All attempts remain visible until settings change. Repeating a search reuses the same evaluation period. It is exploratory, and the post-2020 holdout stays closed.

The preset menu immediately starts a search at 5 bp per side and shows its settings. Multi-asset, Treasuries and credit, and real assets use retrospective lists intersected with each dated broad universe in 2011–2020. The equal benchmark follows that intersection. Check the displayed tickers for overlapping exposures.

**Market cycles vs SPY** separates training from evaluation. Each daily change after the initial observation uses the preceding 126-session compounded SPY return and 63-session annualized sample volatility. A nonnegative trend counts as up. Volatility of at least 20% counts as high. Episodes are consecutive runs of a state within the period.

**Save search in browser** stores the settings, data identifier and result checksum in local browser storage for this site and port. Reopen the same cache and select Replay to recompute and check the results. A mismatch withholds the output. This convenience copy is unencrypted and clearing site data removes it.

### From a guided search to an allocation

Inspect **Dated eligibility** and **Rebalance history** for each evaluation fill. **Fund the strategy from SPY** puts 0%, 10%, 20%, 40% or 100% into the selected rule. These are illustrative allocations. SPY in the rule combines with any remaining SPY before transaction costs. The zero allocation buys and holds SPY. The others reset at each scheduled fill.

Pin one result and run or replay a second search within the same session. The Lab checks training and evaluation periods, universe, data, frequency, valuation and costs before comparing the two selected rules. Pinning is temporary. The saved search checksum covers the original search and cycles. These additional views are recalculated on demand.

Each funded mix shows direct target concentration, worst drawdown and recovery, cost sensitivity and continuous calendar returns versus SPY. Concentration uses rebalance weights after combining duplicate SPY positions. Recovery time starts at the trough. Open episodes end at the final observed session. Cost scenarios replay the same targets, including entry, at zero, the selected fee and ten additional basis points per side capped at 100. Calendar results carry wealth across years. These comparisons reuse the same evaluation period.

**Custom allocation vs equal weight** compares any allocation from 0% to 100% with the same allocation to the dated equal-weight universe. Both use SPY for the remainder, the same schedule and the same fee rate. The SPY reference buys once. The selected account ledger shows aggregate purchases, sales, costs and balances per initial $10,000. Editing the percentage clears the previous comparison. Download allocation JSON for a snapshot including search settings, result identifiers, normalized amounts per initial dollar and a checksum. Use **Replay allocation JSON** with the same cache to rerun the search and compare the rebuilt allocation report before showing results. The checksum is a reproducibility check rounded to ten decimal places. It does not authenticate the author.

Pin one allocation to compare with another during this session. The same universe, pricing, schedule, sessions, training and evaluation periods and fees are required. Profit and loss by ETF adds up to final wealth less starting capital. The cost comparison replays both portfolios at zero fees with unchanged targets, so it captures the compounding impact of costs.

### Custom guided baskets

Choose **Custom ETF basket** in Guided strategy search. Type up to 100 unique tickers or search by ticker prefix and select results. The finder shows the first and last eligible decision and a count of eligible months in the cached 2011–2020 broad universe. Gaps can occur inside those dates. The basket needs at least one eligible member each month and enough valid signals at each trade. Choose smaller position counts for small lists.

Each loaded guide keeps its three most recent successful manual searches in memory. An identical search can reuse training and cycle results. Saved searches and imported allocation reports always recompute. Baskets with the same tickers in a different order count as the same universe.

Under **Custom allocation vs equal weight**, run a comparison and open **ETF contributions vs equal weight**. The Lab computes each ETF's net contribution in both portfolios, including the shared SPY holding. The differences sum to the ending wealth gap per initial $10,000 before display rounding.

The **Eligible at decision** filter narrows finder suggestions to a single monthly decision. It leaves the study dates and eligibility rules unchanged. **Check basket before search** shows the minimum valid trailing signal count and first shortfall per configuration after the longest warm-up. It includes both training and evaluation dates, so use it for exploratory data checks only. Open **Monthly eligibility changes** for entries and exits independent of trades. **Save basket locally** stores only a normalized list of tickers for this cache in unencrypted browser storage. Loading it preserves current search settings.

For a custom basket select 5–10 full calendar years within 2011–2020. No earlier returns are used for warm-up. The final two years are reserved for the guided evaluation inside that discovery window. Search and allocation records preserve the years. Saved ticker lists remain independent of dates. The pre-run check reports each ticker's membership gaps and missing strict returns. It replays equal weight and SPY separately in training and evaluation and displays pass or failure without revealing returns.

Open **Monthly vs quarterly** after the search to compare the same selected rule on the same evaluation sessions at both frequencies. Only the requested schedule determines the training winner. Reusing evaluation periods is exploratory.

**Find longest ready window** searches all 5–10 year spans from 2011 through 2020, longest first and latest first at each length. It requires monthly membership, enough signals for every grid setting and strict SPY and equal-weight replays in each period. It stops at the first pass without comparing investment performance. Applying suggested years is optional. The preview separates absent tickers from gaps in the trailing returns of eligible members.

After comparing a custom allocation, use **Add to comparison** to keep up to ten matched portfolios in memory in this session. Different share sizes and rules can be compared if universe, schedule, sessions, training, valuation and fees match. **Realized risk by ETF** allocates annualized sample volatility according to covariance of each ETF's daily net contribution with the account. It includes entry costs and all subsequent trades. Negative contributions are possible.

**Download comparison JSON** saves the matched allocation reports together. **Replay comparison JSON** recomputes all searches and funded accounts against the loaded cache. It replaces the session group only after all reports pass. The first allocation opens for inspection. Files contain unencrypted research settings and results. Limits are session preferences and are excluded from the file.

**Check portfolio limits** flags historical drawdown, volatility and turnover above optional percentage limits for each allocation. **Rolling returns vs benchmarks** shows overlapping 63-, 126- and 252-session compounded return differences from equal weight and SPY. Starting wealth is measured after entry. Periods overlap and are not independent observations.

**Holdings and drawdown review** opens on the selected account’s worst trough. Pick any evaluation close to inspect simulated positions after trading. Drift compares each closing weight with the last funded target. The largest absolute drift retains its direction. It excludes intraday and pre-rebalance extremes.

The decline table measures all portfolios over the same dates for each reference drawdown. Recovery is the reference portfolio’s first return to its peak. ETF contributions use net gains after the selected peak through the trough, including trade fees. When the peak is entry capital, entry fees are included. Dollar changes use $10,000 of initial capital and percentage points use peak wealth.

**Compare allocation sizes** replays 0–100% strategy shares in five-percentage-point steps against identically funded equal weight. Choose any passing or flagged share to open its detailed comparison. Limits apply to realized historical statistics and maximum direct ETF target weight. They are diagnostic and never constrain orders. The table preserves allocation order and uses the same evaluation period throughout.

Monthly capture divides the arithmetic sum of portfolio returns by the sum of SPY returns for the same positive or negative SPY months. It includes initial trading costs. No matching months gives an unavailable ratio. The cost table increases both fee rates by 10 bp per side up to 100 and replays the same targets. The difference includes the effect of compounding.

The sizing view shows continuous calendar-year returns, the other rebalance frequency and a one-session execution delay. Changing frequency recomputes signals on the new decision schedule without selecting a different rule. Delaying execution freezes the original targets and moves every trade in both accounts one trading session later. Initial capital earns zero before the first fill. A fill beyond the study end blocks that scenario. No later data is used.

Download sizing CSV for all 21 shares. The file records the search identifier, settings, annual returns, scenario results and blocked reasons. Returns, weights and drawdowns use fractions, with drawdown reported as a positive loss magnitude. Final wealth and fees are per initial dollar. The CSV is for analysis and does not replace replayable JSON reports.

### Comparing a fixed rule

In Guided strategy search, select a fixed rule and enter one lookback and
position count. The earlier period checks feasibility without ranking rules.
The last two years remain a repeated discovery comparison through 2020.
Saved searches and allocation imports preserve the rule.

Buy and hold keeps the first equal-universe allocation and residual SPY
without subsequent trades. It uses the same entry cost and strict prices.
Holdings and drawdown review reports daily effective ETF counts from closing
weights and exports signed trades in dollars per $10,000 of starting capital.
A positive trade is a purchase. Fees are separate. The allocation ID links
the export to its settings. Funds may hold overlapping underlying securities.

### Reopening a comparison

Add up to ten matched allocations to a group and save it on this browser.
The library is specific to the browser profile and site, including its port.
Keep a JSON download for transfer or recovery. Reopen with the original cache
to rerun all distinct searches and check every allocation before showing results.

Filter by rule, allocation percentage or ID. Ordering uses unrounded metrics
and preserves insertion order for ties. The visible CSV reports fractional
rates and positive drawdown magnitudes, with dollars per initial $10,000.
The browser save, JSON download and limit checks always include the whole group.
