# Explore the private ETF archive

Use the [historian](HISTORIAN.md) warehouse with the Mac market interpreter. This reads existing deliveries offline. It does not request market data, recalculate a strategy or change a release.

```sh
base="$HOME/Library/Application Support/QuantLab"
market="$base/MarketTools/venv/bin/python"
dir="$base/Market/Historian"
"$market" -I -B market/explorer.py "$dir/etfs-20261211.duckdb" --out "$dir/explorer-20261211.html"
open "$dir/explorer-20261211.html"
```

The page embeds provider data in plaintext. Keep it private and outside synced folders. The generator verifies the original objects through the [archive screen](market/archive_screen.py) on a read-only DuckDB connection before publishing an owner-only file. It refuses existing names. Generate another file to see updates. A saved page reflects the capture at publication time and does not recheck the archive when opened.

## Inspect a fund

- Search a ticker or filter by missing sessions, validation flags or reference status. Expand **Full capture** for blockers and warnings. A reference candidate still needs study-specific evidence and approval.
- Set both dates to filter the chart, counts and records. Dates include both endpoints. Selecting a fund restores its full window. The coverage line and provenance always describe the entire selected capture.
- The solid line shows raw closes. The dashed line shows provider-adjusted closes. Each horizontal step represents an observed session. Gaps break both paths. Use the slider with arrow keys or point at the chart to inspect a close. The Prices table retains exact decimal values.
- Choose Dividends to compare the delivered original and adjusted amounts side by side. A later split can change the share basis. See the [BIL adjustment analysis](P13_ACTIONS.md). Splits shows provider terms. Empty lists alone cannot prove absence of actions. Validation flags include diagnostics where available. Exclusions and missing sessions can overlap.
- Expand **Capture provenance** to compare request windows, received times, response hashes and differences against other deliveries. Price comparisons count shared closes. Dividend and split changes list ex-dates, including events present in only one response inside the shared request window. “No overlap” indicates that no comparison was possible. A changed adjustment anchor can affect earlier levels. Prices and actions come from one selected snapshot per ticker.

The December 11 warehouse rendered 38 selected funds, 211,384 price rows, 3,486 distributions and 24 splits. The page exposed 562 missing sessions and 905 validation flags. Their counts overlap. All nine overlapping delivery comparisons remained separate from the selected histories.

## Verify with invented data

Use the [browser prerequisites](tests/browser/README.md) for the second command.

```sh
(cd market && "$market" -B -m unittest test_explorer)
QUANTLAB_MARKET_PYTHON="$market" node tests/browser/explorer.cjs
```
