# QuantLab

QuantLab archives EODHD histories and supports local portfolio research. The [integrated roadmap](ROADMAP.md) assigns work on acquisition and exploratory backtesting. The original [weekly trend experiment](PROTOCOL.md) is archived. [Design](DESIGN.md)

The [portfolio engine](PORTFOLIO.md) and [diversification analytics](DIVERSIFICATION.md) share a synthetic dataset and weight format. Try the examples to trace rebalancing fees, rolling correlations and exposure to benchmark declines. These Python tools are separate from the archived strategy and the live secondary feed.

## Interactive ETF backtesting

Use [Compare a batch](P15_WORKSPACE.md#compare-a-batch) to test multiple allocations or schedules against one control.

From this checkout with the locked dependencies installed, run

```sh
uv run --offline --locked python -IB -m quantlab explore studio --open-browser
```

Choose [Data explorer · archive backtests](ARCHIVE_BACKTESTS.md#data-explorer) to check a window, inspect listing and price issues and build a strategy from eligible matches.

The [local studio](P15_WORKSPACE.md#interactive-etf-backtesting) searches the verified US ETF archive, checks your chosen dates and saves each comparison privately. Set a benchmark and portfolio with independent weights and schedules. Reopen a saved comparison to replay the original inputs. Press Ctrl+C in Terminal to stop the server.

### Matched comparisons and readiness

Use the [P18 guide](P18_PORTFOLIOS.md) for the fixed gold, Nasdaq and international equity comparisons, automated dataset checks and encrypted recovery. Run `uv run --offline --locked python -IB -m quantlab explore studies check` for a private readiness report without scoring any portfolios.

### Systematic strategies

Use the [P19 guide](P19_STRATEGIES.md) to freeze a momentum or volatility-targeting trial, replay a passive control and inspect signals, trades, exposure and annual results offline. The historical comparison reuses a saved P18 packet.

The [P20 robustness dashboard](P20_ROBUSTNESS.md) compares both rules with four controls across lookbacks, rebalancing schedules, costs, fill delays and historical stress periods. Start with a saved P19 momentum result.

The [P21 paper rehearsal](P21_OBSERVATION.md) uses invented deliveries to test monthly decisions, missed cutoffs, corrected data, unresolved fills and encrypted recovery. Open its standalone report to inspect the order history and daily balances. Prospective observation remains disabled.

The [P22 forecast comparison](P22_FORECAST.md) tests whether giving more weight to recent SPY returns improves volatility estimates and portfolio outcomes. The report separates forecast errors, changes in exposure and trading costs. The [P23 diagnostics](P23_DIAGNOSTICS.md) explain the ending wealth gap and show how much depends on individual months. [P24](P24_TRANSFER.md) repeats the same comparison for QQQ, GLD and EFA. [P25](P25_ALLOCATIONS.md) checks whether a fixed ETF weight could have matched or improved both growth and drawdown. [P26](P26_ANNUAL.md) checks whether a January choice based on three prior years could have done so. [P27](P27_MULTI.md) compares three diversified allocations and two SPY/BIL benchmarks with monthly risk estimates and stress windows. [P28](P28_EQUITY.md) tests five equity weights and two equity compositions against the same controls. [P29](P29_HISTORY.md) carries those portfolios from 2008 through 2025 and compares the earlier and later periods, each calendar year and four stress windows. [P30](P30_DYNAMIC.md) compares trend, volatility targeting and relative momentum against five fixed allocations on the same dates. [P31](P31_RESILIENCE.md) checks how sensitive those results are to lookbacks, execution, exposures and historical periods. [P32](P32_DOWNSIDE.md) compares drawdowns, recovery times and resampled losses on 21 accounts. [P33](P33_TAILS.md) varies the block length and compares losses on paired histories. [P34](P34_BLEND.md) compares momentum blends across lookbacks and execution assumptions. [P35](P35_CHRONO.md) compares annual selection with fixed rules. [P36](P36_GENERAL.md) checks transfer across ETF groups. [P37](P37_OVERLAYS.md) examines fund contributions, regimes and risk controls. [P38](P38_MIX.md) combines four strategies into one portfolio. [P39](P39_MATCHED.md) tests simpler controls with comparable Treasury bill allocations or estimated risk. [P40](P40_FRICTION.md) tests monthly and quarterly trading at three cost levels. [P41](P41_BANDS.md) tests thresholds for skipping small trades. [P42](P42_BOND_CHECK.md) measures sensitivity to funds, years and long-bond performance. [P43](P43_FEES.md) compares modeled costs and passive alternatives. [P44](P44_LIQUIDITY.md) checks historical volume, quote evidence and trading cost crossovers. [P45](P45_QUOTE_PLAN.md) lists the closing quotes needed for seven portfolios and measures coverage. [P46](P46_QUOTE_PILOT.md) rehearses two quote windows and measures how much trading they represent. [P47](P47_EXECUTION_DELAY.md) checks one- and five-session execution delays on seven portfolios. [P48](P48_THRESHOLD_FEEDBACK.md) recalculates the next threshold decision from actual simulated holdings. [P49](P49_RESET_INFLUENCE.md) measures the influence of individual resets and episodes. [P50](P50_MISSED_RESETS.md) recalculates later decisions after a missed reset. [P51](P51_DOWNSIDE_WEIGHTS.md) measures missed reset losses and compares downside weighting with equal weights. [P52](P52_DOWNSIDE_MATCH.md) tests whether varying the bill reserve can match downside weighting. [P53](P53_FIXED_RESERVES.md) compares fixed reserves with monthly risk matching and measures realized downside.

## Explore EODHD portfolios offline

Use `quantlab explore` for retrospective US ETF comparisons on one provider's archive. All commands run locally and use private files. The [formal study workflow](RESEARCH.md) requires separate evidence and registration. The exploratory files retain `research_authorized=false`.

From the checkout, use the locked research environment. For a custom projection, pass `--database PATH --quality-snapshot PATH` to both `search` and `pin`. The defaults use the local worldwide projection and its latest quality report. A busy writer or mismatched checkpoint calls for a retry after maintenance. An existing pin works offline during updates.

```sh
umask 077
work="$(mktemp -d "$HOME/quantlab-explore.XXXXXXXX")"
window=(--start 2015-12-31 --through 2025-12-31)
explore() { uv run --offline --locked python -B -m quantlab explore "$@"; }

explore search "${window[@]}" --out "$work/coverage.json"
explore search "${window[@]}" --symbols QQQ BIL --out "$work/shortlist.json"
explore pin --address US:QQQ --address US:BIL --out "$work/inputs" > "$work/pin.json"
bundle="$(python3 -c 'import json, sys; print(json.load(sys.stdin)["bundle"])' < "$work/pin.json")"
explore check --bundle "$bundle" "${window[@]}" --out "$work/check.json"
explore run --bundle "$bundle" "${window[@]}" --out "$work/comparison.json"
```

For a [Data handoff](WORLD_SCREEN.md#pin-and-recover-an-exploratory-handoff), use its original directory and the digest recorded independently at publication. Skip the live search and pin steps. These commands use the same shell function, private output directory and window defined above.

```sh
explore check --bundle "$BUNDLE" --handoff-sha256 "$MANIFEST_SHA256" "${window[@]}" --out "$work/d5-check.json"
explore run --bundle "$BUNDLE" --handoff-sha256 "$MANIFEST_SHA256" "${window[@]}" --out "$work/d5-run.json"
```

The receipt records the manifest, dataset and quality hashes separately. A local projection may cover a verified prefix with later receipts still awaiting import. Review `database_state` and `projection_lag_receipts`. A D5 handoff requires a complete projection of the restored snapshot. Local verification alone cannot establish backup coverage.

- **Search.** The broad report screens started US ETF histories for unique mapping, a supported venue, USD, an ISIN, clean structural status and exact closing coverage. `--symbols` also checks a shortlist of up to 12 as a joint panel. The [export limits](src/quantlab/world_clean_dataset.py) apply. The broad count is a coverage estimate. Exclusion counts can overlap. For a shortlist, use the panel state. A removable zero bar outside the window can leave the panel ready even if the full history failed the broad screen.
- **Pin.** Use repeated `--address` arguments or `--dataset PATH` for an existing [v2 export](WORLD_SCREEN.md#group-the-findings-and-replay-a-cleaned-dataset). Pinning replays the export against the projection before publishing a directory named by the manifest hash. Preserve that name and all three files. Use the same pin for comparisons across runs.
- **Check.** Both endpoints must be XNYS sessions. Review missing and unusable dates, exclusions, unresolved actions and source warnings. An empty action list is a single-source assumption. Missing endpoints, ambiguous units and gaps prevent scoring. Returns use raw closes, splits and ex-date reinvestment. One convention, either reinvestment or backward discounting, must explain the adjusted series over the whole window. The exploratory limit is 1 bp for each daily return difference and 0.0001 for each difference between cumulative wealth levels starting at one. The receipt shows each convention’s first breach, maximum gap and terminal difference. The ledger always uses reinvestment. [Return conventions](DATA.md#what-a-price-or-return-represents)
- **Run.** The default compares holding an initial 80% QQQ / 20% BIL mix to quarterly resets with $10,000 and 5 bp per dollar traded. Use `--config PATH` for another [engine configuration](RESEARCH_ENGINE.md) covering all pinned symbols. The command repeats the checks before simulating. The receipt includes assumptions, configuration, provenance, metrics, ledgers and hashes. For a local replay, write a new output and compare `result_sha256` and each `ledger_sha256`.

Exit 2 indicates a blocked comparison with diagnostics and no score. Exit 1 indicates invalid input or an operational failure. Choose a new output filename for each report. Preserve each trial, including its input hash, when assessing prior exposure. A fixed historical pair cannot measure the performance of a changing investment universe.

### Inspect the exploratory workspace

Use the same shell function and directory as above. The [offline workspace](P15_WORKSPACE.md#inspect-a-saved-etf-comparison) checks the receipt against its original inputs, then exports one private HTML file. It supports the default QQQ/BIL comparison and data checks. Save a fresh output for each attempt.

```sh
explore workspace --bundle "$bundle" --receipt "$work/comparison.json" --out "$work/comparison.html"
# For a D5 handoff
explore workspace --bundle "$BUNDLE" --handoff-sha256 "$MANIFEST_SHA256" \
  --receipt "$work/d5-run.json" --out "$work/d5.html"
```

The [independent numerical and encrypted recovery checks](P15_WORKSPACE.md#reproduce-the-first-exploratory-comparison) are separate. A workspace export verifies the local ledger without opening a vault.

## Run a configurable historical study

[Open the research workspace](P15_WORKSPACE.md) to inspect Q1 and Q2 separately, edit a draft or review an existing study. Try the offline examples first. See [backup and delivery status](P15_OPERATIONS.md).

See the [current study decisions](ROADMAP.md#from-evidence-to-the-first-result) and [review both original ETF studies](STUDY_REVIEW.md) for missing evidence and release requirements.

[Check the 47-ETF universe](ETF_UNIVERSE.md) and [grade an exact research window](RESEARCH_GRADES.md). For the Treasury comparison, [measure the missing IEF payment separately from price uncertainty](IEF_RECONSTRUCTION.md). A grade never authorizes a study.

[Check which study inputs are usable](STUDY_ACCEPTANCE.md) and [review the five disputed dividend-date closes](DIVIDEND_CLOSES.md) before choosing a historical dataset.

[Screen the local warehouse and pin references](P13_WAREHOUSE.md) or [explore ETF history offline](P13_EXPLORER.md). Each selected delivery keeps its own prices, dividends, splits and provenance.

[Build and verify a private ETF dataset](RESEARCH.md), choose a [qualification profile](RESEARCH_POLICY.md) and register a [portfolio comparison](RESEARCH_ENGINE.md). The workflow reconstructs [total returns](RESEARCH_ACTIONS.md), compares two raw price histories and replays both portfolios and their ledgers.

## Compare equity, bills and intermediate Treasuries

[Rehearse all eight ledgers and check readiness](P13_STUDY.md) before requesting a run. [Reconstruct the vendor adjustments](P13_ACTIONS.md) to distinguish discount conventions from unresolved event evidence.

[Review research operations](P14_OPERATIONS.md) for the paired snapshot, warehouse and delivery status. Investigate [disputed closes](P14_PRICES.md), [cash adjustments](P14_ACTIONS.md) and [rebalancing uncertainty](P14_UNCERTAINTY.md).

[Build the private study brief](P11_EVIDENCE.md) to review price coverage, three-source distributions, independent split gaps, live delivery evidence and owner decisions together. [Investigate price differences](P11_PRICES.md) across consecutive sessions before attributing a discrepancy to one feed.

Preview the [four-portfolio decision dashboard](STUDY_DASHBOARD.md) on invented prices with `uv run --locked --offline python -m quantlab market-study demo > /tmp/quantlab-study.html`. For the historical comparison, [review discrepancies](ACTION_REVIEW.md), [qualify the study window](HISTORY_QUALIFICATION.md#qualify-a-study-window) and follow the [private registration and replay workflow](MARKET_STUDY.md).

Open [research readiness](READINESS.md) to see the next step for each experiment. [Prepare historical downloads](HISTORY_ACQUISITION.md), [audit independent evidence](EVIDENCE.md) and [track unresolved adjustments](ACTION_RESOLUTION.md) before approving a dataset. The study dashboard includes [rolling returns, daily capture and time underwater](STUDY_DASHBOARD.md#robustness-diagnostics).

For SPY, IEF and BIL, review [split history](SPLIT_HISTORY.md), [independent return reconstruction](RETURN_RECONSTRUCTION.md) and [additional evidence sources](PROVIDER_OPTIONS.md). [Verify delivery from the Pi](market/README.md#verify-delivery-from-the-pi) separately from historical qualification.

## Explore reference data

[Import and verify private reference data](REFERENCE.md) for Treasury rates, volatility indices, ETF NAV and net issuance, or daily Fama–French exposures. The [scheduled reference checks](REFERENCE.md#scheduled-checks-and-encrypted-recovery) run on the Mac, independently of the frozen study and Pi ETF collector.

## Audit historical ETF data

[Monitor the hourly Mac refresh and restore verification](WORLD_MAINTENANCE.md). The offline worker tracks pending receipts, capacity, the downloader checkpoint and coverage of the last verified archive.

[Build and replay the worldwide DuckDB database](WORLD_DATABASE.md) from the saved EODHD responses. Use its [quality queue](WORLD_SCREEN.md) to investigate incomplete histories, identity conflicts and adjustment anomalies.

Use EODHD for routine collection. [Check the shared price inventory](HISTORY_ACQUISITION.md#check-the-shared-inventory) before considering a targeted Marilux comparison. This sourcing choice leaves the registered study and qualification rules intact.

[Record versioned action corrections](ACTION_CORRECTIONS.md) and [assess individual ETFs](ETF_QUALIFICATION.md) before combining funds. Review the [distribution findings](DISTRIBUTION_EVIDENCE.md) and [closing-price evidence](CLOSE_EVIDENCE.md) for unresolved dates.

[Plan and resume historical EODHD downloads](EODHD_HISTORY.md) using the shared Pi budget. The offline plan needs no credential.

[Query the ETF warehouse and resume the worldwide Historian catalogue](HISTORIAN.md). Both keep source verification separate from study qualification.

[Import and replay private historical snapshots](HISTORY.md) to check all ten funds for [missing sessions](HISTORY_COVERAGE.md), distributions, splits and adjusted-return differences. [Compare a new delivery with a second provider or earlier capture](HISTORY.md#compare-two-price-snapshots). Review [provider prices and retention rights](HISTORICAL_PROVIDERS.md) before acquiring additional history. [Stage partial downloads](HISTORY.md#incomplete-deliveries), check [independent actions](HISTORY_EVENTS.md), run [dataset qualification](HISTORY_QUALIFICATION.md) and inspect the [private data-quality dashboard](HISTORY_DASHBOARD.md).

## Explore the synthetic research lab

```sh
uv run --locked --offline python -m quantlab dashboard --lab
```

[Open the research lab](RESEARCH_LAB.md) to adjust allocation constraints, compare simulated losses with equal weight, trace macro revisions and inspect a fixed family of statistical tests. The standalone page uses invented inputs throughout.

Run the [portfolio stress tests](STRESS.md) to compare crisis losses, recovery times and execution costs. Inspect the [ETF contributions](P7_ATTRIBUTION.md) and [statistical uncertainty](P7_CONFIDENCE.md) across eight walk-forward windows. For market inputs, [review discrepancies](P7_QUALIFICATION.md) before registration. The [historical crisis replay](MARKET_STUDY.md#crisis-replay) belongs to the registered study.

Compare [four portfolios](STRESS.md#matched-portfolios) with the same settings. Explore [walk-forward refits](P8_REFIT.md) on the dashboard or from the command line. Run [synthetic tax lots](P8_TAX_LOTS.md) separately. For historical inputs, the [three-fund pilot](HISTORICAL_PILOT.md) includes [price sensitivity bounds](P8_SENSITIVITY.md).

```sh
uv run --locked --offline python -m quantlab dashboard --stress
```

Use the [historical audit](P9_AUDIT.md) to replay the ten-ETF panel, [reconcile disputed closes](P9_PRICE_EVIDENCE.md) and [trace payment dates](P9_ACCOUNTING.md). Inspect the results in the [private audit dashboard](P9_DASHBOARD.md). Verify the [live delivery chain](market/README.md#verify-delivery-from-the-pi) separately.

Open the [research command center](P10_COMMAND_CENTER.md) to review paired downloads, disputed payments, price sensitivity and delivery status. The [study workflow](P10_COMMAND_CENTER.md#decision-workflow) checks the selected inputs and independently verifies the decision on replay.

## Compare two portfolios offline

```sh
uv run --locked --offline python -m quantlab dashboard --portfolio
```

Open the printed file URL. [Edit both portfolios](PORTFOLIO.md#interactive-comparison), inspect dates on the chart and switch between full, stress, ordinary and trailing risk samples. This standalone page uses invented prices for ten ETF labels. It needs no server, archive or market credentials.

## Open the research dashboard

With the Python environment below synced, run the demo from the checkout and open the printed file URL in a browser.

```sh
uv run --locked --offline python -m quantlab dashboard
```

The demo uses invented prices and the weekly evaluator on the development calendar. It needs no `QL_HOME` and creates no research records. It provides no investment evidence.

To browse the [research registry](REGISTRY.md), point `QL_HOME` at your private archive and open the printed URL.

```sh
QL_HOME="$HOME/.quantlab" uv run --locked --offline python -m quantlab dashboard --registry
```

Add [`--pages` with a new directory](REGISTRY.md) to open linked dashboards directly from the cards. The registry reads saved runs and displays the owner's recorded decision separately from the computed result. It leaves the selected development dashboard and the archive unchanged.

For a private view of a completed development, frozen historical or fixture run, set `QL_HOME` and use its original run ID.

```sh
uv run --locked --offline python -m quantlab dashboard --run "$RUN_ID"
```

The command checks archived hashes and writes one offline HTML file. It never runs a new evaluation against market data or records a decision. The page shows replay status at generation time. Use the original checkout for replay. The default output is a private temporary file. Use `--out` with a new HTML filename to keep it. Protect private pages and exports like the archive, since they contain derived results and signal and fill prices.

**Run details** identifies the research provider from the verified snapshot, the scoring dates and the full snapshot hash. If a [Data health panel](market/README.md#open-the-pages) is attached, its EODHD capture and backup times describe a separate feed. A dashboard refresh preserves the selected research run.

Expand **Research summary** for the full-run growth and drawdown comparison, evidence stage, stress results and dependence on the strongest relative year. Follow its links to inspect the underlying results.

Use the benchmark menu on Overview to compare the strategy with SPY or the passive mix. The four headline metrics show the strategy and its difference from the selected benchmark. Select a research check to inspect the threshold and result. The research screen always uses both benchmarks and the full run. Select a portfolio in the legend to hide or show its line. The legend shows net returns for the displayed dates. Expand the chart to inspect a period in detail. Press Escape to return with the same range. Shorter windows measure cumulative returns from the last available close on or before the calendar boundary. The full window starts with pre-fee cash. Drawdowns retain the running peak since entry at every zoom level. The four headline metrics and research verdict always cover the full run. The strip below the chart shows which holding earned the return between consecutive closes. Select **Exposure & costs** to review weight drift, turnover and the gap between gross and net returns.

Select **CAGR** or **Max drawdown** to inspect each portfolio’s full-period calculation without moving the chart or pinned close. **Saved inputs** shows ledger dates, exact net balances and the saved metric fraction. CAGR includes the entry fee and uses 365.25 days per year. For a tied deepest loss, the trace uses the first such trough and the latest peak before it. The peak can be initial cash. An unrecovered decline stays open at the last saved close. Select any dated balance to pin that session on the full Timeline. **Restore range** returns to the previous chart range, measure and pin. Pre-fee cash and a missing recovery have no closing date.

The research toolbar stays visible as you scroll. **Overview** and **Timeline** share chart dates. Drag across a chart to zoom, move the selected area in the miniature wealth chart to pan or adjust its handles. Focus a handle and use the arrow keys to move one close at a time, Shift and arrows to pan, or Page Up and Page Down to move 21 sessions. The calendar uses the first and last saved closes inside the dates you enter. **Reset** restores the full run.

Blue upward markers show trades into SPY and amber downward markers show trades into BIL. Select a marker on Overview to inspect the signal and costs or on Timeline to pin the close. **Trades** hides or shows these markers in both views.

**Return distribution** compares daily, 21-session or 63-session net returns using the same bands for both portfolios. Hover, tap or use the arrow keys to read counts. Only complete close-to-close observations within the chart dates count. Longer windows overlap. Percentiles use linear interpolation and the loss rate counts returns below zero. The portfolio comparison and monthly table retain the full run.

**Timeline** compares the strategy with the selected benchmark on one time axis. Hover to inspect, click or tap to pin, then step by session or trade. Escape releases the pin. The holding strip shows the position earning each interval. The date bar shows the position after that close. Select the decision for that close, including a hold, or inspect the latest trade on days without a decision. The benchmark follows you between Overview, Timeline and Drawdowns. You can also enter from the overview chart, a SPY decline or a ledger decision.

Relative wealth divides the strategy balance by the benchmark balance. A value of 1× means equal wealth. Changing the visible range preserves both the original balances and all earlier history. The rolling chart uses 252, 756 or 1,260 close-to-close returns. Each annualized return is the ending balance divided by the opening balance, raised to 252 divided by the number of returns, minus one. This differs from full-run CAGR, which uses elapsed calendar days. Volatility uses the sample standard deviation scaled by √252. Sharpe and Sortino assume a zero hurdle and divide the arithmetic mean daily return times √252 by daily sample deviation or downside deviation, respectively. Downside deviation is the root mean square over all days with positive returns set to zero. Dashes indicate insufficient history or an undefined ratio.

The rolling performance table uses all complete windows in the full run. Ahead, tied and behind percentages share that denominator. To keep proportional wealth paths tied, the display treats differences within eight times machine epsilon scaled by the larger of one and the absolute annualized returns as zero. This tolerance only affects descriptive comparisons. Select a worst or best annual return gap to highlight that interval. Use **Zoom to window** to inspect the exact closes, then **Restore range** to return.

The **Rolling heatmap** below the table compares annualized returns in percentage points at each month’s last saved close. Switch the benchmark or choose a window length. Colors saturate at ±10 points. Values retain their sign and show two decimals. A corner marks a partial month against the XNYS calendar. Blanks indicate unavailable windows. A missing or unexpected exchange session breaks a return interval. The chart, table, heatmap and rolling CSV all exclude windows crossing that break. The first saved close after a gap can start a new window. Select a value to pin that close and see the entire window. **Restore range** returns to the previous measure, horizon, range and pin. Arrow keys move between adjacent populated cells. Home and End select the first and last available months in a row.

**Export → Rolling windows** saves the selected benchmark comparison for every complete 1Y, 3Y and 5Y window. Returns, volatility and annualized gaps are fractions. Relative wealth is the ratio since entry at each ending close. The CSV leaves undefined ratios blank. Overlapping observations are descriptive and do not change the research screen. Run the standalone calculation tests with `uv run --locked --offline node --test tests/dashboard*.test.cjs` in a synced checkout. The [offline browser suite](tests/browser/README.md) also checks the downloaded rows and values on screen.

**Drawdown recovery** in Drawdowns compares the five deepest or longest declines for each portfolio using its own highs. Bars share one duration scale in trading intervals. A recovery ends at the first close back at or above the previous peak. Open declines end at the latest close and show elapsed time only. Select a bar to pin the trough in Timeline. A decline from initial cash opens at the first available close.

In Drawdowns, select a SPY trough to compare all three portfolios from the same peak. Positive relief means the rule lost less. A positive rebound gap means the rule gave up some of the recovery. The full-period difference compares compounded returns from peak to recovery or the last mark. Select **Largest relief** or **Largest rebound gap** to inspect that episode against the chosen benchmark. Open a fill beneath the chart to trace the signal, cutoff, fees and prices. The strip includes positions that earned returns within the episode, so a trade at its final close belongs in the full Trade ledger.

Diagnostics shows sensitivity to block length and the four predeclared stress tests. The **Sources of growth vs SPY** waterfall adds the saved exposure, timing and cost contributions in log points. The total equals 100 times the natural logarithm of strategy ending wealth divided by SPY ending wealth. The ratio and its percentage change are displayed separately. Expand **Saved inputs and calculation** to inspect the original decimals. The renderer verifies the sum and the log wealth ratio within 10⁻³⁵ before creating the chart. It also checks each 80/20 contribution against the corresponding year’s ending balances and verifies the strongest-year exclusion. The waterfall stays tied to SPY regardless of the selected benchmark. Timing uses hindsight. For older runs without saved diagnostics, the page shows the verified ending balances and their ratio. No waterfall is inferred. The synthetic demo includes the complete waterfall. The separate 80/20 comparison shows annual contributions in log points with and without the strongest year. This removes one contribution from the sum while preserving the recorded portfolio path. The archived verdict stays authoritative. A frozen result without a matching replay is marked pending.

## Run the synthetic accounting check

Use Python 3.13.5 and uv from a Git checkout. Set the environment and archive outside the checkout. A first sync can download the locked packages. The commands after sync run offline.

```sh
export UV_PROJECT_ENVIRONMENT="${TMPDIR:-/tmp}/quantlab-venv"
export QL_HOME="$(mktemp -d "${TMPDIR:-/tmp}/quantlab-fixture.XXXXXX")"
uv sync --locked
uv run --locked --offline python -m unittest discover -s tests -v
uv run --locked --offline python -m quantlab fixture
uv run --locked --offline python -m quantlab records
```

The report prints its replay command. The fixture uses invented prices and preassigned targets to isolate mark-before-trade accounting, a distribution, a reverse split and both switch fees. The acceptance tests also exercise the actual 200-session signal with invented prices on the development calendar.

## Run development privately

1. Use a separate personal account or storage unmounted from assistant sessions. Set `QL_HOME` to a private local archive outside the checkout. Copy and complete the [owner prior](specs/owner-prior.example.toml) before opening prices. Set `status = "owner_recorded"` after recording your own prior, decision, previous trials and basis for personal data access.
2. Run `register` below and save the registration UUID. Use the two 2007–2015 development exports described in the [data plan](DATA.md#collection-schedule), or prepare bounded copies if you already have full-history exports. Archive their original files in a private incoming directory and prepare its `bundle.toml` from the [bundle template](specs/marilux-bundle.example.toml). Verify both export settings, as-traded volume units and one issuer distribution per fund.
3. Run `develop` and follow the replay command in the report. Trace a switch using the ledger's earned and post-close weights, cutoff, fill prices and fees. Trace a distribution using the source rows and the bundle's recorded action evidence. After a successful replay, record your decision as `finish`, `fix` or `stop`.

```sh
uv run --locked --offline python -m quantlab register specs/trend-v1.toml --prior "$PRIOR_PATH"
uv run --locked --offline python -m quantlab develop --registration "$REGISTRATION_ID" --bundle "$BUNDLE_DIR"
uv run --locked --offline python -m quantlab replay --run "$RUN_ID" --snapshot "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab decide --run "$RUN_ID" --disposition finish --note "$OWNER_REASON"
```

The adapter accepts two grouped CSVs with a symbol column or two ZIPs with one SPY and one BIL CSV member each. It reads a session date or New York midnight timestamp from `time`, `date` or `datetime_et`, plus `open`, `high`, `low`, `close` and `volume`. For per-symbol ZIP members without a ticker column, names begin with `SPY_` or `BIL_`. Keep the originals and set aside any different layout until verified. The provider's grouped daily export layout, entitlement and settings still need an owner-side check on the actual files. [Marilux download format](https://marilux.dev/en/data?t=SPY)

The development evaluator accepts only the registered exploratory market window, with the documented allowance for early BIL rows in bounded downloads. It stops on missing, duplicate, invalid or out-of-span prices. The snapshot receipt records the source rows and expected and observed factors for the issuer action checks. When the download time is unknown, the receipt labels import time as an upper bound.

Each completed development run archives the exact bounded inputs, their hashes and the result. Replay requires the recorded commit, source fingerprint, lockfile, Python, uv and package versions. It rebuilds the ledger, metrics and report. An owner decision binds the matching replay ID and report hash. Commit the implementation before creating any run you want to restore from a clean checkout. `records` includes failed and interrupted attempts.

### If you already have full-history downloads

Register your dated prior before inspecting prices. Record any earlier acquisition and any outcomes you have already seen. Keep the original unadjusted and adjusted ZIPs in a private source directory with a completed `bundle.toml` that names them. Record the original download time if known. The preparation receipt distinguishes the original retrieval time from the local processing time.

```sh
uv run --locked --offline python -m quantlab prepare-development --registration "$REGISTRATION_ID" --source "$SOURCE_DIR"
uv run --locked --offline python -m quantlab develop --registration "$REGISTRATION_ID" --prepared "$PREPARATION_ID"
```

Save the preparation ID printed by the first command. The command filters each fund by its registered starting session and the December 31, 2015 cutoff. It validates the pair and archives the bounded copies with both original and selected hashes. Development and replay use the bounded copies.

To trace a price or distribution, match its source SHA-256 in the report artifacts to the CSV's `selected_sha256` in `selection.json`. The bounded data row number gives its position in `original_row_numbers`, counting from one and excluding the header. Check that original data row against the original CSV and its `original_sha256`. Keep the full downloads in private storage. Obtain the protected evaluation files separately after the freeze.

## Sprint 2 candidate and protected evaluation

Keep the same private archive. Restore and replay the finished Sprint 1 run from its original checkout first. On a clean candidate commit, rerun development with the original registration and preparation, then replay that new ID. The new diagnostics are exploratory. Only the base rule can receive a frozen disposition. Unresolved liquidity warnings on any of the five paths block extension. The report separates each portfolio’s worst drawdown and recovery from rebounds measured on common SPY dates. Differences are in percentage points (pp).

The freeze command compares the two ledgers, decisions, schedules, metrics, registrations, priors and data identities. The planned release must be a future UTC timestamp or omitted to plan for now. The schedule starts on the next full weekend. Freezing is an owner decision.

```sh
uv run --locked --offline python -m quantlab freeze --spec trend-v1 --dev "$FINISHED_RUN" --candidate "$REPLAYED_CANDIDATE" --planned-release "$PLANNED_RELEASE_UTC"
```

Only after freeze, obtain a fresh grouped pair for **2015-01-02 through 2025-12-31**. Use the same bundle format with an explicit top-level TOML UTC `retrieved_at_utc` for the pair. Include `published_at_utc` if known. Record an issuer distribution sample for each fund inside the new window and this extra action after independently checking the source.

```toml
[[actions]]
symbol = "BIL"
session = 2017-11-30
kind = "split"
value = "0.5"
source = "https://www.ssga.com/library-content/products/fund-docs/etfs/us/tax-documents/SPDR-Bloomberg-Barclays-1-3-Month-T-Bill-ETF-2017-Form-8937.pdf"
```

Review the quota, rights, sampled session evidence, development warnings and all previous attempts before authorizing the single release. A successful structural check immediately consumes the family's release when run with this flag. The release runs all five paths together. Read the report and diagnostics, replay and then record an owner disposition. Only `finish` enables paper observation.

```sh
uv run --locked --offline python -m quantlab evaluate --freeze "$FREEZE_ID" --bundle "$FRESH_PAIR" --release-once
uv run --locked --offline python -m quantlab replay --run "$RELEASE_ID" --snapshot "$SNAPSHOT_SHA256"
uv run --locked --offline python -m quantlab decide --run "$RELEASE_ID" --disposition finish --note "$OWNER_REASON"
```

If interrupted after claim, use `evaluate --freeze "$FREEZE_ID" --resume "$RELEASE_ID"` from the same checkout and archive. Never re-download to resume. If a seal survives without the authoritative claim, the period stays blocked. Compare both directories against the verified backup before attempting recovery. A failed pre-claim check retains its input hashes and failure record. Investigate any discrepancy before retrying. `records` includes attempted runs and replays. A replay adds no release.

The authoritative archive uses a sibling directory named `.<archive-name>-trend-v1-2016-2025` for the exclusive freeze, claim and ordered paper pointers. Back up both directories, the exact code and lockfile to independent encrypted storage. Restored copies support replay. Missing or conflicting authority records require investigation. Do not reset the marker or start a separate archive to recover a consumed period. These local checks assume an honest operator and a reliable system clock.

### Paper observation

Use the frozen plan's final regular session as `--through`. Collect both exports from that date minus 364 calendar days through the session inclusive, with fresh timing and in-window distribution evidence. Submit between Saturday 08:00 and Sunday 18:00 New York time. The first accepted batch covering a pending fill reconciles it. Use `observe --freeze "$FREEZE_ID"` without files to record overdue misses. Failed data checks leave pending work visible.

```sh
uv run --locked --offline python -m quantlab observe --freeze "$FREEZE_ID" --bundle "$WEEKLY_PAIR" --through "$SESSION"
uv run --locked --offline python -m quantlab observe --freeze "$FREEZE_ID" --bundle "$FINAL_PAIR" --through "$FINAL_SESSION" --reconcile-only --close
```

Use the printed run ID and manifest hash with `replay` to reconstruct the ordered series. The paper manifest contains the receipt, cutoff, snapshot, target, daily marks, misses and resulting holdings. Archive and inconclusive verdicts allow one operational rehearsal, ending after reconciliation or two missed initial opportunities. No orders are sent.

A batch covering an earlier fill can reconcile it even if the current weekend's close is missing. In that case the receipt says “Reconciled only” and the current decision stays open until the cutoff. Before closing an extended series, cover the elapsed weeks and any pending fill.

If the final paper journal entry was saved just before an interruption, the next observation identifies the run to recover. Use the command below with that exact ID. It verifies the chain, inputs and original timestamps, then completes only the missing receipt. It cannot accept a replacement bundle or issue a new target.

```sh
uv run --locked --offline python -m quantlab observe --freeze "$FREEZE_ID" --recover "$INTERRUPTED_PAPER_RUN"
```

### Sprint 3 recovery drills

From this checkout with the locked test environment above, run both drills offline.
They use temporary storage, invented prices, test clocks and simulated provider replies.
Neither drill needs a personal archive or API token.

```sh
PYTHONPATH=src:tests "$UV_PROJECT_ENVIRONMENT/bin/python" -B -m unittest -v \
  acceptance.test_release.ReleaseAcceptance.test_restore_miss_two_vintages_and_quarantined_volume_revision
(cd collector && python3.13 -B -m unittest -v \
  test_collect.CollectorTests.test_volume_revision_across_a_missed_week_survives_restore)
```

The first drill misses the opening weekend, commits on the second, rejects an overlap
volume change and reconciles from a separate valid fixture on the third. It restores
the archive and its sibling authority into an empty directory, replays the chain in
a fresh process, rejects new observations from the copy and detects damage to an
earlier export. The second drill verifies that the Pi archive names revised sessions
even across a missed collection and detects an edited revision list.

A passing drill covers the recording and replay mechanics. The owner still reviews
the historical release before paper observation, and any provider discrepancy stays
under review separately. Never edit a downloaded file to reproduce the clean fixture.

### Market data and dashboard

The [Mac market layer](market/README.md) tracks provider discrepancies across verified
Pi captures and exposes versioned Parquet tables through DuckDB. Its offline health
page can also accompany a completed development run in the research dashboard.
This separate environment leaves the research lockfile and historical workflow unchanged.
