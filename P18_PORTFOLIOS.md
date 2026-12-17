# P18 · Matched portfolio comparisons

The [studio](README.md#interactive-etf-backtesting) and this batch share a private library and the same accounting engine. The batch asks three fixed questions and shows all available results, including unfavorable ones. The scheduled check never runs a portfolio or requests data from a provider.

## Research design

Use the closing prices of 31 December 2015 through 31 December 2025. The comparator buys 80% SPY and 20% BIL. Both accounts start with $10,000, pay 5 basis points per dollar traded including entry, reinvest fractional distributions on the ex-date and hold without resetting. There is no modeled terminal sale, tax or extra slippage. These are starting weights. Exposure drifts with prices.

| Question | Starting portfolio | Matched control |
|---|---|---|
| Does gold change drawdowns if it replaces bills? | 80% SPY, 10% BIL, 10% GLD | Same starting SPY weight |
| Does a Nasdaq tilt change the drawdown profile? | 65% SPY, 20% BIL, 15% QQQ | Same starting total equity and bill weights |
| Does developed international equity diversify SPY? | 65% SPY, 20% BIL, 15% EFA | Same starting total equity and bill weights |

Both paths use the same sessions, reconstructed returns and costs. Each comparison needs a complete panel. For each account's deepest drawdown the report measures both paths between that peak and trough. A sleeve contribution is the sum of daily marked gains before trading, divided by portfolio wealth at the start of that episode. Subtract trading costs on the same basis. Contributions explain the matched return gap, which can differ from the difference between two separately timed maximum losses. Holdings can drift, so an allocation change can affect contributions from other funds.

This is a retrospective, single-provider comparison of selected surviving funds. The 2025 windows overlap the full comparisons and are checked for data readiness only. The comparisons expose outcomes in that period. Preserve that fact in the trial log before further research. Readiness grants no formal qualification, owner approval or authorization to trade. See the [remaining evidence requirements](ROADMAP.md#from-evidence-to-the-first-result) and [completion rules](RESEARCH_AGENDA.md#what-counts-as-progress). BIL/IEF stays parked.

## How to read the comparison

The overview reports each account's worst 252-session return. Those lows may fall on different dates. The two rolling rows per study compare the same dates on both sides. The first uses the portfolio's worst return. The second uses its lowest excess return, even if both accounts made money. These windows overlap. The fraction of wins describes this sample and cannot establish a probability of future outperformance. Compare this with maximum drawdown, which has no fixed length.

Every scored replay independently reconstructs fractional shares from raw closing prices, original cash payments and split terms. A second calculation checks daily holdings, fees, turnover, returns, drawdowns, recovery dates and rolling statistics. It uses the same source data, so errors at the provider can still affect both paths.

## Check, run and replay

From the locked checkout use the following commands. For a different private library pass `--out PATH` consistently. Use `--database PATH --quality-snapshot PATH` on check or run for a custom projection. Replay needs no database.

```sh
umask 077
studies() { uv run --locked --offline python -IB -m quantlab explore studies "$@"; }
studies check
studies run
# Retain the sha256 printed by run separately from the library.
studies replay --sha256 "$PACKET"
# Optionally regenerate just the comparison HTML after a successful replay
studies replay --sha256 "$PACKET" --render
```

Open `~/.quantlab/history/exploration-p17/studies/readiness.html` for the latest check. The timestamp and lag refer to a specific verified checkpoint. A failed refresh replaces the readiness page with an unavailable notice. The last successful JSON report remains for comparison. New observations, changes in identity and eligibility findings trigger a recheck notice for the last successful comparison for each study, including when a later batch scored only some studies. A growing archive alone need not change a historical window. Scheduled checks verify one temporary export of the available ETFs and inspect each study separately. A missing ETF blocks only studies that require it. The check keeps no new raw bundles. Manual runs retain separate, exact inputs for each study.

The installed job checks the maintenance record against the archive and quality checkpoint. A failed, mismatched, future or stale record (100 minutes or older) makes the page unavailable. The monitor shows collection problems separately from study eligibility. Zero import lag means all saved receipts were imported. It says nothing about requests that produced no receipt. For custom projections, pass `--maintenance-status PATH` to `check` to require this check. A saved comparison always describes its original checkpoint.

A manual run preserves the full screen before scoring. Only ready ten-year rows proceed. Exit 2 means no ten-year comparison passed. Every saved comparison must reopen with the same ledger, benchmark path, metrics and attribution. The batch prints the path of its immutable-ID report. Use the studio to inspect or reopen the individual comparisons. An unavailable source with no complete pin can only be reported as blocked. Replay verifies the sealed record of that blocker. It cannot regenerate the missing evidence.

## Automatic reporting on the Mac

The dedicated login job refreshes the default library at load and at minute 12 of each hour while the Mac is available. It uses a private source copy and a locked offline environment. It has no downloader, backup trigger or scoring step. The existing collector and backup schedules are independent. If the database writer holds a conflicting lock, the job retries the entire check up to five times at one-minute intervals, releasing the research lock between attempts so backups can proceed. Other errors fail immediately. Check the displayed timestamp after sleep. Use the same release checkout to deactivate a job before installing a replacement. Staging expects the existing private QuantLab application support folder and cached dependencies.

```sh
/bin/sh collector/install-study-readiness-mac.sh --stage
/bin/sh collector/install-study-readiness-mac.sh --activate
/bin/sh collector/install-study-readiness-mac.sh --status
# To stop this release only
/bin/sh collector/install-study-readiness-mac.sh --deactivate
```

## Verify encrypted recovery

Use a clean checkout and the independently retained packet digest. Prepare a compact copy of the named inputs, comparison receipts, readiness record and packet. The normal Mac research backup protects the resulting directory under `~/.quantlab/recovery`. Choose new proof paths outside the checkout and recovery directory.

```sh
audit_studies() { uv run --locked --offline python -IB collector/backup/audit_studies.py "$@"; }
audit_studies --sha256 "$PACKET" --prepare "$HOME/.quantlab/history/exploration-p17" --out "$WORK/prepared.json"
# Once the verified research snapshot includes this packet
audit_studies --sha256 "$PACKET" --restore --out "$WORK/restored.json"
```

Preparation alone is local evidence. Recovery requires the installed Mac backup checkpoint and credentials. It verifies the encrypted snapshot inventory, checks capacity, restores the selected files privately, recomputes all pinned data checks, scores and contributions, and discards the temporary copies. No restored code executes.
