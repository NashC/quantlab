# Fixed ETF research universe

The [offline inventory](src/quantlab/etf_universe.py) keeps **47 US-listed funds** in every report. A missing or quarantined fund stays visible. No row is filled, no two vintages are stitched together and no research approval changes. Membership was chosen retrospectively. This list cannot establish which funds were investable at a past date and is subject to survivorship bias.

| Exposure | Selected tickers |
|---|---|
| US equity | SPY, QQQ, IWM |
| International equity | EFA, EEM |
| Treasuries and inflation protection | BIL, IEF, TLT, TIP |
| Broad bonds | AGG, BND |
| Credit, convertibles and emerging market debt | LQD, HYG, ANGL, CWB, EMB |
| Commodities | GLD, DBC |
| Real estate | VNQ |
| US sectors | All 11 [sector targets](src/quantlab/history_coverage.py) |
| US industries | All 17 [industry targets](src/quantlab/history_coverage.py) |

## Run offline

The default shared window uses November 11, 2019 through December 11, 2026, the existing industry diagnostic window. Choose two regular XNYS closes with `--start` and `--through` to test another interval. No window is shortened to accommodate a gap.

```sh
umask 077
export QL_HOME="$HOME/.quantlab"
market="$HOME/Library/Application Support/QuantLab/Market/Historian"
out="$(mktemp -d "$market/universe.XXXXXXXX")"
universe() {
  uv run --offline --locked python -B -m quantlab.etf_universe \
    --warehouse "$market/etfs-20261211.duckdb" \
    --world "$QL_HOME/providers/eodhd/world/2026-12-13.sqlite" "$@"
}
universe > "$out/raw.json"
universe --snapshot "$MARILUX_SHA256" --events "$ISSUERS" > "$out/paired.json"
```

The second command is optional. Supply an archived paired Marilux snapshot ID and an issuer evidence directory. Exit 0 means inventory completed. Read individual grades before interpreting a report. A failed source replay stops the command. Discard incomplete output.

## Read the report

- The [warehouse screen](P13_WAREHOUSE.md) reconciles the 38 original ETF histories and checks competing deliveries. The inventory reads each selected capture's hash-verified normalized bars. Full-history warnings remain separate from the selected window. Correction tip IDs identify decisions to replay before any use of returns.
- The nine additions use original [world archive](HISTORIAN.md) receipts for AGG, ANGL, BND, CWB, DBC, EMB, HYG, LQD and TIP. The checker fixes a single response cutoff, replays both US directories and the selected price, dividend and split responses, and runs the [world screen](WORLD_SCREEN.md). A unique active USD ETF listing must match the ISIN pinned from the original directory. This verifies consistency with that directory only. Omitting `--world` leaves these nine at D. Re-run as the scheduled downloader progresses.
- `archive_grade` and `archive_counts` cover EODHD alone. Grade C allows raw-price diagnostics on complete, ordered and distinct paths. Grade D indicates quarantine for the requested window. Check `next_step`, `integrity_gaps`, `missing_examples`, `archive_blockers` and `warnings`. Missing counts use accepted rows only. A blocked price endpoint supplies no accepted bars.
- `grade` and `counts` start at the archive grades. Supplying both optional inputs replaces the grades of eligible core ETFs with **individual** [research grade replays](RESEARCH_GRADES.md) against the specified primary. A primary without a complete path can receive D while its EODHD reference remains C. See `replay` for strict blockers and qualification hashes. The default is buy and hold. Use `--profile periodic` for a recurring rebalance mandate. Archives outside the ten core funds stay at C or D.
- An A or proposed B for one fund confers no portfolio permission. Recheck the exact joint scope, action terms and profile separately. The [Treasury study](PORTFOLIO_STUDY.md) retains its original requirements.

## Check for later revisions

When a worldwide delivery also covers a warehouse fund, schema 2 compares the two EODHD raw-close paths over the requested dates. `world.warehouse_comparisons` records the second receipt, overlap counts and examples. Conflicting prices quarantine the scope. Incomplete or invalid comparisons issue warnings. No worldwide value fills a warehouse gap. This checks revisions within one provider and cannot prove independent price accuracy.

Use `gap_ranges` and `duplicate_rows` to distinguish missing stretches from repeated sessions. The optional paired replay retains per-fund evidence, identity blockers, sensitivity exceptions and bounds. It prioritizes the specific missing data or evidence in each fund's next step.

## December 13, 2026 replay

At 8,784 archived worldwide responses, 44 funds had distinct complete raw paths across 1,781 XNYS sessions. HYG, LQD and TIP were pending. The optional original paired snapshot supplied complete paths only for SPY and BIL among the ten core funds. Both remained C. The other eight failed that primary coverage check, taking the combined inventory to **36 C and 11 D**. No A or B was awarded. This replay excludes staged ZIPs awaiting provenance review.

BIL, EFA and EEM had worldwide and warehouse deliveries. All 5,343 overlapping closes matched over the shared 1,781-session window.
